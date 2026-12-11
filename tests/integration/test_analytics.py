"""Персональные отчёты через HTTP с откатом данных в выделенной PostgreSQL."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from analytics_fixtures import ROOT, Case, attempt, get, pool
from sqlalchemy import Connection, select, text, update

from interview_app.modules.quiz.models import Attempt, AttemptItem

pytestmark = pytest.mark.integration


async def test_weighted_coverage_history_and_size(case: Case) -> None:
    client, db, _ = case
    extra = await pool(db, True)
    a = await attempt(
        case, extra[:10], 9, bank="extra", when=datetime.now(UTC) - timedelta(days=2)
    )
    b = await attempt(case, extra[:50], 30, bank="extra")
    stats = await get(client, "statistics/overview", bank="extra")
    assert (
        stats["graded_answers"],
        stats["correct"],
        stats["incorrect"],
        stats["accuracy_percent"],
    ) == (60, 39, 21, 65)
    assert stats["unique_attempted"] == len(
        {q["source_question_id"] for q in extra[:50]}
    )
    assert stats["comparable_scores"]["samples"] == 1
    assert stats["comparable_scores"]["best"] == 60
    assert stats["avg_completed_seconds"] == 120
    assert stats["elapsed_seconds"] == 240
    main = await get(client, "statistics/overview")
    assert main["accuracy_percent"] is None and main["total_attempts"] == 0
    assert main["all_banks"]["completed_tests"] == 2
    pages = [
        await get(client, "statistics/attempts", offset=i, limit=1, sort="score")
        for i in (0, 1)
    ]
    assert [page[0]["id"] for page in pages] == [str(a), str(b)]
    history = await get(
        client,
        "statistics/attempts",
        min_score=80,
        max_score=95,
        mode="practice",
        subject_id="python",
        status="completed",
        attempt_type="extra",
        until=datetime.now(UTC).isoformat(),
        since=(datetime.now(UTC) - timedelta(days=3)).isoformat(),
    )
    assert len(history) == 1 and history[0]["id"] == str(a)
    assert (
        await client.get("statistics/attempts?min_score=90&max_score=2")
    ).status_code == 422
    assert (await get(client, "dashboard"))["completed_test_count"] == 2
    for _ in range(20):
        await attempt(case, extra[:50], 40, bank="extra")
    larger = await get(client, "statistics/overview", bank="extra")
    assert (
        larger["submitted_answers"] == 1060
        and larger["unique_attempted"] == stats["unique_attempted"]
    )
    scores = larger["comparable_scores"]
    assert (scores["samples"], scores["best"], scores["average"]) == (21, 80, 79.05)
    series = await get(
        client, "statistics/trends", bank="extra", period="90d", bucket="month"
    )
    assert sum(p["answered"] for p in series) == 1060


async def test_exam_privacy_and_isolation(case: Case) -> None:
    client, db, _ = case
    questions = await pool(db)
    active = await attempt(
        case, questions[:20], 8, answered=12, mode="exam", status="active"
    )
    await attempt(case, questions[:10], 5, mode="exam", status="abandoned")
    routes = [
        "statistics/overview",
        "statistics/subjects",
        "statistics/chapters",
        "statistics/questions",
        "statistics/attempts?sort=score",
        "statistics/attempts?min_score=0",
        "statistics/activity",
        "statistics/trends",
        "statistics/topics",
        "statistics/streaks",
        "dashboard",
    ]

    async def snapshot() -> list[Any]:
        result = [await get(client, r) for r in routes]
        # Только длительность незакрытой попытки зависит от настенных часов.
        result[0].pop("elapsed_seconds")
        for row in result[4]:
            row.pop("duration_seconds")
        result[-1]["resumable_quiz"].pop("elapsed_seconds")
        return result

    old = await snapshot()
    assert old[0]["graded_answers"] == 0 and old[0]["submitted_answers"] == 22
    assert old[4][0]["correct"] is None and old[5] == []
    assert old[0]["unique_correct"] == 0 and old[0]["accuracy_percent"] is None
    assert old[3][0]["latest_result"] is None
    assert old[8] == {"weak": [], "strong": []}
    await db.execute(
        update(AttemptItem)
        .where(
            AttemptItem.attempt_id.in_(
                select(Attempt.id).where(Attempt.user_id == case[2])
            ),
            AttemptItem.correct.is_not(None),
        )
        .values(correct=~AttemptItem.correct)
    )
    await db.commit()
    assert await snapshot() == old
    await db.execute(
        update(Attempt)
        .where(Attempt.id == active)
        .values(status="completed", finished_at=datetime.now(UTC))
    )
    await db.commit()
    summary = await get(client, "statistics/overview")
    assert (
        summary["graded_answers"],
        summary["correct"],
        summary["unanswered_completed"],
    ) == (12, 4, 8)
    scored = await get(client, "statistics/attempts", min_score=0)
    assert len(scored) == 1 and scored[0]["final_score"] == 20
    token = (await client.post("auth/dev/login", json={"account": 86})).json()[
        "access_token"
    ]
    client.headers["Authorization"] = "Bearer " + token
    assert (await get(client, "statistics/overview"))["total_attempts"] == 0
    assert await get(client, "statistics/attempts") == []
    assert (await get(client, "statistics/questions"))[0]["times_attempted"] == 0
    assert all(p["answered"] == 0 for p in await get(client, "statistics/trends"))
    assert (await get(client, "statistics/streaks"))["active_days"] == 0
    del client.headers["Authorization"]
    for route in routes:
        assert (await client.get(route)).status_code == 401


async def test_local_calendar_and_pinned_dimensions(case: Case) -> None:
    client, db, _ = case
    first, second = (await pool(db))[:2]
    # Исторические координаты второго задания до переноса в текущий каталог.
    historical = dict(
        (
            await db.execute(
                text("""
        SELECT s.subject_id,c.id AS chapter_id,min(q.id) AS source_question_id
        FROM source_questions q JOIN source_sections s ON s.id=q.section_id
        JOIN chapters c ON c.source_section_id=s.id WHERE s.subject_id='oop'
        GROUP BY s.subject_id,c.id ORDER BY c.id LIMIT 1
    """)
            )
        )
        .mappings()
        .one()
    )
    second.update(historical)
    midnight = datetime.now(UTC).replace(
        hour=0, minute=0, second=0, microsecond=0
    ) - timedelta(days=2)
    await attempt(case, [first, second], 1, when=midnight - timedelta(minutes=10))
    await attempt(case, [first], 0, when=midnight + timedelta(minutes=10))
    await attempt(case, [first], 1, when=midnight + timedelta(minutes=20))
    subjects = {r["theory"]["id"]: r for r in await get(client, "statistics/subjects")}
    assert (
        subjects["python"]["unique_attempted"] == 1
        and subjects["python"]["correct"] == 2
    )
    assert subjects["oop"]["completed_tests"] == 1 and subjects["oop"]["incorrect"] == 1
    chapters = {r["theory"]["id"]: r for r in await get(client, "statistics/chapters")}
    assert chapters[historical["chapter_id"]]["incorrect"] == 1
    perf = (
        await get(
            client,
            "statistics/questions",
            source_question_id=first["source_question_id"],
        )
    )[0]
    assert (
        perf["times_attempted"],
        perf["accuracy_percent"],
        perf["latest_result"],
        perf["consecutive_correct"],
    ) == (3, 66.67, True, 1)
    archived = (
        await get(
            client,
            "statistics/questions",
            source_question_id=historical["source_question_id"],
        )
    )[0]
    assert (
        archived["subject_id"] == "oop"
        and archived["last_version"] == second["version"]
    )
    for tz, days in [("UTC", 2), ("America/Los_Angeles", 1)]:
        streak = await get(client, "statistics/streaks", tz=tz)
        assert streak["longest"] == streak["active_days"] == days
        points = await get(client, "statistics/activity", tz=tz, period="7d")
        assert len(points) == 7 and sum(p["answered"] > 0 for p in points) == days
        assert points[-1]["unique_covered"] == 2
    assert len(await get(client, "statistics/trends", period="30d")) == 30
    assert (
        sum(
            p["answered"]
            for p in await get(client, "statistics/trends", period="all", bucket="week")
        )
        == 4
    )
    assert (await client.get("statistics/activity?tz=Missing/Zone")).status_code == 422


async def test_migrate_existing_history(case: Case) -> None:
    client, db, uid = case
    question = (await pool(db))[0]
    aid = await attempt(case, [question], 1)
    path = "progress/lessons/" + question["lesson_id"]
    finished = (await client.put(path, json={"revision": 0, "completed": True})).json()
    assert finished["completed_at"]

    def replay(connection: Connection) -> None:
        folder = ScriptDirectory.from_config(
            Config(str(ROOT.parents[1] / "alembic.ini"))
        )
        migration = folder.get_revision("ab482b54c001").module
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
            migration.upgrade()

    connection = await db.connection()
    await connection.run_sync(replay)
    timestamp = (
        await db.execute(
            text("""
        SELECT completed_at FROM lesson_completions WHERE user_id=:uid
    """),
            {"uid": uid},
        )
    ).scalar_one()
    assert timestamp == datetime.fromisoformat(finished["completed_at"])
    pinned = (
        await db.execute(select(AttemptItem).where(AttemptItem.attempt_id == aid))
    ).scalar_one()
    assert (pinned.source_question_id, pinned.chapter_id) == (
        question["source_question_id"],
        question["chapter_id"],
    )
    before = (
        await get(
            client, "statistics/questions", source_question_id=pinned.source_question_id
        )
    )[0]
    # Импорт может снять публикацию и обновить привязку задания к источнику.
    # При полном банке №700 занят: его задание временно уходит в доп. практику.
    await db.execute(
        text("""
        UPDATE test_questions SET is_extra_practice=true
        WHERE source_question_id=700 AND NOT is_extra_practice
    """)
    )
    await db.execute(
        text("""
        UPDATE test_questions SET source_question_id=700,is_available=false
        WHERE id=:qid
    """),
        {"qid": pinned.question_id},
    )
    after = (
        await get(
            client, "statistics/questions", source_question_id=pinned.source_question_id
        )
    )[0]
    assert after == before and after["latest_result"] is True
