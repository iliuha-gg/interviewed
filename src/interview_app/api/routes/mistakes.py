"""Персональные ошибки и запуск тренировки по их повторению."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from interview_app.api.routes.identity import DB, Identity
from interview_app.modules.mistakes import service
from interview_app.modules.mistakes.schemas import (
    Mistake,
    MistakeStatus,
    Overview,
    ReviewFilter,
    ReviewStart,
)
from interview_app.modules.quiz.schemas import Bank, Start, State
from interview_app.modules.quiz.service import start, state

router = APIRouter(prefix="/mistakes", tags=["Повторение ошибок"])


@router.get("/overview", response_model=Overview)
async def overview(db: DB, identity: Identity, bank: Bank = "main") -> dict:
    """Количество активных и исправленных ошибок, частые и недавние исправления."""
    return await service.overview(db, identity[0].id, bank)


@router.get("", response_model=list[Mistake])
async def mistakes(
    db: DB,
    identity: Identity,
    bank: Bank = "main",
    status: MistakeStatus | None = None,
    subject_id: str | None = None,
    chapter_id: str | None = None,
    frequent: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict]:
    """Личный список по предмету, главе, состоянию и частоте ошибок."""
    return await service.listing(
        db,
        identity[0].id,
        bank,
        status=status,
        subject_id=subject_id,
        chapter_id=chapter_id,
        frequent=frequent,
        limit=limit,
        offset=offset,
    )


@router.post("/reviews")
async def create_review(body: ReviewStart, db: DB, identity: Identity) -> State:
    """Создаёт тренировку по текущим ошибкам или неверным ответам сданной попытки."""
    config = Start(
        request_key=body.request_key,
        mode="practice",
        bank=body.bank,
        subject_id=body.subject_id,
        count=body.count,
    )
    review = ReviewFilter(**body.model_dump(include=set(ReviewFilter.model_fields)))
    return state(await start(db, identity[0].id, config, review=review))


@router.get("/{question_id}", response_model=Mistake)
async def question(
    question_id: str, db: DB, identity: Identity, bank: Bank = "main"
) -> dict:
    """Последняя оценка, неверный ответ и закреплённые привязки к теории."""
    result = await service.listing(
        db, identity[0].id, bank, question_id=question_id, limit=1
    )
    if not result:
        raise HTTPException(404, "Ошибка не найдена")
    return result[0]
