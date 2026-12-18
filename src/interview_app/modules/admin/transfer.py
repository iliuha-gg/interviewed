"""Обмен JSON-файлами курса, проверка области и конфликтов импорта."""

from collections import Counter

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.modules.admin import content as ed
from interview_app.modules.admin.models import EditorialRecord
from interview_app.modules.admin.security import audit
from interview_app.modules.catalog.importer import content_hash
from interview_app.modules.catalog.models import SourceQuestion, SourceSection

type Docs = dict[tuple[str, str], dict]


async def snapshot(
    db: AsyncSession, subject: str = "", chapter: str = ""
) -> tuple[Docs, dict, dict]:
    """Получает документы ограниченным числом запросов без загрузки пользователей."""
    docs = {}
    states = {}
    for kind, sql in ed.LIVE.items():
        where = []
        if subject:
            where.append("subject_id=:subject")
        if chapter:
            if kind == "subject":
                where.append("id=(SELECT subject_id FROM chapters WHERE id=:chapter)")
            else:
                where.append("chapter_id=:chapter")
        result = await db.execute(
            text(
                "SELECT id,doc,visible FROM ("
                + sql
                + ") d "
                + ("WHERE " + " AND ".join(where) if where else "")
                + " ORDER BY position,id"
            ),
            {"subject": subject, "chapter": chapter},
        )
        for key, doc, visible in result:
            docs[kind, key] = doc
            states[kind, key] = "published" if visible else "draft"
    records = {
        (r.kind, r.key): r
        for r in await db.scalars(
            select(EditorialRecord).order_by(EditorialRecord.kind, EditorialRecord.key)
        )
    }
    return docs, states, records


def tag(doc: dict | None, rec: EditorialRecord | None) -> str:
    """Возвращает общий для форм и файлов маркер редакции."""
    return content_hash({"doc": doc, "rev": rec.revision if rec else 0})


async def export(db: AsyncSession, subject: str = "", chapter: str = "") -> dict:
    """Упаковывает привычные course/questions/theory/tests в один JSON."""
    docs, states, records = await snapshot(db, subject, chapter)
    chapters = {}
    subjects = {}
    files = {
        "course.json": {
            "schema_version": 1,
            "course_id": "python-backend",
            "language": "ru",
            "subjects": [],
        },
        "questions.json": {"schema_version": 1, "sections": []},
    }
    bases = {}
    for (kind, key), source in docs.items():
        d = source.copy()
        bases[kind + "/" + key] = tag(source, records.get((kind, key)))
        rec = records.get((kind, key))
        d["_state"] = (
            "archived" if rec and rec.state == "archived" else states[kind, key]
        )
        if kind == "subject":
            theory = f"theory/{key}.json"
            tests = f"tests/{key}.json"
            files[theory] = {"subject_id": key, "chapters": []}
            files[tests] = {"subject_id": key, "questions": [], "extra_practice": []}
            d.update(theory_file=theory, test_file=tests, source_section_ids=[])
            files["course.json"]["subjects"].append(d)
            subjects[key] = d
        elif kind == "chapter":
            sid = d.pop("subject_id")
            subjects[sid]["source_section_ids"].append(d["source_section_id"])
            d["lessons"] = []
            files[subjects[sid]["theory_file"]]["chapters"].append(d)
            chapters[key] = d
        elif kind == "lesson":
            chapters[d.pop("chapter_id")]["lessons"].append(d)
        else:
            sid = d.pop("subject_id")
            group = "extra_practice" if d.pop("is_extra_practice") else "questions"
            files[subjects[sid]["test_file"]][group].append(d)
    section_map = {}
    stmt = select(SourceSection).order_by(SourceSection.position)
    if subject or chapter:
        stmt = stmt.where(
            SourceSection.id.in_([v["source_section_id"] for v in chapters.values()])
        )
    for s in await db.scalars(stmt):
        entry = dict(
            id=s.id,
            subject_id=s.subject_id,
            title=s.title,
            position=s.position,
            questions=[],
        )
        files["questions.json"]["sections"].append(entry)
        section_map[s.id] = entry
    for q in await db.scalars(
        select(SourceQuestion)
        .where(SourceQuestion.section_id.in_(section_map))
        .order_by(SourceQuestion.id)
    ):
        section_map[q.section_id]["questions"].append(
            dict(
                id=q.id,
                question=q.question,
                source_page=q.source_page,
                is_priority=q.is_priority,
                source_code=q.source_code,
            )
        )
    drafts = []
    for k, r in records.items():
        if r.draft is None:
            continue
        if subject or chapter:
            d = r.draft
            belongs = (
                k in docs
                or (k[0] == "subject" and k[1] == subject and not chapter)
                or (not chapter and d.get("subject_id") == subject)
                or d.get("chapter_id") in chapters
                or d.get("lesson_id") in {i for kind, i in docs if kind == "lesson"}
            )
            if not belongs:
                continue
        drafts.append(dict(kind=k[0], id=k[1], doc=r.draft, state=r.state))
        bases[k[0] + "/" + k[1]] = tag(docs.get(k), r)
    return {"files": files, "bases": bases, "drafts": drafts}


