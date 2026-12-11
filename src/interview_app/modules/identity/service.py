"""Выдача сессий после подтверждения идентичности."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.modules.identity.models import User, UserSession
from interview_app.modules.identity.telegram import TelegramUser


class InactiveAccount(Exception):
    """Учётная запись отключена."""


class UsedLogin(Exception):
    """Подписанный вход уже обменяли на сессию."""


def digest(token: str) -> str:
    """Вычисляет индекс поиска случайного токена."""
    return hashlib.sha256(token.encode()).hexdigest()


async def issue(
    db: AsyncSession,
    profile: TelegramUser,
    ttl: int,
    login_hash: str | None = None,
    *,
    local: bool = False,
) -> str:
    """Атомарно обновляет профиль и выдаёт токен устройству."""
    now = datetime.now(UTC)
    fields = profile.model_dump(exclude={"id"})
    fields["last_login_at"] = now
    telegram_id = -profile.id if local else profile.id
    statement = insert(User).values(telegram_id=telegram_id, **fields)
    user = await db.scalar(
        statement.on_conflict_do_update(
            index_elements=[User.telegram_id],
            set_={**fields, "updated_at": now},
            where=User.is_active,
        ).returning(User.id)
    )
    if user is None:
        raise InactiveAccount
    token = secrets.token_urlsafe(32)
    saved = await db.scalar(
        insert(UserSession)
        .values(
            user_id=user,
            token_hash=digest(token),
            login_hash=login_hash,
            created_at=now,
            expires_at=now + timedelta(seconds=ttl),
        )
        .on_conflict_do_nothing(index_elements=[UserSession.login_hash])
        .returning(UserSession.user_id)
    )
    if saved is None:
        raise UsedLogin
    await db.commit()
    return token
