"""Интеграционная проверка миграции, импорта и публичного API."""

import json
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from interview_app.db.session import get_session
from interview_app.main import app
from interview_app.modules.catalog.importer import import_content
from interview_app.modules.catalog.models import (
    Lesson,
    SourceQuestion,
    Subject,
    TheoryConcept,
)
from interview_app.modules.catalog.models import (
    TestQuestion as CatalogQuestion,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONTENT_ROOT = PROJECT_ROOT / "source_materials" / "source_materials"


def published() -> dict[str, int]:
    """Ожидаемые количества считаются из файлов: объём контента растёт по этапам."""
    course = json.loads((CONTENT_ROOT / "course.json").read_text())
    lessons = concepts = items = 0
    for subject in course["subjects"]:
        theory = json.loads((CONTENT_ROOT / subject["theory_file"]).read_text())
        for chapter in theory["chapters"]:
            lessons += len(chapter["lessons"])
            concepts += sum(len(x["concepts"]) for x in chapter["lessons"])
        tests = json.loads((CONTENT_ROOT / subject["test_file"]).read_text())
        items += len(tests["questions"]) + len(tests.get("extra_practice", []))
    return {"lessons": lessons, "concepts": concepts, "test_questions": items}


@pytest.mark.integration
@pytest.mark.asyncio
async def test_repeatable_import_and_public_api(
    migrated_database_url: str,
) -> None:
    engine = create_async_engine(migrated_database_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as session:
            async with session.begin():
                first = await import_content(session, CONTENT_ROOT)
            async with session.begin():
                second = await import_content(session, CONTENT_ROOT)

            assert first == second == {"source_questions": 800, **published()}
            counts = {
                "subjects": await session.scalar(
                    select(func.count()).select_from(Subject)
                ),
                "source_questions": await session.scalar(
                    select(func.count()).select_from(SourceQuestion)
                ),
                "lessons": await session.scalar(
                    select(func.count()).select_from(Lesson)
                ),
                "concepts": await session.scalar(
                    select(func.count()).select_from(TheoryConcept)
                ),
                "test_questions": await session.scalar(
                    select(func.count()).select_from(CatalogQuestion)
                ),
            }
            assert counts == {
                "subjects": 18,
                "source_questions": 800,
                **published(),
            }

        async def override_session() -> AsyncIterator[AsyncSession]:
            async with session_factory() as session:
                yield session

        app.dependency_overrides[get_session] = override_session
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            health = await client.get("/health")
            catalog = await client.get("/api/v1/catalog/subjects")
            python_theory = await client.get("/api/v1/catalog/subjects/python/theory")
            missing = await client.get("/api/v1/catalog/subjects/unknown/theory")

        assert health.json() == {"status": "ok", "database": "connected"}
        assert health.status_code == 200
        assert catalog.status_code == 200
        assert len(catalog.json()) == 18
        python_item = next(item for item in catalog.json() if item["id"] == "python")
        assert python_item["source_question_count"] == 125
        assert python_item["published_question_count"] == 125
        assert python_theory.status_code == 200
        assert len(python_theory.json()["chapters"][0]["lessons"]) == 7
        assert "correct_option_id" not in python_theory.text
        assert missing.status_code == 404
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()