def unpack(bundle: dict, subject: str, chapter: str) -> tuple[list, list, list]:
    """Проверяет ID, принадлежность вложений и ограничивает выбранную область."""
    files = bundle.get("files", bundle)
    plan = []
    seen = set()
    sections = []
    selected = set()
    all_sources = set()

    def add(kind: str, d: dict) -> None:
        state = d.pop("_state", "published")
        ident = (kind, d["id"])
        if ident in seen or state not in {"published", "draft", "archived"}:
            raise ed.ContentError(f"Повтор или неверный статус {ident}")
        seen.add(ident)
        plan.append((kind, ed.clean(kind, d), state))

    for idx, sub in enumerate(files["course.json"]["subjects"]):
        sid = sub["id"]
        if subject and sid != subject:
            continue
        theory = files[sub["theory_file"]]
        quiz = files[sub["test_file"]]
        if theory["subject_id"] != sid or quiz["subject_id"] != sid:
            raise ed.ContentError("Предмет файла не совпадает с каталогом")
        children = [c for c in theory["chapters"] if not chapter or c["id"] == chapter]
        if chapter and not children:
            continue
        add(
            "subject",
            dict(
                id=sid,
                title=sub["title"],
                position=sub.get("position", idx),
                course_id=sub.get("course_id", files["course.json"]["course_id"]),
                _state=sub.get("_state", "published"),
            ),
        )
        lessons = set()
        for pos, c in enumerate(theory["chapters"]):
            if chapter and c["id"] != chapter:
                continue
            selected.add(c["source_section_id"])
            doc = {k: v for k, v in c.items() if k != "lessons"}
            doc.update(position=c.get("position", pos), subject_id=sid)
            add("chapter", doc)
            for i, lesson in enumerate(c["lessons"]):
                add(
                    "lesson",
                    dict(
                        lesson, chapter_id=c["id"], position=lesson.get("position", i)
                    ),
                )
                lessons.add(lesson["id"])
        for group in ("questions", "extra_practice"):
            for q in quiz[group]:
                if chapter and q["lesson_id"] not in lessons:
                    continue
                add(
                    "quiz",
                    dict(
                        q,
                        subject_id=sid,
                        position=q.get("position", 0),
                        is_extra_practice=group == "extra_practice",
                    ),
                )
    for s in files["questions.json"]["sections"]:
        if (
            subject
            and s["subject_id"] != subject
            or chapter
            and s["id"] not in selected
        ):
            continue
        if s["id"] in {x["id"] for x in sections}:
            raise ed.ContentError("Дублирующийся ID исходной секции")
        for q in s["questions"]:
            if (
                q["id"] in all_sources
                or not isinstance(q["question"], str)
                or not q["question"].strip()
            ):
                raise ed.ContentError("Дублирующийся или пустой исходный вопрос")
            if (
                type(q["id"]) is not int
                or q["id"] < 1
                or not isinstance(q.get("is_priority"), bool)
            ):
                raise ed.ContentError("Проверьте исходный номер и признак приоритета")
            ed.validate_code(q.get("source_code"))
            all_sources.add(q["id"])
        sections.append(s)
    drafts = bundle.get("drafts", [])
    if subject or chapter:
        chapter_ids = {d["id"] for k, d, _ in plan if k == "chapter"}
        lesson_ids = {d["id"] for k, d, _ in plan if k == "lesson"}
        drafts = [
            r
            for r in drafts
            if (r["kind"], r["id"]) in seen
            or (r["doc"].get("subject_id") == subject and subject and not chapter)
            or r["doc"].get("chapter_id") in chapter_ids
            or r["doc"].get("lesson_id") in lesson_ids
        ]
    if not plan and not drafts:
        raise ed.ContentError("Выбранная область пуста")
    return plan, sections, drafts


