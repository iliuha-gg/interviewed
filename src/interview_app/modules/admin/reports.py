"""Агрегированные отчёты панели и постраничное чтение каталога."""

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.modules.admin.content import LIVE
from interview_app.modules.admin.models import Audit


async def dashboard(db: AsyncSession) -> dict:
    """Считает активных учащихся по открытиям, завершениям и ответам в UTC."""
    counts = (
        (
            await db.execute(
                text("""
        WITH activity AS (
          SELECT user_id,confirmed_at AS at FROM quiz_items i
            JOIN quiz_attempts a ON a.id=i.attempt_id
          WHERE confirmed_at>=now()-interval '30 days'
          UNION ALL SELECT user_id,last_opened_at FROM lesson_progress
          WHERE last_opened_at>=now()-interval '30 days'
          UNION ALL SELECT user_id,completed_at FROM lesson_completions
          WHERE completed_at>=now()-interval '30 days'
          UNION ALL SELECT user_id,started_at FROM quiz_attempts
            WHERE started_at>=now()-interval '30 days'
        ), grades AS (
          SELECT count(*) AS answered,count(*) FILTER (WHERE i.correct) AS correct
          FROM quiz_items i JOIN quiz_attempts a ON a.id=i.attempt_id
          WHERE i.confirmed_at IS NOT NULL
            AND (a.mode='practice' OR a.status='completed')
        )
        SELECT (SELECT count(*) FROM users) AS users,
          count(DISTINCT user_id) FILTER(WHERE at>=now()-interval '1 day') AS daily,
          count(DISTINCT user_id) FILTER(WHERE at>=now()-interval '7 days') AS weekly,
          count(DISTINCT user_id) AS monthly,
          (SELECT count(*) FROM quiz_attempts WHERE status='completed') AS completed,
          (SELECT round(100.0*correct/nullif(answered,0),1) FROM grades) AS accuracy,
          (SELECT count(*) FROM published_lessons) AS lessons,
          (SELECT count(*) FROM lessons
            WHERE id NOT IN (SELECT id FROM published_lessons))
            +(SELECT count(*) FROM admin_edits e WHERE kind='lesson'
              AND NOT EXISTS (SELECT 1 FROM lessons l WHERE l.id=e.key)) AS unpublished,
          (SELECT count(*) FROM source_questions) AS bank,
          (SELECT count(DISTINCT m.source_question_id) FROM concept_source_questions m
           JOIN theory_concepts t ON t.id=m.concept_id
             JOIN published_lessons l ON l.id=t.lesson_id
           WHERE t.is_listed) AS theory,
          (SELECT count(DISTINCT q.source_question_id) FROM test_questions q
            JOIN published_lessons l
           ON l.id=q.lesson_id JOIN theory_concepts t ON t.id=q.concept_id
           WHERE t.is_listed AND q.is_available AND NOT q.is_extra_practice) AS quiz
        FROM activity
    """)
            )
        )
        .mappings()
        .one()
    )
    popular = (
        (
            await db.execute(
                text("""
        SELECT s.title,count(DISTINCT a.user_id) AS n FROM subjects s
        JOIN quiz_items i ON i.subject_id=s.id JOIN quiz_attempts a ON a.id=i.attempt_id
        WHERE i.confirmed_at IS NOT NULL AND (a.mode='practice' OR a.status='completed')
        GROUP BY s.id ORDER BY n DESC,s.id LIMIT 5
    """)
            )
        )
        .mappings()
        .all()
    )
    missed = (
        (
            await db.execute(
                text("""
        SELECT i.question_id AS id,count(*) AS n FROM quiz_items i
        JOIN quiz_attempts a ON a.id=i.attempt_id WHERE i.correct=false
        AND (a.mode='practice' OR a.status='completed')
        GROUP BY i.question_id ORDER BY n DESC,id LIMIT 5
    """)
            )
        )
        .mappings()
        .all()
    )
    return dict(metrics=counts, popular=popular, missed=missed)


