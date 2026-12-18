"""Редакционные документы, проверка публикации и запись стабильных сущностей."""

import ast
import re
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.modules.admin.models import EditorialRecord
from interview_app.modules.admin.security import audit
from interview_app.modules.catalog.importer import content_hash, upsert, write_question
from interview_app.modules.catalog.models import (
    Chapter,
    ConceptSourceQuestion,
    Lesson,
    SourceQuestion,
    SourceSection,
    Subject,
    TestQuestion,
    TheoryConcept,
)

LABELS = {
    "subject": "Предметы",
    "chapter": "Главы",
    "lesson": "Уроки",
    "quiz": "Задания",
}
MODELS = {
    "subject": Subject,
    "chapter": Chapter,
    "lesson": Lesson,
    "quiz": TestQuestion,
}
ID_PATTERN = r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$"
type Doc = dict[str, Any]


class ContentError(ValueError):
    """Ошибка редактирования с сообщением, предназначенным для пользователя."""

    def __init__(self, message: str) -> None:
        """Ограничивает длину ответа и сохраняет текст для редактора."""
        super().__init__(message)
        self.message = message[:600]


def error_message(error: Exception) -> str:
    """Не раскрывает внутренние ошибки парсера, драйвера и базы данных."""
    if isinstance(error, ContentError):
        return error.message
    return "Проверьте структуру документа, ID и привязки"


class Document(BaseModel):
    """Общие поля редакционной записи."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(pattern=ID_PATTERN)
    position: int = Field(default=0, ge=0, le=1000000)


class SubjectDoc(Document):
    """Карточка предмета."""

    title: str = Field(min_length=1, max_length=255)
    course_id: str = Field(default="python-backend", min_length=1, max_length=64)


class ChapterDoc(Document):
    """Карточка главы с постоянной исходной секцией."""

    subject_id: str
    source_section_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=255)
    status: Literal["planned", "published"] = "planned"


class ConceptDoc(BaseModel):
    """Структурированный фрагмент урока."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(pattern=ID_PATTERN)
    title: str = Field(min_length=1, max_length=255)
    explanation: str = Field(min_length=1)
    details: str = Field(min_length=1)
    common_mistake: str = Field(min_length=1)
    source_question_ids: list[int] = Field(min_length=1)
    example: Doc
    table: Doc | None = None
    interview: dict[str, str]
    references: list[str]
    archived: bool = False


class LessonDoc(Document):
    """Версия урока с упорядоченными концептами."""

    chapter_id: str
    version: int = Field(default=1, ge=1)
    title: str = Field(min_length=1, max_length=255)
    overview: str = Field(min_length=1)
    practice: str = Field(min_length=1)
    concepts: list[ConceptDoc] = Field(min_length=1, max_length=150)