async def apply_bundle(
    db: AsyncSession,
    actor: str,
    bundle: dict,
    subject: str,
    chapter: str,
    run: bool,
    receipt: str = "",
) -> dict:
    """Выполняет одинаковые проверки для пробного прогона и атомарной записи."""
    await ed.lock(db)
    try:
        plan, sections, drafts = unpack(bundle, subject, chapter)
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ed.ContentError(
            "Неверная структура JSON курса или отсутствует файл"
        ) from exc
    docs, states, records = await snapshot(db)
    bases = bundle.get("bases", {})
    revisions = {k: tag(docs.get(k), records.get(k)) for k in set(docs) | set(records)}
    proof = content_hash(
        {
            "file": content_hash(bundle),
            "subject": subject,
            "chapter": chapter,
            "versions": sorted((k[0], k[1], v) for k, v in revisions.items()),
        }
    )
    if run and proof != receipt:
        raise ed.ContentError("Изменились файл или данные. Повторите пробный импорт")
    counts = Counter()
    changes = []
    transaction = await db.begin_nested()
    try:
        # Сначала каталог, затем исходный банк и зависимости в порядке FK.
        for kind in ("subject", "sources", "chapter", "lesson", "quiz"):
            if kind == "sources":
                source_rows = {
                    q.id: q for q in await db.scalars(select(SourceQuestion))
                }
                section_rows = {
                    s.id: s for s in await db.scalars(select(SourceSection))
                }
                for idx, s in enumerate(sections):
                    current = section_rows.get(s["id"])
                    if current and current.subject_id != s["subject_id"]:
                        raise ed.ContentError("Конфликт владельца исходной секции")
                    if not current:
                        db.add(
                            SourceSection(
                                id=s["id"],
                                subject_id=s["subject_id"],
                                title=s["title"],
                                position=s.get("position", idx),
                            )
                        )
                        await db.flush()
                        counts["added"] += 1
                    for q in s["questions"]:
                        old = source_rows.get(q["id"])
                        values = {
                            k: q.get(k)
                            for k in (
                                "question",
                                "source_code",
                                "source_page",
                                "is_priority",
                            )
                        }
                        if old:
                            if old.section_id != s["id"] or any(
                                getattr(old, k) != v for k, v in values.items()
                            ):
                                raise ed.ContentError(
                                    f"Конфликт исходного вопроса {q['id']}"
                                )
                        else:
                            db.add(
                                SourceQuestion(id=q["id"], section_id=s["id"], **values)
                            )
                            counts["added"] += 1
                await db.flush()
                continue
            for k, d, state in plan:
                if k != kind:
                    continue
                key = d["id"]
                pair = k, key
                old = docs.get(pair)
                record = records.get(pair)
                oldstate = (
                    record.state
                    if record and record.state == "archived"
                    else states.get(pair)
                )
                if old == d and oldstate == state:
                    counts["same"] += 1
                    continue
                original = bases.get(k + "/" + key)
                if (
                    (original or record)
                    and (old or record)
                    and original != revisions.get(pair)
                ):
                    raise ed.ContentError(f"Конфликт редакции {k}/{key}")
                if record and record.draft is not None:
                    raise ed.ContentError(f"Есть редакционный черновик {k}/{key}")
                if (
                    old
                    and "version" in d
                    and old != d
                    and d["version"] <= old["version"]
                ):
                    raise ed.ContentError(f"Нужна более новая версия {key}")
                await ed.save(
                    db, actor, k, key, d, "publish", await ed.revision(db, k, key)
                )
                if state != "published":
                    await ed.save(
                        db,
                        actor,
                        k,
                        key,
                        d,
                        "archive" if state == "archived" else "unpublish",
                        await ed.revision(db, k, key),
                    )
                counts["changed" if old else "added"] += 1
                if len(changes) < 30:
                    changes.append(k + "/" + key)
        draft_keys = set()
        for r in drafts:
            k, key, d = r["kind"], r["id"], r["doc"]
            if (k, key) in draft_keys or k not in ed.MODELS or d.get("id") != key:
                raise ed.ContentError("Неверный или повторный черновик")
            draft_keys.add((k, key))
            old = records.get((k, key))
            draft_state = r.get("state", "draft")
            if draft_state not in {"draft", "archived", "published"}:
                raise ed.ContentError(f"Неизвестное состояние черновика {key}")
            if old and old.draft == d and old.state == draft_state:
                continue
            if old and bases.get(k + "/" + key) != revisions[k, key]:
                raise ed.ContentError(f"Конфликт черновика {key}")
            action = "archive" if draft_state == "archived" else "draft"
            await ed.save(db, actor, k, key, d, action, await ed.revision(db, k, key))
            counts["changed"] += 1
        await ed.validate_publication(db)
        if run:
            audit(
                db, actor, "import", chapter or subject or "course", str(dict(counts))
            )
            await transaction.commit()
        else:
            await transaction.rollback()
    except BaseException:
        if transaction.is_active:
            await transaction.rollback()
        raise
    return dict(counts=dict(counts), changes=changes, receipt=proof)
