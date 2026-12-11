"""Broadcast Center: черновик, предпросмотр, тест владельцу, запуск, отмена.

Создание и запуск — разные права. Запуск атомарно переводит черновик в
«sending» и ставит доставки в очередь PostgreSQL; отправляет фоновый
отправитель (modules/control/broadcast.py). Тесты подменяют транспорт.
"""

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert

from interview_app.api.routes.control.deps import DB, allow
from interview_app.api.routes.control.feedback import plain
from interview_app.core.config import get_settings
from interview_app.modules.control import broadcast
from interview_app.modules.control.access import Principal
from interview_app.modules.control.audit import record
from interview_app.modules.control.models import Broadcast, Delivery

router = APIRouter()
Audience = Literal["all", "approved", "beta", "active", "inactive", "selected"]


def transport() -> broadcast.Transport | None:
    """Транспорт для тестового сообщения; в тестах подменяется."""
    return broadcast.default_transport()


Transport = Annotated[broadcast.Transport | None, Depends(transport)]


class Target(BaseModel):
    """Аудитория рассылки."""

    model_config = ConfigDict(extra="forbid")
    audience: Audience
    selected: list[Annotated[int, Field(ge=1, le=2**53 - 1)]] = Field(
        default_factory=list, max_length=5000
    )


class Draft(Target):
    """Новая рассылка; повтор того же ключа вернёт ту же рассылку."""

    request_key: str = Field(pattern=r"^[A-Za-z0-9-]{8,64}$")
    text: str = Field(min_length=1, max_length=4096)

    @field_validator("text")
    @classmethod
    def clean(cls, value: str) -> str:
        """Обычный текст без управляющих символов."""
        value = plain(value)
        if not value:
            raise ValueError("Пустой текст")
        return value


class Launch(BaseModel):
    """Финальное подтверждение: число получателей, которое видел оператор."""

    model_config = ConfigDict(extra="forbid")
    expected: int = Field(ge=0)


def view(b: Broadcast) -> dict:
    """Карточка рассылки."""
    return {
        "id": b.id,
        "text": b.text,
        "audience": b.audience,
        "selected": [str(x) for x in b.selected or []],
        "status": b.status,
        "recipients": b.recipients,
        "sent": b.sent,
        "failed": b.failed,
        "created_by": str(b.created_by),
        "created_at": b.created_at,
        "started_by": str(b.started_by) if b.started_by else None,
        "started_at": b.started_at,
        "finished_at": b.finished_at,
    }


@router.get("/control/broadcasts")
async def history(
    db: DB, principal: Annotated[Principal, allow("broadcasts.read")]
) -> dict:
    """История рассылок и состояние отправителя."""
    rows = await db.scalars(select(Broadcast).order_by(Broadcast.id.desc()).limit(50))
    settings = get_settings()
    return {
        "items": [view(b) for b in rows],
        "worker": settings.broadcast_worker and settings.bot_token is not None,
        "can_test": principal.can("broadcasts.test")
        and settings.owner_telegram_id is not None,
    }


@router.post("/control/broadcasts/count")
async def recipients(
    body: Target, db: DB, _: Annotated[Principal, allow("broadcasts.create")]
) -> dict:
    """Число получателей без заблокированных и неактивных учётных записей."""
    return {"count": await broadcast.count(db, body.audience, body.selected)}


@router.post("/control/broadcasts", status_code=201)
async def create(
    body: Draft, db: DB, principal: Annotated[Principal, allow("broadcasts.create")]
) -> dict:
    """Черновик; повторный запрос с тем же ключом не создаёт дубликат."""
    if body.audience == "selected" and not body.selected:
        raise HTTPException(422, "Выберите получателей")
    created = await db.scalar(
        insert(Broadcast)
        .values(
            request_key=body.request_key,
            created_by=principal.telegram_id,
            text=body.text,
            audience=body.audience,
            selected=sorted(set(body.selected)),
        )
        .on_conflict_do_nothing(index_elements=[Broadcast.request_key])
        .returning(Broadcast.id)
    )
    if created is not None:
        record(
            db,
            principal.telegram_id,
            principal.role,
            "broadcast.create",
            f"broadcast/{created}",
            after={"audience": body.audience},
        )
    await db.commit()
    item = await db.scalar(
        select(Broadcast).where(Broadcast.request_key == body.request_key)
    )
    return view(item)


async def locked(db: DB, broadcast_id: int) -> Broadcast:
    """Рассылка под блокировкой строки."""
    item = await db.get(Broadcast, broadcast_id, with_for_update=True)
    if item is None:
        raise HTTPException(404, "Рассылка не найдена")
    return item


