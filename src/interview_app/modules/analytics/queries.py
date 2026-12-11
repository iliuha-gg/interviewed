"""Общие выражения PostgreSQL с проверкой владельца и видимости результата."""

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# grade — единственная доступная внешним агрегатам колонка результата.
FACTS = """
SELECT i.attempt_id, i.position, i.subject_id, i.chapter_id, i.lesson_id, i.concept_id,
       i.source_question_id, i.question_id, i.version, i.confirmed_at,
       CASE WHEN a.mode='practice' OR a.status='completed' THEN i.correct END AS grade,
       a.status, a.started_at, a.finished_at, a.mode, a.subject_id AS
    configured_subject,
       a.total, a.requested_count, a.included_subjects,
       a.review_config IS NOT NULL AS is_review
FROM quiz_attempts a JOIN quiz_items i ON i.attempt_id=a.id
WHERE a.user_id=:uid AND (CAST(:bank AS text) IS NULL OR a.bank=:bank)
"""

SCOPED = """
SELECT f.*, k.scope FROM facts f CROSS JOIN LATERAL
(VALUES ('overall'),('subject:'||subject_id),('chapter:'||chapter_id)) k(scope)
"""

# Сравниваем только с последней завершённой сопоставимой конфигурацией.
SCORES = f"""
WITH facts AS ({FACTS}), scoped AS ({SCOPED}), scored AS (
 SELECT scope,attempt_id,finished_at,mode,configured_subject,included_subjects,
    total,requested_count,
        count(*) AS positions, 100.0*count(*) FILTER(WHERE grade)/count(*) AS score
 FROM scoped WHERE status='completed' AND NOT is_review
 GROUP BY scope,attempt_id,finished_at,mode,configured_subject,
    included_subjects,total,requested_count
), ranked AS (
 SELECT *,row_number() OVER(PARTITION BY scope ORDER BY finished_at DESC,
    attempt_id) AS rn,
        avg(score) OVER w AS average, max(score) OVER w AS best, count(*) OVER
    w AS samples
 FROM scored WINDOW w AS (PARTITION BY scope,mode,configured_subject,
    included_subjects,total,requested_count,positions)
)
SELECT scope, mode,configured_subject,included_subjects,total,requested_count,
    positions,samples,
       round(score,2) AS latest,round(average,2) AS average,round(best,2) AS best
FROM ranked WHERE rn=1
"""

METRICS = f"""
WITH facts AS ({FACTS}), scoped AS ({SCOPED})
SELECT scope,count(confirmed_at) AS submitted_answers,count(grade) AS graded_answers,
 count(*) FILTER(WHERE grade) AS correct,count(*) FILTER(WHERE NOT grade) AS incorrect,
 count(DISTINCT source_question_id) FILTER(WHERE confirmed_at IS NOT NULL) AS
    unique_attempted,
 count(DISTINCT source_question_id) FILTER(WHERE grade) AS unique_correct,
 count(DISTINCT source_question_id) FILTER(WHERE grade IS NOT NULL) AS unique_graded,
 count(DISTINCT attempt_id) FILTER(WHERE status='completed') AS completed_tests,
 count(*) FILTER(WHERE confirmed_at IS NULL AND status='completed') AS
    unanswered_completed,
 count(grade) FILTER(WHERE confirmed_at>=now()-interval '30 days') AS recent_graded,
 count(*) FILTER(WHERE grade AND confirmed_at>=now()-interval '30 days') AS
    recent_correct,
 greatest(max(confirmed_at),max(started_at),max(finished_at)) AS last_activity_at
FROM scoped GROUP BY scope
"""

AVAILABLE = """
SELECT s.scope,count(*) AS n FROM test_questions q JOIN lessons l ON l.id=q.lesson_id
JOIN chapters c ON c.id=l.chapter_id CROSS JOIN LATERAL
(VALUES ('overall'),('subject:'||q.subject_id),('chapter:'||c.id)) s(scope)
WHERE q.lesson_id IN (SELECT id FROM published_lessons) AND q.is_available
  AND q.concept_id IN (SELECT id FROM theory_concepts
    WHERE is_listed) AND q.is_extra_practice=(:bank='extra')
GROUP BY s.scope
"""

READING = """
SELECT s.scope,max(p.last_opened_at) AS opened FROM lesson_progress p
JOIN lessons l ON l.id=p.lesson_id JOIN chapters c ON c.id=l.chapter_id
CROSS JOIN LATERAL (VALUES ('overall'),('subject:'||c.subject_id),
    ('chapter:'||c.id)) s(scope)
WHERE p.user_id=:uid GROUP BY s.scope
"""

