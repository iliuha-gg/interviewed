"""Повторяемый импорт проверенных JSON-материалов в PostgreSQL."""

import argparse
import asyncio
import hashlib
import json
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.core.config import get_settings
from interview_app.core.logging import configure_logging
from interview_app.db.session import async_session_factory
from interview_app.modules.catalog.models import (
    Chapter,
    ConceptSourceQuestion,
    Lesson,
    SourceQuestion,
    SourceSection,
    Subject,
    TestOption,
    TestQuestion,
    TestQuestionVersion,
    TheoryConcept,
)

logger = logging.getLogger(__name__)


def read_json(path: Path) -> dict[str, Any]:
    """Читает JSON и сообщает путь в ошибке формата."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Не удалось прочитать {path}: {error}") from error


def content_hash(item: dict[str, Any]) -> str:
    """Вычисляет стабильный хеш содержимого версии задания."""
    payload = json.dumps(
        item, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


async def upsert(
    session: AsyncSession,
    model: type[Any],
    values: dict[str, Any],
    conflict_columns: list[str],
) -> None:
    """Добавляет запись или обновляет её импортируемые поля."""
    statement = insert(model).values(**values)
    update_values = {
        key: getattr(statement.excluded, key)
        for key in values
        if key not in conflict_columns
    }
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=conflict_columns,
            set_=update_values,
        )
    )


async def import_source_bank(
    session: AsyncSession,
    root: Path,
    course: dict[str, Any],
) -> int:
    """Импортирует каталог, 29 исходных глав и полный банк вопросов."""
    bank = read_json(root / "questions.json")
    subjects = course["subjects"]
    subject_positions = {item["id"]: index for index, item in enumerate(subjects)}
    for position, item in enumerate(subjects):
        await upsert(
            session,
            Subject,
            {
                "id": item["id"],
                "course_id": course["course_id"],
                "title": item["title"],
                "position": position,
            },
            ["id"],
        )

    question_count = 0
    for position, section in enumerate(bank["sections"]):
        if section["subject_id"] not in subject_positions:
            raise ValueError(f"Неизвестный предмет {section['subject_id']}")
        await upsert(
            session,
            SourceSection,
            {
                "id": section["id"],
                "subject_id": section["subject_id"],
                "title": section["title"],
                "position": position,
            },
            ["id"],
        )
        for question in section["questions"]:
            await upsert(
                session,
                SourceQuestion,
                {
                    "id": question["id"],
                    "section_id": section["id"],
                    "source_page": question.get("source_page"),
                    "is_priority": question["is_priority"],
                    "question": question["question"],
                    "source_code": question.get("source_code"),
                },
                ["id"],
            )
            question_count += 1
    return question_count


async def import_theory(
    session: AsyncSession,
    root: Path,
    subject: dict[str, Any],
) -> tuple[int, int]:
    """Импортирует главы и только опубликованные учебные материалы."""
    theory = read_json(root / subject["theory_file"])
    lesson_count = 0
    concept_count = 0
    for chapter_position, chapter in enumerate(theory["chapters"]):
        await upsert(
            session,
            Chapter,
            {
                "id": chapter["id"],
                "subject_id": subject["id"],
                "source_section_id": chapter["source_section_id"],
                "title": chapter["title"],
                "status": chapter["status"],
                "position": chapter_position,
            },
            ["id"],
        )
        if chapter["status"] != "published":
            continue
        for lesson_position, lesson in enumerate(chapter["lessons"]):
            await upsert(
                session,
                Lesson,
                {
                    "id": lesson["id"],
                    "chapter_id": chapter["id"],
                    "version": lesson["version"],
                    "title": lesson["title"],
                    "overview": lesson["overview"],
                    "practice": lesson["practice"],
                    "position": lesson_position,
                },
                ["id"],
            )
            lesson_count += 1
            for concept_position, concept in enumerate(lesson["concepts"]):
                await upsert(
                    session,
                    TheoryConcept,
                    {
                        "id": concept["id"],
                        "lesson_id": lesson["id"],
                        "position": concept_position,
                        "title": concept["title"],
                        "explanation": concept["explanation"],
                        "details": concept["details"],
                        "common_mistake": concept["common_mistake"],
                        "example": concept["example"],
                        "comparison_table": concept.get("table"),
                        "interview": concept["interview"],
                        "references": concept.get("references", []),
                    },
                    ["id"],
                )
                for source_question_id in concept["source_question_ids"]:
                    statement = insert(ConceptSourceQuestion).values(
                        concept_id=concept["id"],
                        source_question_id=source_question_id,
                    )
                    await session.execute(
                        statement.on_conflict_do_nothing(
                            index_elements=["concept_id", "source_question_id"]
                        )
                    )
                concept_count += 1
    return lesson_count, concept_count


async def import_test_questions(
    session: AsyncSession,
    root: Path,
    subject: dict[str, Any],
) -> int:
    """Импортирует задания, не изменяя уже записанную версию задним числом."""
    tests = read_json(root / subject["test_file"])
    retained = [
        q["id"] for group in ("questions", "extra_practice") for q in tests[group]
    ]
    await session.execute(
        update(TestQuestion)
        .where(
            TestQuestion.subject_id == subject["id"], TestQuestion.id.not_in(retained)
        )
        .values(is_available=False)
    )
    imported = 0
    for group, is_extra in (("questions", False), ("extra_practice", True)):
        for item in tests[group]:
            await write_question(session, subject["id"], item, is_extra)
            imported += 1
    return imported


async def write_question(
    session: AsyncSession, subject_id: str, item: dict[str, Any], is_extra: bool
) -> None:
    """Записывает текущую привязку и добавляет только новую неизменяемую версию."""
    await upsert(
        session,
        TestQuestion,
        {
            "id": item["id"],
            "subject_id": subject_id,
            "source_question_id": item["source_question_id"],
            "lesson_id": item["lesson_id"],
            "concept_id": item["concept_id"],
            "is_extra_practice": is_extra,
            "current_version": item["version"],
            "is_available": True,
        },
        ["id"],
    )
    digest = content_hash(item)
    stored_hash = await session.scalar(
        select(TestQuestionVersion.content_hash).where(
            TestQuestionVersion.question_id == item["id"],
            TestQuestionVersion.version == item["version"],
        )
    )
    if stored_hash is not None and stored_hash != digest:
        raise ValueError(
            f"Версия {item['id']} v{item['version']} уже существует "
            "с другим содержимым. Увеличьте version."
        )
    if stored_hash is None:
        session.add(
            TestQuestionVersion(
                question_id=item["id"],
                version=item["version"],
                question_type=item["type"],
                prompt=item["prompt"],
                code=item.get("code"),
                adaptation_reason=item.get("adaptation_reason"),
                correct_option_id=item["correct_option_id"],
                content_hash=digest,
            )
        )
        await session.flush()
        for position, option in enumerate(item["options"]):
            session.add(
                TestOption(
                    question_id=item["id"],
                    question_version=item["version"],
                    id=option["id"],
                    position=position,
                    text=option["text"],
                    explanation=option["explanation"],
                )
            )


async def import_content(session: AsyncSession, root: Path) -> dict[str, int]:
    """Атомарно импортирует полный исходный банк и опубликованный контент."""
    await session.execute(text("SELECT pg_advisory_xact_lock(606001)"))
    course = read_json(root / "course.json")
    if await session.scalar(text("SELECT EXISTS (SELECT 1 FROM admin_edits)")):
        # После первой редакции используем те же проверки конфликтов, что и в панели.
        from interview_app.modules.admin.transfer import apply_bundle

        files = {
            "course.json": course,
            "questions.json": read_json(root / "questions.json"),
        }
        for subject in course["subjects"]:
            for field in ("theory_file", "test_file"):
                name = subject[field]
                files[name] = read_json(root / name)
        bundle = {"files": files}
        preview = await apply_bundle(session, "CLI", bundle, "", "", False)
        if preview["counts"].get("changed") or preview["counts"].get("added"):
            await apply_bundle(session, "CLI", bundle, "", "", True, preview["receipt"])
        lessons = [
            lesson
            for subject in course["subjects"]
            for chapter in files[subject["theory_file"]]["chapters"]
            if chapter["status"] == "published"
            for lesson in chapter["lessons"]
        ]
        return {
            "source_questions": sum(
                len(s["questions"]) for s in files["questions.json"]["sections"]
            ),
            "lessons": len(lessons),
            "concepts": sum(len(lesson["concepts"]) for lesson in lessons),
            "test_questions": sum(
                len(files[s["test_file"]][group])
                for s in course["subjects"]
                for group in ("questions", "extra_practice")
            ),
        }
    counters = {
        "source_questions": await import_source_bank(session, root, course),
        "lessons": 0,
        "concepts": 0,
        "test_questions": 0,
    }
    for subject in course["subjects"]:
        lessons, concepts = await import_theory(session, root, subject)
        counters["lessons"] += lessons
        counters["concepts"] += concepts
        counters["test_questions"] += await import_test_questions(
            session, root, subject
        )
    return counters


async def run_import(root: Path) -> dict[str, int]:
    """Запускает импорт в отдельной транзакции."""
    async with async_session_factory() as session, session.begin():
        return await import_content(session, root)


def main() -> None:
    """Точка входа CLI импорта учебных материалов."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--content-root", type=Path)
    arguments = parser.parse_args()
    settings = get_settings()
    configure_logging(settings.log_level)
    root = arguments.content_root or settings.content_root
    counters = asyncio.run(run_import(root))
    logger.info("Импорт завершён: %s", counters)


if __name__ == "__main__":
    main()