@router.get("/control/broadcasts/{broadcast_id}")
async def progress(
    broadcast_id: int, db: DB, _: Annotated[Principal, allow("broadcasts.read")]
) -> dict:
    """Карточка и разбивка доставок по статусам."""
    item = await db.get(Broadcast, broadcast_id)
    if item is None:
        raise HTTPException(404, "Рассылка не найдена")
    counts = dict(
        (
            await db.execute(
                select(Delivery.status, func.count())
                .where(Delivery.broadcast_id == broadcast_id)
                .group_by(Delivery.status)
            )
        ).all()
    )
    return {**view(item), "deliveries": counts}


@router.post("/control/broadcasts/{broadcast_id}/test")
async def test_send(
    broadcast_id: int,
    db: DB,
    sender: Transport,
    principal: Annotated[Principal, allow("broadcasts.test")],
) -> dict:
    """Одно сообщение владельцу; получатели рассылки его не получают."""
    owner = get_settings().owner_telegram_id
    if owner is None or sender is None:
        raise HTTPException(409, "Бот или владелец не настроены")
    item = await db.get(Broadcast, broadcast_id)
    if item is None:
        raise HTTPException(404, "Рассылка не найдена")
    outcome = await sender.send(owner, "[Тест] " + item.text)
    record(
        db,
        principal.telegram_id,
        principal.role,
        "broadcast.test",
        f"broadcast/{broadcast_id}",
        after={"status": outcome.status},
        result="ok" if outcome.status == "sent" else "failed",
    )
    await db.commit()
    if outcome.status != "sent":
        raise HTTPException(502, "Telegram не принял тестовое сообщение")
    return {"sent": True}


@router.post("/control/broadcasts/{broadcast_id}/send")
async def launch(
    broadcast_id: int,
    body: Launch,
    db: DB,
    principal: Annotated[Principal, allow("broadcasts.send")],
) -> dict:
    """Запуск только из черновика и только при совпадении числа получателей."""
    item = await locked(db, broadcast_id)
    if item.status != "draft":
        raise HTTPException(409, "Рассылка уже запущена или отменена")
    current = await broadcast.count(db, item.audience, item.selected or [])
    if current != body.expected:
        raise HTTPException(
            409, f"Число получателей изменилось: сейчас {current}. Проверьте снова"
        )
    if current == 0:
        raise HTTPException(409, "Нет получателей")
    item.status = "sending"
    item.started_by = principal.telegram_id
    item.started_at = datetime.now(UTC)
    await db.flush()
    item.recipients = await broadcast.enqueue(db, broadcast_id)
    record(
        db,
        principal.telegram_id,
        principal.role,
        "broadcast.send",
        f"broadcast/{broadcast_id}",
        after={"recipients": item.recipients},
    )
    await db.commit()
    broadcast.wake()
    return view(item)


@router.post("/control/broadcasts/{broadcast_id}/cancel")
async def cancel(
    broadcast_id: int,
    db: DB,
    principal: Annotated[Principal, allow("broadcasts.cancel")],
) -> dict:
    """Неотправленные доставки отменяются; отправленные остаются в истории."""
    item = await locked(db, broadcast_id)
    if item.status not in ("draft", "sending"):
        raise HTTPException(409, "Рассылка уже завершена")
    before = item.status
    await db.execute(
        text("""UPDATE control_deliveries SET status = 'cancelled'
          WHERE broadcast_id = :id AND status IN ('pending', 'sending')"""),
        {"id": broadcast_id},
    )
    item.status = "cancelled"
    item.finished_at = datetime.now(UTC)
    record(
        db,
        principal.telegram_id,
        principal.role,
        "broadcast.cancel",
        f"broadcast/{broadcast_id}",
        before={"status": before},
    )
    await db.commit()
    return view(item)


async def notify_owner(db: DB, request_key: str, message: str) -> None:
    """Системное уведомление владельцу через ту же очередь (без дублей)."""
    owner = get_settings().owner_telegram_id
    if owner is None:
        return
    created = await db.scalar(
        insert(Broadcast)
        .values(
            request_key=request_key[:64],
            created_by=0,
            text=message[:4096],
            audience="selected",
            selected=[owner],
            status="sending",
            recipients=1,
            started_at=datetime.now(UTC),
        )
        .on_conflict_do_nothing(index_elements=[Broadcast.request_key])
        .returning(Broadcast.id)
    )
    if created is not None:
        db.add(Delivery(broadcast_id=created, telegram_id=owner))
        broadcast.wake()  # фиксация транзакции — в вызывающем коде, в окне BURST
