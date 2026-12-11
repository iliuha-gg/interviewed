"""API создания, прохождения и разбора серверных попыток."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from interview_app.api.routes.identity import DB, Identity
from interview_app.modules.control import flags
from interview_app.modules.control.access import resolve
from interview_app.modules.mistakes.schemas import ReviewFilter
from interview_app.modules.quiz import service
from interview_app.modules.quiz.models import Attempt
from interview_app.modules.quiz.schemas import (
    Answer,
    Availability,
    Change,
    Confirmation,
    Finish,
    Navigate,
    Question,
    Results,
    Retake,
    Start,
    State,
    Status,
)

router = APIRouter(prefix="/quiz", tags=["Тестирование"])
Position = Annotated[int, Path(ge=1)]
Limit = Annotated[int, Query(ge=1, le=50)]
Offset = Annotated[int, Query(ge=0)]


async def read_attempt(attempt_id: UUID, db: DB, identity: Identity) -> Attempt:
    """Проверяет владельца при чтении."""
    return await service.owned(db, identity[0].id, attempt_id)


async def lock_attempt(attempt_id: UUID, db: DB, identity: Identity) -> Attempt:
    """Проверяет владельца и сериализует команды устройств."""
    return await service.owned(db, identity[0].id, attempt_id, lock=True)


Read = Annotated[Attempt, Depends(read_attempt)]
Write = Annotated[Attempt, Depends(lock_attempt)]


@router.get("/configurations")
async def configurations(db: DB, identity: Identity) -> list[Availability]:
    """Доступные размеры основного банка и дополнительной практики."""
    return await service.availability(db)


@router.post("/attempts")
async def create(body: Start, db: DB, identity: Identity) -> State:
    """Создаёт попытку или восстанавливает её по ключу запроса."""
    if body.mode == "exam":
        principal = await resolve(db, identity[0])
        if not await flags.enabled(db, principal, "exam_mode"):
            raise HTTPException(403, "Режим экзамена временно недоступен")
    return service.state(await service.start(db, identity[0].id, body))


@router.get("/attempts")
async def attempts(
    db: DB,
    identity: Identity,
    status: Status | None = "active",
    offset: Offset = 0,
    limit: Limit = 20,
) -> list[State]:
    """Список своих попыток по статусу, по умолчанию активных."""
    return await service.listing(db, identity[0].id, status, offset, limit)


@router.get("/attempts/{attempt_id}")
async def resume(a: Read) -> State:
    """Возвращает сохранённую позицию и ревизию."""
    return service.state(a)


@router.get(
    "/attempts/{attempt_id}/questions/{position}", response_model_exclude_none=True
)
async def question(position: Position, a: Read, db: DB) -> Question:
    """Читает один вопрос с разрешённой для режима обратной связью."""
    page = await service.questions(db, a, position, 1)
    if not page:
        raise service.QuizError(404, "Позиция не найдена")
    return page[0]


@router.put("/attempts/{attempt_id}/position")
async def navigate(body: Navigate, a: Write, db: DB) -> State:
    """Переходит к любому вопросу без подтверждения ответа."""
    if body.position > a.total:
        raise service.QuizError(422, "Позиция вне попытки")
    service.check_change(a, body.revision)
    if a.position != body.position:
        a.position = body.position
        a.revision += 1
        await db.commit()
    return service.state(a)


@router.put(
    "/attempts/{attempt_id}/questions/{position}/answer",
    response_model_exclude_none=True,
)
async def confirm(position: Position, body: Answer, a: Write, db: DB) -> Confirmation:
    """Подтверждает неизменяемый ответ и возвращает актуальное состояние."""
    await service.answer(db, a, position, body)
    page = await service.questions(db, a, position, 1)
    return Confirmation(attempt=service.state(a), question=page[0])


@router.post("/attempts/{attempt_id}/complete")
async def complete(body: Finish, a: Write, db: DB) -> State:
    """Сдаёт тест; при пропусках требуется early=true."""
    await service.finish(db, a, "completed", body.revision, body.early)
    return service.state(a)


@router.post("/attempts/{attempt_id}/abandon")
async def abandon(body: Change, a: Write, db: DB) -> State:
    """Закрывает попытку без сдачи."""
    await service.finish(db, a, "abandoned", body.revision)
    return service.state(a)


@router.get("/attempts/{attempt_id}/results")
async def results(a: Read, db: DB) -> Results:
    """Итог завершённой попытки."""
    return await service.results(db, a)


@router.get("/attempts/{attempt_id}/review")
async def review(
    a: Read, db: DB, offset: Offset = 0, limit: Limit = 20
) -> list[Question]:
    """Постраничный подробный разбор закреплённых версий."""
    service.require_completed(a)
    return await service.questions(db, a, offset + 1, limit)


@router.post("/attempts/{attempt_id}/retake")
async def retake(a: Read, body: Retake, db: DB) -> State:
    """Создаёт новую попытку из актуального пула с прежней конфигурацией."""
    config = Start(
        request_key=body.request_key,
        subject_id=a.subject_id,
        mode=a.mode,
        bank=a.bank,
        count=a.requested_count,
    )
    review = ReviewFilter(**a.review_config) if a.review_config is not None else None
    return service.state(
        await service.start(db, a.user_id, config, a.id, review=review)
    )
