"""Продуктовая аналитика по существующим данным; новых событий не собирается.

Процент без размера выборки не показывается: каждый показатель несёт n.
Вопросы с n < MIN_SAMPLE помечаются как недостаточные для выводов.
"""

import csv
import io
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response
from sqlalchemy import text

from interview_app.api.routes.control.dashboard import ACTIVITY, Range, window
from interview_app.api.routes.control.deps import DB, allow
from interview_app.modules.control.access import Principal
from interview_app.modules.control.audit import record

router = APIRouter()
MIN_SAMPLE = 20
Period = Annotated[Range, Query(alias="range")]


async def bounds(db: DB, period: Range) -> dict:
    """Начало периода для запросов."""
    first = await db.scalar(text("SELECT min(created_at) FROM users"))
    start, _, _ = window(period, first)
    return {"start": start, "floor": start}


LEARNING = text("""
WITH items AS (
  SELECT i.subject_id, a.user_id, i.correct, i.confirmed_at
  FROM quiz_items i JOIN quiz_attempts a ON a.id = i.attempt_id
  WHERE i.confirmed_at >= :start AND (a.mode = 'practice' OR a.status = 'completed')
)
SELECT s.id, s.title,
  count(DISTINCT it.user_id) AS learners,
  count(it.correct) AS answered,
  round(100.0 * count(*) FILTER (WHERE it.correct) / nullif(count(it.correct), 0), 1)
    AS accuracy,
  (SELECT count(*) FROM lesson_completions c JOIN lessons l ON l.id = c.lesson_id
     JOIN chapters ch ON ch.id = l.chapter_id
   WHERE ch.subject_id = s.id AND c.completed_at >= :start) AS lessons_completed
FROM subjects s LEFT JOIN items it ON it.subject_id = s.id
WHERE s.is_listed
GROUP BY s.id, s.title, s.position
ORDER BY learners DESC, answered DESC, s.position
""")
RATES = text("""
SELECT
  count(*) FILTER (WHERE mode = 'practice') AS practice_started,
  count(*) FILTER (WHERE mode = 'practice' AND status = 'completed')
    AS practice_completed,
  count(*) FILTER (WHERE mode = 'exam') AS exam_started,
  count(*) FILTER (WHERE mode = 'exam' AND status = 'completed') AS exam_completed,
  (SELECT count(*) FROM lesson_progress WHERE first_opened_at >= :start)
    AS lessons_opened,
  (SELECT count(*) FROM lesson_progress WHERE first_opened_at >= :start
     AND completed_at IS NOT NULL) AS lessons_finished
FROM quiz_attempts WHERE started_at >= :start
""")


@router.get("/control/analytics/learning")
async def learning(
    db: DB, _: Annotated[Principal, allow("analytics.learning")], period: Period = "30d"
) -> dict:
    """Предметы по популярности, точность и доли завершения."""
    params = await bounds(db, period)
    subjects = (await db.execute(LEARNING, params)).mappings().all()
    rates = (await db.execute(RATES, params)).mappings().one()
    return {"subjects": [dict(s) for s in subjects], "rates": dict(rates)}


QUESTIONS = """
WITH served AS (
  SELECT i.question_id, i.subject_id, i.selected, i.correct, i.confirmed_at,
    a.status, a.mode
  FROM quiz_items i JOIN quiz_attempts a ON a.id = i.attempt_id
  WHERE a.started_at >= :start
    AND (a.mode = 'practice' OR a.status IN ('completed', 'abandoned'))
), per AS (
  SELECT question_id, min(subject_id) AS subject_id,
    count(*) FILTER (WHERE confirmed_at IS NOT NULL) AS answered,
    count(*) FILTER (WHERE correct) AS correct,
    count(*) FILTER (WHERE status IN ('completed', 'abandoned')) AS finished,
    count(*) FILTER (WHERE confirmed_at IS NULL
      AND status IN ('completed', 'abandoned')) AS skipped
  FROM served GROUP BY question_id
), wrong AS (
  SELECT question_id, selected, count(*) AS n,
    row_number() OVER (PARTITION BY question_id ORDER BY count(*) DESC) AS r
  FROM served WHERE correct = false GROUP BY question_id, selected
)
SELECT p.*, v.prompt,
  round(100.0 * p.correct / nullif(p.answered, 0), 1) AS accuracy,
  round(100.0 * p.skipped / nullif(p.finished, 0), 1) AS skip_rate,
  w.selected AS top_wrong, coalesce(w.n, 0) AS top_wrong_n,
  (SELECT count(*) FROM control_feedback f WHERE f.question_id = p.question_id
     AND f.status IN ('new', 'in_progress')) AS open_reports
FROM per p
LEFT JOIN wrong w ON w.question_id = p.question_id AND w.r = 1
LEFT JOIN test_questions q ON q.id = p.question_id
LEFT JOIN test_question_versions v ON v.question_id = q.id
  AND v.version = q.current_version
WHERE (:subject = '' OR p.subject_id = :subject) AND p.answered >= :min
"""
ORDER = {
    "lowest": "accuracy ASC NULLS LAST, answered DESC",
    "answered": "answered DESC",
    "skipped": "skip_rate DESC NULLS LAST, finished DESC",
}