class OptionDoc(BaseModel):
    """Один уникальный вариант с пояснением."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(pattern=r"^[\w-]{1,32}$")
    text: str = Field(min_length=1)
    explanation: str = Field(min_length=1)


class QuizDoc(Document):
    """Версия задания с единственным ключом ответа."""

    subject_id: str
    lesson_id: str
    concept_id: str
    source_question_id: int = Field(gt=0)
    version: int = Field(default=1, ge=1)
    is_extra_practice: bool = False
    type: Literal["single_choice"] = "single_choice"
    prompt: str = Field(min_length=1)
    code: dict[str, str] | None = None
    adaptation_reason: str | None = None
    options: list[OptionDoc] = Field(min_length=3, max_length=5)
    correct_option_id: str


SCHEMAS = {
    "subject": SubjectDoc,
    "chapter": ChapterDoc,
    "lesson": LessonDoc,
    "quiz": QuizDoc,
}
# Читаем только канонические данные каталога. Персональные таблицы здесь недоступны.
LIVE = {
    "subject": """SELECT s.id,s.title,s.id AS subject_id,NULL::text AS chapter_id,
        s.position,s.is_listed AS visible,jsonb_build_object('id',s.id,'title',s.title,
        'position',s.position,'course_id',s.course_id) AS doc FROM subjects s""",
    "chapter": """SELECT c.id,c.title,c.subject_id,c.id AS chapter_id,c.position,
        c.is_listed AS visible,to_jsonb(c)-'created_at'-'updated_at'-'is_listed' AS doc
        FROM chapters c""",
    "lesson": """SELECT l.id,l.title,c.subject_id,c.id AS chapter_id,l.position,
        l.is_listed AS visible,(to_jsonb(l)-'created_at'-'updated_at'-'is_listed') ||
        jsonb_build_object('concepts',coalesce((SELECT jsonb_agg(
            (to_jsonb(t)-'lesson_id'-'position'-'created_at'-'updated_at'
             -'comparison_table'-'is_listed') || jsonb_build_object(
             'table',t.comparison_table,'archived',NOT t.is_listed,
             'source_question_ids',coalesce((SELECT jsonb_agg(m.source_question_id
             ORDER BY m.source_question_id) FROM concept_source_questions m
             WHERE m.concept_id=t.id),'[]')) ORDER BY t.position)
             FROM theory_concepts t WHERE t.lesson_id=l.id),'[]')) AS doc
        FROM lessons l JOIN chapters c ON c.id=l.chapter_id""",
    "quiz": """SELECT q.id,v.prompt AS title,q.subject_id,l.chapter_id,q.position,
        q.is_available AS visible,jsonb_build_object('id',q.id,
        'subject_id',q.subject_id,
        'lesson_id',q.lesson_id,'concept_id',q.concept_id,'position',q.position,
        'source_question_id',q.source_question_id,
          'version',v.version,'type',v.question_type,
        'prompt',v.prompt,'code',v.code,'correct_option_id',v.correct_option_id,
        'is_extra_practice',q.is_extra_practice,'adaptation_reason',v.adaptation_reason,
        'options',(SELECT jsonb_agg(jsonb_build_object('id',o.id,'text',o.text,
        'explanation',o.explanation) ORDER BY o.position) FROM test_options o
        WHERE o.question_id=q.id AND o.question_version=v.version)) AS doc
        FROM test_questions q JOIN lessons l ON l.id=q.lesson_id
        JOIN test_question_versions v ON v.question_id=q.id
          AND v.version=q.current_version""",
}


async def live(db: AsyncSession, kind: str, key: str) -> Doc | None:
    """Загружает редактируемый документ выбранной сущности."""
    return await db.scalar(
        text(f"SELECT doc FROM ({LIVE[kind]}) d WHERE id=:id"), {"id": key}
    )


async def lock(db: AsyncSession) -> None:
    """Согласует публикации, импорт и перестановки редакторов."""
    await db.execute(text("SELECT pg_advisory_xact_lock(606001)"))


async def revision(db: AsyncSession, kind: str, key: str) -> str:
    """Учитывает изменения публичных данных, черновика и публикационного статуса."""
    record = await db.get(EditorialRecord, (kind, key))
    return content_hash(
        {"doc": await live(db, kind, key), "rev": record.revision if record else 0}
    )


def validate_code(block: Doc | None) -> None:
    """Проверяет структуру примера и синтаксис Python без исполнения."""
    if block is None:
        return
    if not isinstance(block, dict) or not all(
        isinstance(block.get(k), str) and block[k].strip() for k in ("language", "code")
    ):
        raise ContentError("Для примера нужны язык и код")
    if block["language"].lower() == "python":
        if len(block["code"]) > 16000:
            raise ContentError("Максимальный размер примера Python — 16 000 символов")
        try:
            ast.parse(block["code"])
        except (SyntaxError, ValueError, RecursionError) as exc:
            raise ContentError("Проверьте синтаксис примера Python") from exc


def clean(kind: str, doc: Doc) -> Doc:
    """Проверяет форму документа и безопасные структуры для предпросмотра."""
    try:
        data = SCHEMAS[kind].model_validate(doc).model_dump()
    except ValidationError as exc:
        issues = [
            ".".join(map(str, e["loc"])) + " — " + e["msg"] for e in exc.errors()[:6]
        ]
        raise ContentError("Проверьте поля: " + ", ".join(issues)) from exc
    if kind in {"subject", "chapter"} and len(data["id"]) > 64:
        raise ContentError("ID слишком длинный")
    if kind == "quiz":
        opts = data["options"]
        ids = {o["id"] for o in opts}
        if len(ids) != len(opts) or len({o["text"].casefold() for o in opts}) != len(
            opts
        ):
            raise ContentError("ID и тексты вариантов должны быть уникальны")
        if data["correct_option_id"] not in ids:
            raise ContentError("Выберите один правильный вариант")
        if (
            not data["is_extra_practice"]
            and data["id"] != f"bank-{data['source_question_id']:03}"
        ):
            raise ContentError("Основное задание использует ID bank-NNN")
        validate_code(data["code"])
    if kind == "lesson":
        concepts = data["concepts"]
        if len({c["id"] for c in concepts}) != len(concepts) or all(
            c["archived"] for c in concepts
        ):
            raise ContentError("Нужен активный концепт и уникальные ID концептов")
        for c in concepts:
            ex = c["example"]
            if (
                not isinstance(ex.get("walkthrough"), str)
                or not ex["walkthrough"].strip()
            ):
                raise ContentError("Заполните пошаговое объяснение")
            validate_code(ex.get("snippet"))
            if "code" in ex:
                validate_code(ex)
                if not all(
                    isinstance(ex.get(k), str) for k in ("code", "language", "output")
                ):
                    raise ContentError("Заполните язык, код и ожидаемый вывод")
            elif not all(
                isinstance(ex.get(k), str) and ex[k].strip()
                for k in ("scenario", "outcome")
            ):
                raise ContentError("Укажите код или сценарий с результатом")
            if not all(
                c["interview"].get(k, "").strip()
                for k in ("sample_answer", "follow_up", "follow_up_answer")
            ):
                raise ContentError("Заполните блок собеседования")
            urls = list(c["references"])
            if ex.get("illustration"):
                urls.append(ex["illustration"])
            if any(
                not isinstance(u, str)
                or urlsplit(u).scheme not in {"https", "http"}
                or not urlsplit(u).hostname
                for u in urls
            ):
                raise ContentError("Ссылки должны содержать адрес HTTP(S)")
            t = c["table"]
            if t and (
                not isinstance(t.get("columns"), list)
                or not t["columns"]
                or not isinstance(t.get("rows"), list)
                or not t["rows"]
                or not all(
                    isinstance(r, list) and len(r) == len(t["columns"])
                    for r in t["rows"]
                )
            ):
                raise ContentError("Проверьте число столбцов таблицы")
            if len(set(c["source_question_ids"])) != len(c["source_question_ids"]):
                raise ContentError("Дубли исходных вопросов")
    return data


async def position(
    db: AsyncSession,
    model: type,
    parent: str,
    parent_id: object,
    key: str,
    desired: int,
) -> None:
    """Освобождает занятую позицию, сохраняя относительный порядок соседей."""
    field = getattr(model, parent)
    rows = (
        await db.execute(
            select(model.id, model.position)
            .where(field == parent_id, model.id != key, model.position >= desired)
            .order_by(model.position)
        )
    ).all()
    displaced = []
    for rid, pos in rows:
        if pos != desired + len(displaced):
            break
        displaced.append((rid, pos))
    if not displaced:
        return
    existing = await db.get(model, key)
    if existing:
        maximum = await db.scalar(
            select(func.max(model.position)).where(field == parent_id)
        )
        existing.position = max(maximum or 0, desired) + 2
        await db.flush()
    for rid, pos in reversed(displaced):
        await db.execute(update(model).where(model.id == rid).values(position=pos + 1))


async def publish(db: AsyncSession, kind: str, data: Doc, old: Doc | None) -> None:
    """Применяет проверенный документ, не удаляя использованные сущности."""
    d = data.copy()
    key = d["id"]
    if kind == "quiz":
        if old and any(
            d[k] != old[k]
            for k in ("is_extra_practice", "subject_id", "source_question_id")
        ):
            raise ContentError("Стабильный ID привязан к банку и исходному вопросу")
        linked = await db.scalar(
            text("""SELECT count(*) FROM theory_concepts t
          JOIN lessons l ON t.lesson_id=l.id JOIN chapters c ON l.chapter_id=c.id
          JOIN concept_source_questions m ON m.concept_id=t.id
          WHERE t.id=:concept_id AND l.id=:lesson_id AND c.subject_id=:subject_id
          AND m.source_question_id=:source_question_id"""),
            d,
        )
        if not linked:
            raise ContentError(
                "Исходный вопрос не связан с выбранным концептом и уроком"
            )
        source = await db.get(SourceQuestion, d["source_question_id"])
        if (
            not d["is_extra_practice"]
            and source.source_code
            and d["code"] != source.source_code
        ):
            raise ContentError("Сохраните код исходного вопроса")
        if (
            not d["is_extra_practice"]
            and d["prompt"] != source.question
            and not d.get("adaptation_reason")
        ):
            raise ContentError("Укажите причину адаптации формулировки")
        sid, extra, pos = (
            d.pop("subject_id"),
            d.pop("is_extra_practice"),
            d.pop("position"),
        )
        if not d.get("adaptation_reason"):
            d.pop("adaptation_reason", None)
        if old:
            d["version"] = max(old["version"] + 1, d["version"])
        await write_question(db, sid, d, extra)
        await db.execute(
            update(TestQuestion).where(TestQuestion.id == key).values(position=pos)
        )
        return
    model = MODELS[kind]
    parent = {"subject": "course_id", "chapter": "subject_id", "lesson": "chapter_id"}[
        kind
    ]
    if old and old[parent] != d[parent]:
        raise ContentError("Стабильная запись уже принадлежит другому родителю")
    if kind == "chapter":
        if old and old["source_section_id"] != d["source_section_id"]:
            raise ContentError("Исходная секция существующей главы закреплена")
        if not await db.get(Subject, d["subject_id"]):
            raise ContentError("Сначала создайте предмет")
        section = await db.get(SourceSection, d["source_section_id"])
        if section and section.subject_id != d["subject_id"]:
            raise ContentError("Исходная секция принадлежит другому предмету")
        if not section:
            db.add(
                SourceSection(
                    id=d["source_section_id"],
                    title=d["title"],
                    subject_id=d["subject_id"],
                    position=d["position"],
                )
            )
            await db.flush()
    await position(db, model, parent, d[parent], key, d["position"])
    concepts = d.pop("concepts", [])
    if kind == "lesson":
        chapter = await db.get(Chapter, d["chapter_id"])
        if not chapter:
            raise ContentError("Глава не найдена")
        allowed = set(
            await db.scalars(
                select(SourceQuestion.id).where(
                    SourceQuestion.section_id == chapter.source_section_id
                )
            )
        )
        if any(not set(c["source_question_ids"]) <= allowed for c in concepts):
            raise ContentError("Исходный вопрос принадлежит другой главе")
        if old:
            d["version"] = max(old["version"] + 1, d["version"])
    await upsert(db, model, dict(d, is_listed=True), ["id"])
    if kind != "lesson":
        return
    existing = (
        await db.execute(
            select(TheoryConcept.id, TheoryConcept.lesson_id).where(
                TheoryConcept.id.in_([c["id"] for c in concepts])
            )
        )
    ).all()
    if any(owner != key for _, owner in existing):
        raise ContentError("ID концепта занят другим уроком")
    prior = set(
        await db.scalars(select(TheoryConcept.id).where(TheoryConcept.lesson_id == key))
    )
    if prior - {c["id"] for c in concepts}:
        raise ContentError("Чтобы убрать концепт, отметьте его архивным")
    if prior:
        offset = 1 + max(
            len(concepts),
            await db.scalar(
                select(func.max(TheoryConcept.position)).where(
                    TheoryConcept.lesson_id == key
                )
            )
            or 0,
        )
        await db.execute(
            update(TheoryConcept)
            .where(TheoryConcept.lesson_id == key)
            .values(position=TheoryConcept.position + offset)
        )
    for i, concept in enumerate(concepts):
        c = concept.copy()
        sources = c.pop("source_question_ids")
        c["comparison_table"] = c.pop("table")
        c["is_listed"] = not c.pop("archived")
        await upsert(db, TheoryConcept, dict(c, position=i, lesson_id=key), ["id"])
        await db.execute(
            delete(ConceptSourceQuestion).where(
                ConceptSourceQuestion.concept_id == c["id"]
            )
        )
        db.add_all(
            ConceptSourceQuestion(concept_id=c["id"], source_question_id=n)
            for n in sources
        )
    await db.flush()


async def save(
    db: AsyncSession,
    actor: str,
    kind: str,
    key: str,
    doc: Doc,
    action: str,
    expected: str,
) -> None:
    """Сохраняет черновик или публикует его с проверкой конкурентных изменений."""
    if (
        kind not in MODELS
        or not isinstance(key, str)
        or not re.fullmatch(ID_PATTERN, key)
        or doc.get("id") != key
    ):
        raise ContentError("Некорректный тип или стабильный ID")
    await lock(db)
    if expected != await revision(db, kind, key):
        raise ContentError("Конфликт версий. Перечитайте карточку")
    rec = await db.get(EditorialRecord, (kind, key))
    if rec is None:
        rec = EditorialRecord(kind=kind, key=key, revision=0, state="draft", label=key)
        db.add(rec)
    if action == "draft":
        rec.draft = doc
    elif action == "publish":
        data = clean(kind, doc)
        await publish(db, kind, data, await live(db, kind, key))
        rec.draft = None
        rec.state = "published"
    elif action in {"archive", "unpublish"}:
        model = MODELS[kind]
        field = "is_available" if kind == "quiz" else "is_listed"
        await db.execute(update(model).where(model.id == key).values({field: False}))
        rec.state = "archived" if action == "archive" else "draft"
        rec.draft = doc
    else:
        raise ContentError("Неизвестная операция")
    rec.label = str(doc.get("title") or doc.get("prompt") or key)[:255]
    rec.revision += 1
    audit(db, actor, action, f"{kind}/{key}", f"{rec.label} · ревизия {rec.revision}")
    await db.flush()


async def validate_publication(db: AsyncSession) -> None:
    """Требует основное задание для каждого доступного исходного вопроса."""
    missing = await db.scalar(
        text("""
        WITH links AS (
            SELECT m.source_question_id, t.id AS concept_id, l.id AS lesson_id
            FROM published_lessons l JOIN theory_concepts t ON t.lesson_id=l.id
            JOIN concept_source_questions m ON m.concept_id=t.id WHERE t.is_listed
        ), eligible AS (
            SELECT x.source_question_id FROM links x JOIN test_questions q
              USING (source_question_id, concept_id, lesson_id)
            WHERE q.is_available AND NOT q.is_extra_practice
        )
        SELECT source_question_id FROM (
            (SELECT source_question_id FROM links EXCEPT SELECT * FROM eligible)
            UNION ALL
            SELECT q.source_question_id FROM test_questions q
            JOIN published_lessons l ON l.id=q.lesson_id
            JOIN theory_concepts c ON c.id=q.concept_id AND c.is_listed
            WHERE q.is_available AND NOT EXISTS (
              SELECT 1 FROM links x WHERE x.source_question_id=q.source_question_id
              AND x.concept_id=q.concept_id AND x.lesson_id=q.lesson_id
            )
        ) missing ORDER BY source_question_id LIMIT 1
    """)
    )
    if missing is not None:
        raise ContentError(
            f"Вопрос {missing}: проверьте основное задание и связь с теорией"
        )
