"""Авторизованные маршруты чтения и главного экрана."""

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from interview_app.api.routes.analytics import Zone
from interview_app.api.routes.identity import DB, Identity, Profile
from interview_app.modules.analytics import activity, queries
from interview_app.modules.analytics import service as analytics
from interview_app.modules.analytics.schemas import HistoryItem, Topic
from interview_app.modules.learning.schemas import (
    ChapterDetail,
    LessonState,
    Metrics,
    ReadingUpdate,
    Scope,
    SubjectDetail,
)
from interview_app.modules.learning.service import (
    StaleRevision,
    UnknownConcept,
    save,
    states,
    summary,
)
from interview_app.modules.mistakes.schemas import Counts
from interview_app.modules.mistakes.service import counts as mistake_counts
from interview_app.modules.quiz.schemas import State
from interview_app.modules.quiz.service import listing

router = APIRouter(tags=["Обучение"])


class Dashboard(BaseModel):
    """Данные главного экрана для текущего пользователя."""

    profile: Profile
    progress: Metrics
    subjects: list[Scope]
    continue_at: LessonState | None
    resumable_quiz: State | None
    quiz_coverage_percent: float | None
    accuracy_percent: float | None
    current_streak: int
    completed_test_count: int
    recent_activity: list[dict[str, Any]]
    recent_results: list[HistoryItem]
    weak_subjects: list[Topic]
    mistakes: Counts


@router.get("/progress")
async def progress(db: DB, identity: Identity) -> Metrics:
    """Сводка чтения по курсу."""
    return (await summary(db, identity[0].id))[0]


@router.get("/progress/subjects")
async def subjects(db: DB, identity: Identity) -> list[Scope]:
    """Все предметы и персональные показатели."""
    return list((await summary(db, identity[0].id))[1].values())


@router.get("/progress/subjects/{subject_id}")
async def subject(subject_id: str, db: DB, identity: Identity) -> SubjectDetail:
    """Показывает прогресс предмета и его глав."""
    _, catalog, chapters = await summary(db, identity[0].id)
    if subject_id not in catalog:
        raise HTTPException(404, "Предмет не найден")
    return SubjectDetail(
        **catalog[subject_id].model_dump(), chapters=chapters[subject_id]
    )


@router.get("/progress/chapters/{chapter_id}")
async def chapter(chapter_id: str, db: DB, identity: Identity) -> ChapterDetail:
    """Показывает отметки уроков главы."""
    uid = identity[0].id
    _, _, groups = await summary(db, uid)
    for group in groups.values():
        for item in group:
            if item.id == chapter_id:
                return ChapterDetail(
                    **item.model_dump(),
                    lessons=await states(db, uid, chapter=chapter_id),
                )
    raise HTTPException(404, "Глава не найдена")


@router.get("/progress/lessons/{lesson_id}")
async def lesson(lesson_id: str, db: DB, identity: Identity) -> LessonState:
    """Читает позицию и ревизию урока."""
    items = await states(db, identity[0].id, lesson=lesson_id)
    if not items:
        raise HTTPException(404, "Урок недоступен")
    return items[0]


@router.put("/progress/lessons/{lesson_id}")
async def update_lesson(
    lesson_id: str, change: ReadingUpdate, db: DB, identity: Identity
) -> LessonState:
    """Сохраняет открытие, позицию или явную отметку завершения."""
    try:
        return await save(db, identity[0].id, lesson_id, change)
    except LookupError as exc:
        raise HTTPException(404, "Урок недоступен") from exc
    except StaleRevision as exc:
        raise HTTPException(409, "Обновите состояние урока") from exc
    except UnknownConcept as exc:
        raise HTTPException(422, "Концепт не принадлежит уроку") from exc


@router.get("/progress/continue")
async def resume(
    db: DB, identity: Identity, subject_id: str | None = None
) -> LessonState | None:
    """Возвращает последнее место в курсе или выбранном предмете."""
    items = await states(db, identity[0].id, subject=subject_id, latest=True)
    return items[0] if items else None


@router.get("/dashboard")
async def dashboard(db: DB, identity: Identity, zone: Zone) -> Dashboard:
    """Собирает профиль, показатели и ссылку для продолжения чтения."""
    theory = await summary(db, identity[0].id)
    overall, catalog, _ = theory
    active = await listing(db, identity[0].id, "active", 0, 1)
    uid = identity[0].id
    scopes = await analytics.reports(db, uid, "main", theory_summary=theory)
    quiz = scopes["overall"]
    series = await activity.streak(db, uid, zone)
    return Dashboard(
        mistakes=await mistake_counts(db, uid, "main"),
        profile=Profile.model_validate(identity[0]),
        progress=overall,
        subjects=list(catalog.values()),
        continue_at=await resume(db, identity),
        resumable_quiz=active[0] if active else None,
        quiz_coverage_percent=quiz["coverage_percent"],
        accuracy_percent=quiz["accuracy_percent"],
        current_streak=series["current"],
        completed_test_count=quiz["all_banks"]["completed_tests"],
        recent_activity=await queries.rows(db, activity.RECENT, uid, "main"),
        recent_results=await analytics.history(
            db, uid, None, status="completed", sort="finished", limit=3
        ),
        weak_subjects=[
            r
            for r in analytics.topics(scopes)["weak"]
            if r["scope"].startswith("subject:")
        ][:3],
    )
