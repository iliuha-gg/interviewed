"""Календарная активность по часовому поясу пользователя."""

from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.modules.analytics.queries import FACTS, rows
from interview_app.modules.quiz.service import percent

Period = Literal["7d", "30d", "90d", "all"]
Bucket = Literal["day", "week", "month"]

DAILY = f"""
WITH facts AS ({FACTS}), events AS (
 SELECT confirmed_at AS at,1 AS answers,(grade IS TRUE)::int AS correct,
 (grade IS FALSE)::int AS incorrect,0 AS tests,0 AS lessons,0 AS new_ids
 FROM facts WHERE confirmed_at IS NOT NULL
 UNION ALL SELECT min(confirmed_at),0,0,0,0,0,1 FROM facts
 WHERE confirmed_at IS NOT NULL GROUP BY source_question_id
 UNION ALL SELECT finished_at,0,0,0,1,0,0 FROM quiz_attempts
 WHERE user_id=:uid AND bank=:bank AND status='completed'
 UNION ALL SELECT completed_at,0,0,0,0,1,0 FROM lesson_completions WHERE user_id=:uid
)
SELECT timezone(:tz,at)::date AS day,sum(answers)::int AS answered,
 sum(correct)::int AS correct,sum(incorrect)::int AS incorrect,sum(tests)::int
    AS completed_tests,
 sum(lessons)::int AS lesson_completions,sum(new_ids)::int AS new_questions
FROM events GROUP BY day ORDER BY day
"""

DAYS = """
SELECT DISTINCT timezone(:tz,at)::date AS day FROM (
 SELECT completed_at AS at FROM lesson_completions WHERE user_id=:uid
 UNION ALL SELECT i.confirmed_at FROM quiz_items i JOIN quiz_attempts a ON
    a.id=i.attempt_id
 WHERE a.user_id=:uid AND i.confirmed_at IS NOT NULL
) activity ORDER BY day
"""

RECENT = """
SELECT at,kind,reference FROM (
 SELECT completed_at AS at,'lesson_completed' AS kind,lesson_id AS reference
 FROM lesson_completions WHERE user_id=:uid
 UNION ALL SELECT i.confirmed_at,'answer',i.attempt_id::text FROM quiz_items i
 JOIN quiz_attempts a ON a.id=i.attempt_id WHERE a.user_id=:uid AND
    i.confirmed_at IS NOT NULL
 UNION ALL SELECT finished_at,'test_completed',id::text FROM quiz_attempts
 WHERE user_id=:uid AND status='completed'
) events ORDER BY at DESC,kind,reference LIMIT 5
"""


def streaks(days: list[date], today: date) -> dict[str, Any]:
    """Считает серии уникальных дней; вчерашняя серия ещё может продолжиться."""
    previous = None
    run = longest = 0
    ordered = sorted(set(days))
    for day in ordered:
        run = run + 1 if previous and day - previous == timedelta(days=1) else 1
        longest = max(run, longest)
        previous = day
    return dict(
        current=run if previous and (today - previous).days in (0, 1) else 0,
        longest=longest,
        active_days=len(ordered),
        last_activity_date=previous,
    )


async def streak(db: AsyncSession, uid: UUID, tz: ZoneInfo) -> dict[str, Any]:
    """Учитывает завершения уроков и подтверждения в обоих банках."""
    dates = await rows(db, DAYS, uid, "main", tz=tz.key)
    return streaks([row["day"] for row in dates], datetime.now(tz).date())


def bucket_start(day: date, bucket: Bucket) -> date:
    """Определяет начало локальной недели ISO, месяца или дня."""
    if bucket == "week":
        return day - timedelta(days=day.weekday())
    if bucket == "month":
        return day.replace(day=1)
    return day


async def timeline(
    db: AsyncSession, uid: UUID, bank: str, tz: ZoneInfo, period: Period, bucket: Bucket
) -> list[dict[str, Any]]:
    """Группирует дневные суммы и переносит накопленный охват через границу окна."""
    data = {r["day"]: r for r in await rows(db, DAILY, uid, bank, tz=tz.key)}
    today = datetime.now(UTC).astimezone(tz).date()
    first = (
        min(data, default=today)
        if period == "all"
        else today - timedelta(days=int(period[:-1]) - 1)
    )
    denominator = (
        await rows(db, "SELECT count(*) AS n FROM source_questions", uid, bank)
    )[0]["n"]
    covered = sum(r["new_questions"] for d, r in data.items() if d < first)
    groups = {}
    day = first
    names = (
        "answered",
        "correct",
        "incorrect",
        "completed_tests",
        "lesson_completions",
        "new_questions",
    )
    while day <= today:
        start = bucket_start(day, bucket)
        row = groups.setdefault(
            start, dict(start=start, from_date=day, **dict.fromkeys(names, 0))
        )
        activity = data.get(day, {})
        for name in names:
            row[name] += activity.get(name, 0)
        covered += activity.get("new_questions", 0)
        row.update(
            through_date=day,
            unique_covered=covered,
            coverage_percent=percent(covered, denominator),
            accuracy_percent=percent(row["correct"], row["correct"] + row["incorrect"]),
        )
        day += timedelta(days=1)
    return list(groups.values())