def signal(row: dict) -> str:
    """Подсказка для разбора: сложность или возможная неточность формулировки."""
    if row["answered"] < MIN_SAMPLE:
        return "small_sample"
    accuracy = row["accuracy"] or 0
    wrong = row["answered"] - row["correct"]
    if accuracy < 50 and wrong and row["top_wrong_n"] / wrong >= 0.6:
        # Большинство ошибок — один и тот же вариант: проверить ключ и текст.
        return "check_wording"
    if accuracy < 50:
        return "difficult"
    return "ok"


async def question_rows(
    db: DB, period: Range, sort: str, subject: str, minimum: int, limit: int
) -> list[dict]:
    """Строки аналитики вопросов."""
    params = {**await bounds(db, period), "subject": subject, "min": minimum}
    sql = QUESTIONS + f" ORDER BY {ORDER[sort]}, p.question_id LIMIT {int(limit)}"
    rows = (await db.execute(text(sql), params)).mappings().all()
    return [{**dict(r), "signal": signal(dict(r))} for r in rows]


@router.get("/control/analytics/questions")
async def questions(
    db: DB,
    _: Annotated[Principal, allow("analytics.questions")],
    period: Period = "30d",
    sort: Literal["lowest", "answered", "skipped"] = "lowest",
    subject: Annotated[str, Query(max_length=96)] = "",
    min_answers: Annotated[int, Query(alias="min", ge=1, le=10000)] = 1,
) -> dict:
    """Самые трудные, частые и пропускаемые задания с размером выборки."""
    return {
        "min_sample": MIN_SAMPLE,
        "items": await question_rows(db, period, sort, subject, min_answers, 50),
    }


RETENTION = text(f"""
WITH activity AS ({ACTIVITY}),
cohort AS (SELECT id, created_at FROM users
           WHERE telegram_id > 0 AND created_at >= :start)
SELECT
  (SELECT count(*) FROM cohort) AS registered,
  (SELECT count(*) FROM cohort c WHERE EXISTS (
     SELECT 1 FROM lesson_progress p WHERE p.user_id = c.id)) AS first_lesson,
  (SELECT count(*) FROM cohort c WHERE EXISTS (
     SELECT 1 FROM quiz_attempts a WHERE a.user_id = c.id)) AS first_test,
  (SELECT count(*) FROM (
     SELECT user_id FROM activity WHERE at >= :start
     GROUP BY user_id HAVING count(DISTINCT date_trunc('day', at)) >= 2) r)
     AS returning,
  (SELECT count(DISTINCT user_id) FROM activity WHERE at >= :start) AS active
""")
COHORTS = text(f"""
WITH activity AS ({ACTIVITY}),
weeks AS (
  SELECT generate_series(date_trunc('week', now()) - interval '7 weeks',
                         date_trunc('week', now()), interval '1 week') AS w
)
SELECT to_char(w, 'DD.MM') AS week,
  (SELECT count(*) FROM users u WHERE u.telegram_id > 0
     AND date_trunc('week', u.created_at) = w) AS registered,
  (SELECT count(*) FROM users u WHERE u.telegram_id > 0
     AND date_trunc('week', u.created_at) = w
     AND EXISTS (SELECT 1 FROM activity x WHERE x.user_id = u.id
       AND x.at >= w + interval '1 week' AND x.at < w + interval '2 weeks'))
     AS next_week
FROM weeks ORDER BY w
""")


@router.get("/control/analytics/retention")
async def retention(
    db: DB,
    _: Annotated[Principal, allow("analytics.retention")],
    period: Period = "30d",
) -> dict:
    """Конверсии регистрации и возвраты."""
    params = await bounds(db, period)
    return dict((await db.execute(RETENTION, params)).mappings().one())


@router.get("/control/analytics/users")
async def cohorts(
    db: DB, _: Annotated[Principal, allow("analytics.users")]
) -> list[dict]:
    """Недельные когорты: регистрации и активность на следующей неделе."""
    floor = datetime.now(UTC) - timedelta(weeks=9)
    return [dict(r) for r in (await db.execute(COHORTS, {"floor": floor})).mappings()]


@router.get("/control/analytics/export")
async def export(
    db: DB,
    principal: Annotated[Principal, allow("analytics.export", "analytics.questions")],
    period: Period = "30d",
) -> Response:
    """CSV агрегатов по заданиям; персональных данных нет."""
    rows = await question_rows(db, period, "answered", "", 1, 5000)
    out = io.StringIO()
    fields = [
        "question_id",
        "subject_id",
        "answered",
        "correct",
        "accuracy",
        "skipped",
        "skip_rate",
        "open_reports",
        "signal",
    ]
    writer = csv.DictWriter(out, fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    record(
        db,
        principal.telegram_id,
        principal.role,
        "analytics.export",
        f"analytics/questions/{period}",
        after={"rows": len(rows)},
    )
    await db.commit()
    return Response(
        out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="interviewed-questions.csv"',
            "Cache-Control": "no-store",
        },
    )