async def catalog(
    db: AsyncSession, kind: str, query: str, status: str, page: int
) -> list:
    """Возвращает опубликованные карточки и новые черновики за один запрос."""
    availability = {
        "subject": "SELECT id FROM subjects WHERE is_listed",
        "chapter": """SELECT c.id FROM chapters c JOIN subjects s ON s.id=c.subject_id
                     WHERE c.is_listed AND s.is_listed AND c.status='published'""",
        "lesson": "SELECT id FROM published_lessons",
        "quiz": """SELECT q.id FROM test_questions q JOIN published_lessons l
                   ON l.id=q.lesson_id JOIN theory_concepts c ON c.id=q.concept_id
                   WHERE q.is_available AND c.is_listed""",
    }
    sql = f"""
      SELECT * FROM (
        SELECT coalesce(d.id,e.key) AS id,coalesce(e.label,d.title) AS title,
          d.subject_id,d.position,a.id IS NOT NULL AS accessible,
          e.draft IS NOT NULL AS has_draft, CASE WHEN e.state='archived' THEN 'archived'
          WHEN e.draft IS NOT NULL OR NOT d.visible THEN 'draft'
          WHEN a.id IS NOT NULL THEN 'published' ELSE 'unpublished' END AS state
        FROM ({LIVE[kind]}) d FULL JOIN (SELECT * FROM admin_edits WHERE kind=:kind) e
        ON e.key=d.id LEFT JOIN ({availability[kind]}) a ON a.id=d.id
      ) docs WHERE (title ILIKE :q OR id ILIKE :q) AND (:state='' OR state=:state)
      ORDER BY position NULLS LAST,id LIMIT 26 OFFSET :off"""
    return (
        (
            await db.execute(
                text(sql),
                dict(kind=kind, q=f"%{query}%", state=status, off=(page - 1) * 25),
            )
        )
        .mappings()
        .all()
    )


async def users(db: AsyncSession, q: str, status: str, page: int) -> list:
    """Ограничивает выборку пользователей до чтения персональных агрегатов."""
    return (
        (
            await db.execute(
                text("""
        WITH page AS (SELECT id,telegram_id,username,first_name,last_name,is_active,
            created_at,last_login_at,language_code FROM users WHERE
            (concat_ws(' ',telegram_id,username,first_name,last_name) ILIKE :q)
            AND (:s='' OR is_active=(:s='active'))
            ORDER BY created_at DESC,id LIMIT 26 OFFSET :off),
        lessons AS (SELECT p.user_id,count(*) AS n FROM lesson_progress p
            JOIN published_lessons l ON p.lesson_id=l.id WHERE completed_at IS NOT NULL
            AND user_id IN (SELECT id FROM page) GROUP BY p.user_id),
        tests AS (SELECT user_id,count(*) FILTER (WHERE status='completed') AS n
            FROM quiz_attempts WHERE user_id IN (SELECT id FROM page) GROUP BY user_id),
        grades AS (SELECT a.user_id,round(100.0*count(*) FILTER (WHERE correct)/
            nullif(count(correct),0),1) AS accuracy FROM quiz_items i
              JOIN quiz_attempts a
            ON a.id=i.attempt_id WHERE a.user_id IN (SELECT id FROM page)
            AND (a.mode='practice' OR a.status='completed') GROUP BY a.user_id)
        SELECT page.*,coalesce(lessons.n,0) AS lessons,coalesce(tests.n,0) AS tests,
          grades.accuracy FROM page LEFT JOIN lessons ON lessons.user_id=page.id
          LEFT JOIN tests ON tests.user_id=page.id
            LEFT JOIN grades ON grades.user_id=page.id
        ORDER BY created_at DESC,id
    """),
                dict(q="%" + q + "%", s=status, off=(page - 1) * 25),
            )
        )
        .mappings()
        .all()
    )


async def events(db: AsyncSession, page: int, limit: int = 25) -> list[Audit]:
    """Читает страницу журнала в обратном порядке."""
    return list(
        await db.scalars(
            select(Audit)
            .order_by(Audit.at.desc(), Audit.id.desc())
            .offset((page - 1) * limit)
            .limit(limit + 1)
        )
    )


async def source_bank(db: AsyncSession, query: str, page: int) -> list:
    """Ищет в исходном банке и показывает привязки только для текущей страницы."""
    result = await db.execute(
        text("""
        WITH page AS (
          SELECT q.id,q.question,s.subject_id,s.title
          FROM source_questions q JOIN source_sections s ON s.id=q.section_id
          WHERE q.question ILIKE :q OR q.id::text=:exact OR s.subject_id=:exact
          ORDER BY q.id LIMIT 26 OFFSET :offset
        )
        SELECT p.*,q.id AS quiz_id,
          ARRAY(SELECT t.lesson_id||'/'||t.id FROM concept_source_questions m
            JOIN theory_concepts t ON t.id=m.concept_id WHERE m.source_question_id=p.id
            ORDER BY t.lesson_id,t.position) AS concepts
        FROM page p LEFT JOIN test_questions q ON q.source_question_id=p.id
          AND NOT q.is_extra_practice ORDER BY p.id
    """),
        {"q": "%" + query + "%", "exact": query, "offset": (page - 1) * 25},
    )
    return list(result.mappings())
