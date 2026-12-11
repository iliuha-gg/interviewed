"""Общие фикстуры персональных отчётов в транзакции тестовой PostgreSQL."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import insert, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from interview_app.core.config import get_settings
from interview_app.db.session import get_session
from interview_app.main import create_app
from interview_app.modules.catalog.importer import import_content
from interview_app.modules.quiz.models import Attempt, AttemptItem

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2] / "source_materials/source_materials"
type Case = tuple[AsyncClient, AsyncSession, UUID]


@pytest.fixture
async def case(
    migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Case]:
    engine = create_async_engine(migrated_database_url)
    monkeypatch.setattr(get_settings(), "dev_auth", True)
    try:
        async with engine.connect() as conn:
            transaction = await conn.begin()
            async with AsyncSession(
                conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
            ) as db:
                await import_content(db, ROOT)
                await db.commit()
                app = create_app()

                async def session() -> AsyncIterator[AsyncSession]:
                    yield db

                app.dependency_overrides[get_session] = session
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test/api/v1/"
                ) as client:
                    token = (
                        await client.post("auth/dev/login", json={"account": 85})
                    ).json()
                    client.headers["Authorization"] = "Bearer " + token["access_token"]
                    uid = UUID((await client.get("users/me")).json()["id"])
                    yield client, db, uid
            await transaction.rollback()
    finally:
        await engine.dispose()


async def pool(db: AsyncSession, extra: bool = False) -> list[dict[str, Any]]:
    sql = """
        SELECT q.id AS question_id,q.current_version AS version,q.subject_id,
          q.source_question_id,q.lesson_id,q.concept_id,l.chapter_id,v.correct_option_id,
          ARRAY(SELECT o.id FROM test_options o WHERE o.question_id=q.id
            AND o.question_version=v.version ORDER BY o.position) AS option_order
        FROM test_questions q JOIN lessons l ON l.id=q.lesson_id
        JOIN test_question_versions v ON v.question_id=q.id
            AND v.version=q.current_version
        WHERE q.is_extra_practice=:extra ORDER BY q.source_question_id,q.id
    """
    return [
        dict(row) for row in (await db.execute(text(sql), {"extra": extra})).mappings()
    ]


async def attempt(
    case: Case,
    questions: list[dict[str, Any]],
    correct: int,
    *,
    answered: int | None = None,
    mode: str = "practice",
    bank: str = "main",
    status: str = "completed",
    when: datetime | None = None,
) -> UUID:
    _, db, uid = case
    time = when or datetime.now(UTC) - timedelta(minutes=10)
    confirmed = len(questions) if answered is None else answered
    item = Attempt(
        user_id=uid,
        request_key=uuid4(),
        included_subjects=sorted({q["subject_id"] for q in questions}),
        mode=mode,
        bank=bank,
        requested_count=len(questions),
        total=len(questions),
        answered=confirmed,
        started_at=time - timedelta(seconds=120),
        finished_at=None if status == "active" else time,
        status=status,
    )
    db.add(item)
    await db.flush()
    positions = []
    for i, question in enumerate(questions):
        record = question.copy()
        right = record.pop("correct_option_id")
        selected = (
            right
            if i < correct
            else next(k for k in record["option_order"] if k != right)
        )
        positions.append(
            dict(
                **record,
                attempt_id=item.id,
                position=i + 1,
                selected=selected if i < confirmed else None,
                correct=i < correct if i < confirmed else None,
                confirmed_at=time if i < confirmed else None,
            )
        )
    await db.execute(
        insert(AttemptItem).execution_options(render_nulls=True), positions
    )
    await db.commit()
    return item.id


async def get(client: AsyncClient, route: str, **params: Any) -> Any:
    result = await client.get(route, params=params or None)
    assert result.status_code == 200, result.text
    return result.json()
