"""Сводка платформы по живым данным. Определения метрик — docs/GODE_MODE.md.

Активность: подтверждённые ответы, начатые попытки, завершённые уроки и
последнее открытие урока (история каждого открытия не хранится). «Онлайн»
не считается: показываются активные за 15 минут.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response
from sqlalchemy import text

from interview_app.api.routes.control.deps import DB, allow
from interview_app.core.config import get_settings

router = APIRouter()
Range = Literal["today", "7d", "30d", "90d", "all"]
DAYS = {"7d": 7, "30d": 30, "90d": 90}

ACTIVITY = """
  SELECT a.user_id, i.confirmed_at AS at FROM quiz_items i
    JOIN quiz_attempts a ON a.id = i.attempt_id
    WHERE i.confirmed_at >= :floor
  UNION ALL SELECT user_id, started_at FROM quiz_attempts WHERE started_at >= :floor
  UNION ALL SELECT user_id, completed_at FROM lesson_completions
    WHERE completed_at >= :floor
  UNION ALL SELECT user_id, last_opened_at FROM lesson_progress
    WHERE last_opened_at >= :floor
"""

TOTALS = text(f"""
WITH activity AS ({ACTIVITY}),
scores AS (
  SELECT a.mode, a.finished_at,
         100.0 * count(*) FILTER (WHERE i.correct) / nullif(a.total, 0) AS score
  FROM quiz_attempts a JOIN quiz_items i ON i.attempt_id = a.id
  WHERE a.status = 'completed'
  GROUP BY a.id
)
SELECT
  (SELECT count(*) FROM users WHERE telegram_id > 0) AS users,
  (SELECT count(*) FROM users WHERE telegram_id > 0
     AND created_at >= date_trunc('day', now())) AS new_today,
  (SELECT count(*) FROM users WHERE telegram_id > 0
     AND created_at >= now() - interval '7 days') AS new_7d,
  (SELECT count(*) FROM users WHERE telegram_id > 0
     AND created_at >= now() - interval '30 days') AS new_30d,
  (SELECT count(*) FROM users WHERE telegram_id > 0
     AND created_at >= :start) AS new_period,
  (SELECT count(*) FROM users WHERE telegram_id > 0
     AND created_at >= :prev AND created_at < :start) AS new_prev,
  (SELECT count(DISTINCT user_id) FROM activity
     WHERE at >= now() - interval '1 day') AS dau,
  (SELECT count(DISTINCT user_id) FROM activity
     WHERE at >= now() - interval '7 days') AS wau,
  (SELECT count(DISTINCT user_id) FROM activity
     WHERE at >= now() - interval '30 days') AS mau,
  (SELECT count(DISTINCT user_id) FROM (
     SELECT user_id, at FROM activity
     UNION ALL SELECT id, last_login_at FROM users) r
     WHERE at >= now() - interval '15 minutes') AS recent,
  (SELECT count(DISTINCT user_id) FROM activity WHERE at >= :start) AS active_period,
  (SELECT count(DISTINCT user_id) FROM activity
     WHERE at >= :prev AND at < :start) AS active_prev,
  (SELECT count(*) FROM control_user_access WHERE state = 'approved') AS approved,
  (SELECT count(*) FROM control_user_access WHERE state = 'requested') AS pending,
  (SELECT count(*) FROM users WHERE NOT is_active) AS blocked,
  (SELECT count(*) FROM control_admins WHERE status = 'active'
     AND (expires_at IS NULL OR expires_at > now())) AS admins,
  (SELECT count(*) FROM scores WHERE mode = 'practice') AS practice_total,
  (SELECT count(*) FROM scores WHERE mode = 'exam') AS exam_total,
  (SELECT count(*) FROM scores WHERE mode = 'practice'
     AND finished_at >= :start) AS practice_period,
  (SELECT count(*) FROM scores WHERE mode = 'practice'
     AND finished_at >= :prev AND finished_at < :start) AS practice_prev,
  (SELECT count(*) FROM scores WHERE mode = 'exam'
     AND finished_at >= :start) AS exam_period,
  (SELECT count(*) FROM scores WHERE mode = 'exam'
     AND finished_at >= :prev AND finished_at < :start) AS exam_prev,
  (SELECT round(avg(score), 1) FROM scores WHERE mode = 'practice'
     AND finished_at >= :start) AS practice_score,
  (SELECT round(avg(score), 1) FROM scores WHERE mode = 'exam'
     AND finished_at >= :start) AS exam_score,
  (SELECT count(*) FROM lesson_completions WHERE completed_at >= :start)
     AS lessons_period,
  (SELECT count(*) FROM lesson_completions
     WHERE completed_at >= :prev AND completed_at < :start) AS lessons_prev,
  (SELECT count(DISTINCT (user_id, lesson_id)) FROM lesson_completions)
     AS lessons_total,
  (SELECT count(*) FROM test_questions q JOIN published_lessons l ON l.id = q.lesson_id
     WHERE q.is_available) AS questions,
  (SELECT count(*) FROM theory_concepts WHERE is_listed) AS concepts,
  (SELECT count(*) FROM subjects WHERE is_listed) AS subjects