TOTALS = """
SELECT count(*) FILTER (WHERE bank=:bank) AS total_attempts,
       count(*) FILTER (WHERE bank=:bank AND status='active') AS active_attempts,
       count(*) FILTER (WHERE bank=:bank AND status='abandoned') AS abandoned_attempts,
       coalesce(sum(extract(epoch FROM coalesce(finished_at,now())-started_at))
           FILTER (WHERE bank=:bank), 0) AS elapsed_seconds,
       avg(extract(epoch FROM finished_at-started_at))
           FILTER (WHERE bank=:bank AND status='completed') AS avg_completed_seconds,
       jsonb_build_object(
           'total_attempts', count(*),
           'completed_tests', count(*) FILTER (WHERE status='completed'),
           'active_attempts', count(*) FILTER (WHERE status='active'),
           'abandoned_attempts', count(*) FILTER (WHERE status='abandoned')
       ) AS all_banks
FROM quiz_attempts WHERE user_id=:uid
"""

ATTEMPTS = f"""
WITH facts AS ({FACTS}), totals AS (
 SELECT attempt_id,count(*) FILTER(WHERE grade) AS correct FROM facts GROUP BY
    attempt_id
), history AS (
 SELECT a.id,a.subject_id,a.included_subjects,a.mode,a.bank,a.total,a.answered,a.status,
 coalesce(subject.title,'Смешанный тест') AS subject_label,
 a.total-a.answered AS unanswered,round(100.0*a.answered/a.total,2) AS
    completion_percent,
 CASE WHEN a.status='completed' OR a.mode='practice' THEN t.correct END AS correct,
 CASE WHEN a.status='completed' OR a.mode='practice' THEN a.answered-t.correct
    END AS incorrect,
 CASE WHEN a.status='completed' OR a.mode='practice' THEN
 round(100.0*t.correct/nullif(a.answered,0),2) END AS accuracy_percent,
 CASE WHEN a.status='completed' THEN round(100.0*t.correct/a.total,2) END AS
    final_score,
 extract(epoch FROM coalesce(a.finished_at,now())-a.started_at)::double
    precision AS duration_seconds,
 a.started_at,a.finished_at,
 CASE WHEN a.review_config IS NOT NULL THEN 'mistake_review'
 WHEN a.bank='extra' THEN 'extra' WHEN a.subject_id IS NULL THEN
 CASE WHEN a.requested_count IS NULL THEN 'full_course' ELSE 'custom_mixed' END
 ELSE CASE WHEN a.requested_count IS NULL THEN 'full_subject' ELSE
    'custom_subject' END END AS attempt_type
 FROM quiz_attempts a JOIN totals t ON t.attempt_id=a.id
 LEFT JOIN subjects subject ON subject.id=a.subject_id
)
"""

QUESTIONS = f"""
WITH facts AS ({FACTS}), answers AS (
 SELECT *,count(*) FILTER (WHERE grade=false) OVER (PARTITION BY source_question_id
 ORDER BY confirmed_at,attempt_id,position) AS misses
 FROM facts WHERE confirmed_at IS NOT NULL
), ranked AS (
 SELECT *,max(misses) OVER (PARTITION BY source_question_id) AS last_miss,
 row_number() OVER (PARTITION BY source_question_id ORDER BY confirmed_at DESC,
 attempt_id DESC,position DESC) AS rn FROM answers
), stats AS (
 SELECT source_question_id,count(*) AS attempted,count(*) FILTER(WHERE grade)
    AS correct,
 count(*) FILTER(WHERE NOT grade) AS incorrect,count(grade) AS graded,
 count(*) FILTER(WHERE grade AND misses=last_miss) AS consecutive_correct
 FROM ranked GROUP BY source_question_id
)
SELECT q.id AS source_question_id,q.question,coalesce(r.subject_id,
    s.subject_id) AS subject_id,
 coalesce(r.chapter_id,c.id) AS chapter_id,
 coalesce(r.concept_id,link.concept_id) AS concept_id,
 r.question_id AS last_question_id,r.version AS last_version,r.confirmed_at AS
    last_attempted_at,
 r.grade AS latest_result,coalesce(x.attempted,0) AS times_attempted,
 coalesce(x.correct,0) AS correct,coalesce(x.incorrect,0) AS incorrect,
 round(100.0*x.correct/nullif(x.graded,0),2) AS accuracy_percent,
 coalesce(x.consecutive_correct,0) AS consecutive_correct
FROM source_questions q JOIN source_sections s ON s.id=q.section_id
LEFT JOIN chapters c ON c.source_section_id=s.id
LEFT JOIN ranked r ON r.source_question_id=q.id AND r.rn=1
LEFT JOIN stats x ON x.source_question_id=q.id
LEFT JOIN (SELECT source_question_id,min(concept_id) AS concept_id
 FROM concept_source_questions GROUP BY source_question_id) link ON
    link.source_question_id=q.id
"""


async def rows(
    db: AsyncSession, sql: str, uid: UUID, bank: str | None, **params: object
) -> list[dict[str, Any]]:
    """Выполняет параметризованный запрос и материализует только его результат."""
    result = await db.execute(text(sql), dict(uid=uid, bank=bank, **params))
    return [dict(row) for row in result.mappings()]
