"""Реестр настраиваемого поведения продукта. Других ключей не бывает."""

from dataclasses import dataclass
from time import monotonic
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.modules.control.models import Setting


@dataclass(frozen=True)
class Spec:
    """Описание настройки: значение по умолчанию и проверка."""

    default: Any
    owner_only: bool = True


MODES = ("public", "invite", "approval")
SPECS: dict[str, Spec] = {
    "access_mode": Spec("public"),
    "registration_open": Spec(True),
    "maintenance": Spec(False, owner_only=False),
    "maintenance_message": Spec(
        "Мы обновляем interviewed. Скоро вернёмся.", owner_only=False
    ),
    "feedback_enabled": Spec(True),
    "invite_default_days": Spec(14),
    "invite_default_uses": Spec(1),
    "notify_access_requests": Spec(True),
}


def valid(key: str, value: Any) -> bool:
    """Тип и допустимые значения каждой настройки."""
    match key:
        case "access_mode":
            return value in MODES
        case "registration_open" | "maintenance" | "feedback_enabled":
            return isinstance(value, bool)
        case "notify_access_requests":
            return isinstance(value, bool)
        case "maintenance_message":
            return isinstance(value, str) and 1 <= len(value.strip()) <= 500
        case "invite_default_days":
            return type(value) is int and 0 <= value <= 365
        case "invite_default_uses":
            return type(value) is int and 0 <= value <= 10000
    return False


async def load(db: AsyncSession) -> dict[str, Any]:
    """Все настройки с умолчаниями (одна маленькая выборка)."""
    values = {k: s.default for k, s in SPECS.items()}
    for row in await db.scalars(select(Setting)):
        if row.key in SPECS and valid(row.key, row.value):
            values[row.key] = row.value
    return values


_cache: tuple[float, dict[str, Any]] | None = None
TTL = 5.0


async def cached(db: AsyncSession) -> dict[str, Any]:
    """Только для публичного каталога: до 5 с на процесс, сброс при записи.

    Персональные маршруты читают настройки при каждом запросе (policy.decide).
    """
    global _cache
    if _cache is not None and monotonic() - _cache[0] < TTL:
        return _cache[1]
    values = await load(db)
    _cache = (monotonic(), values)
    return values


def forget() -> None:
    """Сбрасывает кеш процесса после изменения настроек."""
    global _cache
    _cache = None


async def store(db: AsyncSession, key: str, value: Any, actor: int) -> None:
    """Сохраняет одно значение в текущей транзакции."""
    if key not in SPECS or not valid(key, value):
        raise ValueError(key)
    forget()
    statement = insert(Setting).values(key=key, value=value, updated_by=actor)
    await db.execute(
        statement.on_conflict_do_update(
            index_elements=[Setting.key],
            set_={"value": value, "updated_by": actor, "updated_at": func.now()},
        )
    )