""")

SERIES = text(f"""
WITH buckets AS (
  SELECT generate_series(date_trunc(:unit, CAST(:start AS timestamptz)),
                         date_trunc(:unit, now()),
                         CAST(:step AS interval)) AS b
),
activity AS ({ACTIVITY})
SELECT to_char(b, :fmt) AS x,
  (SELECT count(*) FROM users u WHERE u.telegram_id > 0
     AND date_trunc(:unit, u.created_at) = b) AS registrations,
  (SELECT count(*) FROM users u WHERE u.telegram_id > 0
     AND u.created_at < b + CAST(:step AS interval)) AS growth,
  (SELECT count(DISTINCT user_id) FROM activity
     WHERE date_trunc(:unit, at) = b) AS active,
  (SELECT count(*) FROM lesson_completions
     WHERE date_trunc(:unit, completed_at) = b) AS lessons,
  (SELECT count(*) FROM quiz_attempts WHERE mode = 'practice' AND status = 'completed'
     AND date_trunc(:unit, finished_at) = b) AS practice,
  (SELECT count(*) FROM quiz_attempts WHERE mode = 'exam' AND status = 'completed'
     AND date_trunc(:unit, finished_at) = b) AS exams
FROM buckets ORDER BY b
""")

SUBJECTS = text("""
SELECT s.title AS x, count(DISTINCT a.user_id) AS y
FROM quiz_items i JOIN quiz_attempts a ON a.id = i.attempt_id
JOIN subjects s ON s.id = i.subject_id
WHERE i.confirmed_at >= :start
GROUP BY s.id, s.title ORDER BY y DESC, s.title LIMIT 8
""")

RETENTION = text(f"""
WITH activity AS ({ACTIVITY}),
cohort AS (
  SELECT id, created_at FROM users
  WHERE telegram_id > 0 AND created_at >= :start
)
SELECT d AS day,
  count(*) FILTER (WHERE c.created_at <= now() - make_interval(days => d)) AS base,
  count(*) FILTER (WHERE c.created_at <= now() - make_interval(days => d)
    AND EXISTS (SELECT 1 FROM activity x WHERE x.user_id = c.id
                AND x.at >= c.created_at + make_interval(days => d))) AS kept
FROM cohort c CROSS JOIN (VALUES (1), (7), (30)) AS t(d)
GROUP BY d ORDER BY d
""")


def window(period: Range, first: datetime | None) -> tuple[datetime, datetime, str]:
    """Начало периода, начало предыдущего и размер корзины графика."""
    now = datetime.now(UTC)
    if period == "today":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start - timedelta(days=1), "hour"
    if period == "all":
        start = min(first or now, now - timedelta(days=1))
        unit = "week" if now - start > timedelta(days=120) else "day"
        return start, start, unit
    start = now - timedelta(days=DAYS[period])
    return start, start - timedelta(days=DAYS[period]), "day"


@router.get("/control/dashboard")
async def dashboard(
    db: DB,
    response: Response,
    _: Annotated[object, allow("analytics.overview")],
    period: Annotated[Range, Query(alias="range")] = "7d",
) -> dict:
    """Метрики, сравнение с прошлым периодом и ряды для графиков."""
    first = await db.scalar(text("SELECT min(created_at) FROM users"))
    start, prev, unit = window(period, first)
    floor = min(prev, datetime.now(UTC) - timedelta(days=31))
    totals = (
        (await db.execute(TOTALS, {"start": start, "prev": prev, "floor": floor}))
        .mappings()
        .one()
    )
    if period == "all":
        totals = {k: v for k, v in totals.items() if not k.endswith("_prev")}
    step = {
        "hour": timedelta(hours=1),
        "day": timedelta(days=1),
        "week": timedelta(weeks=1),
    }[unit]
    series = (
        (
            await db.execute(
                SERIES,
                {
                    "start": start,
                    "unit": unit,
                    "step": step,
                    "floor": start,
                    "fmt": "HH24:00" if unit == "hour" else "DD.MM",
                },
            )
        )
        .mappings()
        .all()
    )
    subjects = (await db.execute(SUBJECTS, {"start": start})).mappings().all()
    retention = (
        (await db.execute(RETENTION, {"start": start, "floor": start})).mappings().all()
    )
    response.headers["Cache-Control"] = "no-store"
    return {
        "range": period,
        "start": start,
        "unit": unit,
        "environment": get_settings().env,
        "totals": dict(totals),
        "series": [dict(r) for r in series],
        "subjects": [dict(r) for r in subjects],
        "retention": [dict(r) for r in retention],
    }
