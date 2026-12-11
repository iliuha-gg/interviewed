"""Определение роли по проверенному Telegram ID при каждом запросе.

Кеша нет: отзыв прав действует со следующего запроса.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.core.config import get_settings
from interview_app.modules.control.models import AdminAssignment, AdminGrant
from interview_app.modules.control.permissions import ALL, effective
from interview_app.modules.identity.models import User

Role = Literal["owner", "admin", "user"]


@dataclass(frozen=True)
class Principal:
    """Пользователь сессии и его действующие права."""

    user: User
    role: Role
    permissions: frozenset[str]

    @property
    def telegram_id(self) -> int:
        """Подтверждённый Telegram ID."""
        return self.user.telegram_id

    def can(self, *permissions: str) -> bool:
        """Владелец может всё; администратор — только выданное."""
        return self.role == "owner" or all(p in self.permissions for p in permissions)


def is_owner(telegram_id: int) -> bool:
    """Сравнивает только с серверной настройкой; локальные ID отрицательны."""
    owner = get_settings().owner_telegram_id
    return owner is not None and telegram_id > 0 and telegram_id == owner


def assignment_state(row: AdminAssignment, registered: bool, now: datetime) -> str:
    """Отображаемый статус: revoked > suspended > expired > pending > active."""
    if row.status != "active":
        return row.status
    if row.expires_at is not None and row.expires_at <= now:
        return "expired"
    return "active" if registered else "pending"


async def resolve(db: AsyncSession, user: User) -> Principal:
    """Возвращает роль из текущего состояния базы."""
    if is_owner(user.telegram_id):
        return Principal(user, "owner", ALL)
    if user.telegram_id <= 0:
        return Principal(user, "user", frozenset())
    now = datetime.now(UTC)
    row = await db.get(AdminAssignment, user.telegram_id, populate_existing=True)
    if row is None or assignment_state(row, True, now) != "active":
        return Principal(user, "user", frozenset())
    granted = set(
        await db.scalars(
            select(AdminGrant.permission).where(
                AdminGrant.telegram_id == row.telegram_id
            )
        )
    )
    permissions = effective(granted)
    if not permissions:
        return Principal(user, "user", frozenset())
    if row.last_active_at is None or now - row.last_active_at > timedelta(minutes=5):
        await db.execute(
            update(AdminAssignment)
            .where(AdminAssignment.telegram_id == row.telegram_id)
            .values(last_active_at=now)
        )
        await db.commit()
        await db.refresh(user)
    return Principal(user, "admin", permissions)
