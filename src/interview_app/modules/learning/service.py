"""Чтение сводных показателей и атомарная запись позиции."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import and_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.modules.analytics.models import LessonCompletion
from interview_app.modules.catalog.models import Chapter, Lesson, TheoryConcept
from interview_app.modules.identity.models import User
from interview_app.modules.learning.models import LessonProgress
from interview_app.modules.learning.schemas import (
    LessonState,
    Metrics,
    ReadingUpdate,
    Scope,
)

# Сначала устраняем повторы исходных номеров, затем группируем каждую
# размерность независимо. JOIN с концептами не размножает уроки.
SUMMARY = text("""
WITH covered AS (
    SELECT DISTINCT cs.source_question_id
    FROM lesson_progress p
    JOIN lessons l ON l.id = p.lesson_id
    JOIN chapters ch ON ch.id = l.chapter_id AND ch.status = 'published'
    JOIN theory_concepts c ON c.lesson_id = l.id
    JOIN concept_source_questions cs ON cs.concept_id = c.id
    WHERE p.user_id = :uid AND p.completed_at IS NOT NULL AND c.is_listed
      AND l.id IN (SELECT id FROM published_lessons)
), bank AS (
    SELECT q.section_id, count(*) AS total, count(v.source_question_id) AS covered
    FROM source_questions q LEFT JOIN covered v ON v.source_question_id = q.id
    GROUP BY q.section_id
), reading AS (
    SELECT l.chapter_id, count(*) AS available, count(p.completed_at) AS completed
    FROM lessons l LEFT JOIN lesson_progress p
    ON p.lesson_id = l.id AND p.user_id = :uid
    WHERE l.is_listed GROUP BY l.chapter_id
)
SELECT s.id AS sid, s.title AS subject_title, c.id AS cid, c.title AS chapter_title,
    CASE WHEN c.status = 'published' THEN coalesce(r.available,0)
         ELSE 0 END AS available,
    CASE WHEN c.status = 'published' THEN coalesce(r.completed,0)
         ELSE 0 END AS completed,
    coalesce(b.total,0) AS total, coalesce(b.covered,0) AS covered
FROM subjects s LEFT JOIN chapters c ON c.subject_id = s.id AND c.is_listed
LEFT JOIN reading r ON r.chapter_id = c.id
LEFT JOIN bank b ON b.section_id = c.source_section_id
WHERE s.is_listed ORDER BY s.position, c.position
""")


async def summary(
    db: AsyncSession, uid: UUID
) -> tuple[Metrics, dict[str, Scope], dict[str, list[Scope]]]:
    """Получает все счётчики одним запросом независимо от числа предметов."""
    overall = Metrics()
    subjects: dict[str, Scope] = {}
    chapters: dict[str, list[Scope]] = {}
    for row in (await db.execute(SUMMARY, {"uid": uid})).mappings():
        subject = subjects.setdefault(
            row.sid, Scope(id=row.sid, title=row.subject_title)
        )
        children = chapters.setdefault(row.sid, [])
        if row.cid is None:
            continue
        chapter = Scope(
            id=row.cid,
            title=row.chapter_title,
            available_lessons=row.available,
            completed_lessons=row.completed,
            total_source_questions=row.total,
            covered_source_questions=row.covered,
        )
        children.append(chapter)
        for scope in (overall, subject):
            scope.available_lessons += chapter.available_lessons
            scope.completed_lessons += chapter.completed_lessons
            scope.total_source_questions += chapter.total_source_questions
            scope.covered_source_questions += chapter.covered_source_questions
    return overall, subjects, chapters


async def states(
    db: AsyncSession,
    uid: UUID,
    *,
    lesson: str | None = None,
    chapter: str | None = None,
    subject: str | None = None,
    latest: bool = False,
) -> list[LessonState]:
    """Возвращает опубликованные уроки вместе с персональными позициями."""
    p = LessonProgress
    query = (
        select(Lesson, Chapter.subject_id, p)
        .join(Chapter, Chapter.id == Lesson.chapter_id)
        .outerjoin(p, and_(p.lesson_id == Lesson.id, p.user_id == uid))
        .where(Lesson.id.in_(text("SELECT id FROM published_lessons")))
    )
    if lesson is not None:
        query = query.where(Lesson.id == lesson)
    if chapter is not None:
        query = query.where(Chapter.id == chapter)
    if subject is not None:
        query = query.where(Chapter.subject_id == subject)
    if latest:
        query = (
            query.where(p.user_id == uid)
            .order_by(p.last_opened_at.desc(), Lesson.id)
            .limit(1)
        )
    else:
        query = query.order_by(Chapter.position, Lesson.position)
    result = []
    for item, sid, progress in await db.execute(query):
        state = LessonState(
            lesson_id=item.id,
            chapter_id=item.chapter_id,
            subject_id=sid,
            title=item.title,
        )
        if progress:
            state.status = "completed" if progress.completed_at else "in_progress"
            for name in (
                "revision",
                "concept_id",
                "completed_at",
                "first_opened_at",
                "last_opened_at",
            ):
                setattr(state, name, getattr(progress, name))
        result.append(state)
    return result


class StaleRevision(Exception):
    """Другое устройство успело изменить урок."""


class UnknownConcept(Exception):
    """Концепт не принадлежит указанному уроку."""


async def save(
    db: AsyncSession, uid: UUID, lesson: str, change: ReadingUpdate
) -> LessonState:
    """Сериализует обновления аккаунта, включая первое открытие урока."""
    await db.execute(select(User.id).where(User.id == uid).with_for_update())
    items = await states(db, uid, lesson=lesson)
    if not items:
        raise LookupError(lesson)
    current = items[0]
    if current.revision != change.revision:
        raise StaleRevision
    if change.concept_id is not None and not await db.scalar(
        select(TheoryConcept.id).where(
            TheoryConcept.id == change.concept_id,
            TheoryConcept.lesson_id == lesson,
            TheoryConcept.is_listed,
        )
    ):
        raise UnknownConcept
    now = datetime.now(UTC)
    progress = await db.get(LessonProgress, (uid, lesson))
    if progress is None:
        progress = LessonProgress(
            user_id=uid, lesson_id=lesson, first_opened_at=now, revision=0
        )
        db.add(progress)
    progress.last_opened_at = now
    progress.revision += 1
    if change.completed is True and progress.completed_at is None:
        progress.completed_at = now
        db.add(
            LessonCompletion(
                user_id=uid,
                lesson_id=lesson,
                revision=progress.revision,
                completed_at=now,
            )
        )
    elif change.completed is False:
        progress.completed_at = None
    if change.concept_id is not None:
        progress.concept_id = change.concept_id
    await db.flush()
    state = (await states(db, uid, lesson=lesson))[0]
    await db.commit()
    return state
