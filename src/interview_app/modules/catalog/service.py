"""Запросы чтения каталога и опубликованной теории."""

from sqlalchemy import and_, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from interview_app.modules.catalog.models import (
    Chapter,
    ConceptSourceQuestion,
    Lesson,
    SourceQuestion,
    SourceSection,
    Subject,
    TheoryConcept,
)
from interview_app.modules.catalog.schemas import (
    ChapterSummary,
    ChapterTheoryResponse,
    LessonResponse,
    LessonSummary,
    SubjectSummary,
    SubjectTheoryResponse,
    TheoryConceptResponse,
)


async def list_catalog(session: AsyncSession) -> list[SubjectSummary]:
    """Возвращает предметы с честным доступным покрытием."""
    source = (
        select(
            SourceSection.subject_id,
            func.count(SourceQuestion.id).label("n"),
        )
        .outerjoin(SourceQuestion, SourceQuestion.section_id == SourceSection.id)
        .group_by(SourceSection.subject_id)
        .subquery()
    )
    coverage = (
        select(
            Chapter.subject_id,
            func.count(func.distinct(ConceptSourceQuestion.source_question_id)).label(
                "n"
            ),
        )
        .join(Lesson, Lesson.chapter_id == Chapter.id)
        .join(TheoryConcept, TheoryConcept.lesson_id == Lesson.id)
        .join(
            ConceptSourceQuestion, ConceptSourceQuestion.concept_id == TheoryConcept.id
        )
        .where(
            Lesson.id.in_(text("SELECT id FROM published_lessons")),
            TheoryConcept.is_listed,
        )
        .group_by(Chapter.subject_id)
        .subquery()
    )
    sizes = (
        select(Lesson.chapter_id, func.count().label("n"))
        .where(Lesson.is_listed)
        .group_by(Lesson.chapter_id)
        .subquery()
    )
    query = (
        select(Subject, Chapter, source.c.n, coverage.c.n, sizes.c.n)
        .outerjoin(Chapter, and_(Chapter.subject_id == Subject.id, Chapter.is_listed))
        .where(Subject.is_listed)
        .outerjoin(coverage, coverage.c.subject_id == Subject.id)
        .outerjoin(source, source.c.subject_id == Subject.id)
        .outerjoin(sizes, sizes.c.chapter_id == Chapter.id)
        .order_by(Subject.position, Chapter.position)
    )
    result: dict[str, SubjectSummary] = {}
    for subject, chapter, questions, published, lessons in await session.execute(query):
        if subject.id not in result:
            result[subject.id] = SubjectSummary(
                id=subject.id,
                title=subject.title,
                position=subject.position,
                source_question_count=questions or 0,
                published_question_count=published or 0,
                chapters=[],
            )
        row = result[subject.id]
        if chapter:
            row.chapters.append(
                ChapterSummary(
                    id=chapter.id,
                    title=chapter.title,
                    status=chapter.status,
                    position=chapter.position,
                    lesson_count=lessons or 0,
                )
            )
    return list(result.values())


async def get_subject_theory(
    session: AsyncSession, subject_id: str
) -> SubjectTheoryResponse | None:
    """Возвращает только опубликованные главы и уроки предмета."""
    subject = await session.scalar(
        select(Subject)
        .where(Subject.id == subject_id, Subject.is_listed)
        .options(
            selectinload(
                Subject.chapters.and_(Chapter.status == "published", Chapter.is_listed)
            )
            .selectinload(Chapter.lessons.and_(Lesson.is_listed))
            .selectinload(Lesson.concepts.and_(TheoryConcept.is_listed))
            .selectinload(TheoryConcept.source_links)
        )
    )
    if subject is None:
        return None
    chapters = []
    for chapter in sorted(subject.chapters, key=lambda item: item.position):
        if chapter.status != "published":
            continue
        lessons = []
        for lesson in sorted(chapter.lessons, key=lambda item: item.position):
            lessons.append(lesson_response(lesson))
        chapters.append(
            ChapterTheoryResponse(
                id=chapter.id,
                title=chapter.title,
                position=chapter.position,
                lessons=lessons,
            )
        )
    return SubjectTheoryResponse(
        id=subject.id,
        title=subject.title,
        chapters=chapters,
    )


def lesson_response(lesson: Lesson) -> LessonResponse:
    """Готовит публичную теорию из предварительно загруженных концептов."""
    concepts = [
        TheoryConceptResponse(
            id=concept.id,
            title=concept.title,
            explanation=concept.explanation,
            details=concept.details,
            common_mistake=concept.common_mistake,
            example=concept.example,
            table=concept.comparison_table,
            interview=concept.interview,
            references=concept.references,
            source_question_ids=sorted(
                link.source_question_id for link in concept.source_links
            ),
        )
        for concept in sorted(lesson.concepts, key=lambda item: item.position)
    ]
    return LessonResponse(
        id=lesson.id,
        version=lesson.version,
        title=lesson.title,
        overview=lesson.overview,
        practice=lesson.practice,
        position=lesson.position,
        concepts=concepts,
    )


async def get_lesson(session: AsyncSession, lesson_id: str) -> LessonResponse | None:
    """Загружает содержимое одного опубликованного урока."""
    lesson = await session.scalar(
        select(Lesson)
        .join(Chapter)
        .where(
            Lesson.id == lesson_id,
            Lesson.id.in_(text("SELECT id FROM published_lessons")),
        )
        .options(
            selectinload(Lesson.concepts.and_(TheoryConcept.is_listed)).selectinload(
                TheoryConcept.source_links
            )
        )
    )
    return lesson_response(lesson) if lesson else None


async def chapter_lessons(
    session: AsyncSession, chapter_id: str
) -> list[LessonSummary] | None:
    """Отбирает оглавление опубликованной главы без текста уроков."""
    query = (
        select(Chapter.id, Lesson.id, Lesson.title, Lesson.version, Lesson.position)
        .join(Subject, Subject.id == Chapter.subject_id)
        .outerjoin(Lesson, and_(Lesson.chapter_id == Chapter.id, Lesson.is_listed))
        .where(
            Chapter.id == chapter_id,
            Chapter.status == "published",
            Chapter.is_listed,
            Subject.is_listed,
        )
        .order_by(Lesson.position)
    )
    rows = (await session.execute(query)).all()
    if not rows:
        return None
    return [
        LessonSummary(id=lesson_id, title=title, version=version, position=position)
        for _, lesson_id, title, version, position in rows
        if lesson_id is not None
    ]
