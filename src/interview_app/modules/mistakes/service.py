"""Банк ошибок по подтверждённым ответам с опубликованной оценкой."""

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.modules.analytics.queries import FACTS, rows
from interview_app.modules.mistakes.schemas import ReviewFilter

# Фильтр видимости применяется до оконных функций, включая вычисление частоты.
LATEST = f"""
WITH facts AS ({FACTS} AND i.confirmed_at IS NOT NULL), graded AS (
    SELECT *, count(*) FILTER (WHERE grade) OVER per_question AS correct,
           count(*) FILTER (WHERE NOT grade) OVER per_question AS incorrect
    FROM facts WHERE grade IS NOT NULL
    WINDOW per_question AS (PARTITION BY question_id)
), latest AS (
    SELECT DISTINCT ON (question_id) * FROM graded WHERE incorrect > 0
    ORDER BY question_id, confirmed_at DESC, attempt_id DESC, position DESC
)
"""

MISTAKES = (
    LATEST
    + """, missed AS (
    SELECT DISTINCT ON (question_id) question_id, confirmed_at, attempt_id, position
    FROM graded WHERE NOT grade
    ORDER BY question_id, confirmed_at DESC, attempt_id DESC, position DESC
), resolutions AS (
    SELECT g.question_id, min(g.confirmed_at) AS resolved_at
    FROM graded g JOIN missed m USING (question_id)
    WHERE g.grade AND (g.confirmed_at,g.attempt_id,g.position)
                    > (m.confirmed_at,m.attempt_id,m.position)
    GROUP BY g.question_id
), mistakes AS (
    SELECT l.question_id, l.subject_id, l.chapter_id, l.lesson_id, l.concept_id,
        l.version AS last_version, l.attempt_id AS last_attempt_id,
        l.position AS last_position, l.confirmed_at AS last_graded_at,
        m.confirmed_at AS last_mistake_at, m.attempt_id AS last_incorrect_attempt_id,
        m.position AS last_incorrect_position, l.correct, l.incorrect, r.resolved_at,
        CASE WHEN l.grade THEN 'resolved' ELSE 'active' END AS status
    FROM latest l JOIN missed m USING (question_id)
    LEFT JOIN resolutions r USING (question_id)
)
"""
)

DETAILS = """
SELECT m.*, CAST(:bank AS text) AS bank, v.prompt,
       (q.is_available AND q.lesson_id IN (SELECT id FROM published_lessons)
        AND q.concept_id IN (SELECT id FROM theory_concepts WHERE is_listed)
        AND q.is_extra_practice=(:bank='extra')) AS available
FROM mistakes m JOIN test_question_versions v
  ON v.question_id=m.question_id AND v.version=m.last_version
JOIN test_questions q ON q.id=m.question_id
JOIN lessons lesson ON lesson.id=q.lesson_id JOIN chapters c ON c.id=lesson.chapter_id
"""

COUNTS = """
SELECT count(*) FILTER (WHERE status='active') AS active,
       count(*) FILTER (WHERE status='resolved') AS resolved,
       count(*) AS ever_incorrect,
       round(100.0*count(*) FILTER (WHERE status='resolved')/nullif(count(*),0),2)
           AS resolution_percent
"""


async def counts(db: AsyncSession, uid: UUID, bank: str) -> dict[str, Any]:
    """Возвращает только четыре показателя для dashboard."""
    sql = (
        LATEST
        + COUNTS
        + """ FROM (
        SELECT CASE WHEN grade THEN 'resolved' ELSE 'active' END AS status FROM latest
    ) states"""
    )
    return (await rows(db, sql, uid, bank))[0]


async def listing(
    db: AsyncSession,
    uid: UUID,
    bank: str,
    *,
    status: str | None = None,
    subject_id: str | None = None,
    chapter_id: str | None = None,
    question_id: str | None = None,
    frequent: bool = False,
    limit: int = 25,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Отбирает страницу с устойчивой сортировкой по времени или частоте."""
    params = {
        k: v
        for k, v in dict(
            status=status,
            subject_id=subject_id,
            chapter_id=chapter_id,
            question_id=question_id,
        ).items()
        if v is not None
    }
    conditions = [f"m.{k}=:{k}" for k in params]
    if frequent:
        conditions.append("m.incorrect>=2")
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    order = "m.incorrect DESC," if frequent else ""
    sql = (
        MISTAKES
        + DETAILS
        + where
        + f" ORDER BY {order}last_graded_at DESC,m.question_id"
    )
    return await rows(
        db,
        sql + " LIMIT :limit OFFSET :offset",
        uid,
        bank,
        limit=limit,
        offset=offset,
        **params,
    )


async def overview(db: AsyncSession, uid: UUID, bank: str) -> dict[str, Any]:
    """Собирает итог, группировку и две ограниченные подборки."""
    sql = (
        MISTAKES
        + ", totals AS ("
        + COUNTS
        + """
        ,subject_id FROM mistakes GROUP BY GROUPING SETS ((),(subject_id))
    ), details AS ("""
        + DETAILS
        + """)
    SELECT t.*,
        (SELECT coalesce(jsonb_agg(s ORDER BY subject_id),'[]')
         FROM totals s WHERE subject_id IS NOT NULL) AS subjects,
        (SELECT coalesce(jsonb_agg(f ORDER BY incorrect DESC,last_graded_at DESC,
            question_id),'[]') FROM (SELECT * FROM details WHERE incorrect>=2
            ORDER BY incorrect DESC,last_graded_at DESC,question_id LIMIT 5) f
        ) AS frequently_missed,
        (SELECT coalesce(jsonb_agg(r ORDER BY resolved_at DESC,question_id),'[]')
         FROM (SELECT * FROM details WHERE resolved_at IS NOT NULL
            ORDER BY resolved_at DESC,question_id LIMIT 5) r) AS recently_resolved
    FROM totals t WHERE t.subject_id IS NULL"""
    )
    return (await rows(db, sql, uid, bank))[0]


def selection(review: ReviewFilter, subject_id: str | None) -> str:
    """Возвращает подзапрос для атомарного выбора доступных текущих версий."""
    conditions = ["m.status='active'"]
    if review.from_attempt is not None:
        conditions = [
            """EXISTS (SELECT 1 FROM facts f WHERE f.attempt_id=:origin
            AND f.question_id=m.question_id AND f.status='completed' AND NOT f.grade)"""
        ]
    if subject_id is not None:
        conditions.append("m.subject_id=:review_subject")
    if review.frequent:
        conditions.append("m.incorrect>=2")
    if review.chapter_id is not None:
        conditions.append("m.chapter_id=:review_chapter")
    return (
        MISTAKES
        + " SELECT m.question_id FROM mistakes m WHERE "
        + " AND ".join(conditions)
    )
