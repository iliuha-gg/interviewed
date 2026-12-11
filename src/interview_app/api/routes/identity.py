"""Вход через Telegram, локальная разработка и управление сессиями."""

from datetime import datetime
from time import monotonic, time
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.core.config import get_settings
from interview_app.core.security import client_ip
from interview_app.db.session import get_session
from interview_app.modules.control.access import is_owner
from interview_app.modules.control.models import AdminAssignment
from interview_app.modules.control.policy import detail
from interview_app.modules.control.settings import load
from interview_app.modules.identity.models import User, UserSession
from interview_app.modules.identity.service import (
    InactiveAccount,
    UsedLogin,
    digest,
    issue,
)
from interview_app.modules.identity.telegram import TelegramUser, verify

router = APIRouter(tags=["Аккаунт"])
DB = Annotated[AsyncSession, Depends(get_session)]
bearer = HTTPBearer(auto_error=False)


class Profile(BaseModel):
    """Публичные поля своего профиля."""

    model_config = ConfigDict(from_attributes=True)
    id: UUID
    telegram_id: int
    username: str | None
    first_name: str | None
    last_name: str | None
    photo_url: str | None
    language_code: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    last_login_at: datetime


class TelegramLogin(BaseModel):
    """Исходная строка из Telegram.WebApp.initData."""

    model_config = ConfigDict(extra="forbid")
    init_data: str = Field(alias="initData", min_length=1, max_length=16384)


class LocalLogin(BaseModel):
    """Номер из отдельного пространства локальных аккаунтов."""

    model_config = ConfigDict(extra="forbid")
    account: int = Field(ge=1, le=1000)


class AccessToken(BaseModel):
    """Однократно возвращаемый токен устройства."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"


async def limit_login(request: Request) -> None:
    """Ограничивает число обменов с одного адреса в минуту на процесс."""
    window = int(monotonic() // 60)
    state = request.app.state
    if getattr(state, "login_window", None) != window:
        state.login_window = window
        state.login_counts = {}
    ip = client_ip(request.scope)
    counts = state.login_counts
    limit = get_settings().login_rate_limit
    if counts.get(ip, 0) >= limit or (ip not in counts and len(counts) >= 10000):
        raise HTTPException(
            429, "Слишком много попыток входа", headers={"Retry-After": "60"}
        )
    counts[ip] = counts.get(ip, 0) + 1


async def authenticate(
    db: DB, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> tuple[User, UserSession]:
    """Находит активную сессию по отпечатку предъявленного токена."""
    if credentials:
        row = (
            await db.execute(
                select(User, UserSession)
                .join(UserSession)
                .where(
                    UserSession.token_hash == digest(credentials.credentials),
                    UserSession.revoked_at.is_(None),
                    UserSession.expires_at > func.now(),
                )
            )
        ).one_or_none()
        if row:
            if row.User.telegram_id < 0 and not get_settings().dev_auth:
                raise HTTPException(403, "Локальный вход отключён")
            if not row.User.is_active:
                raise HTTPException(403, "Аккаунт отключён")
            return row.User, row.UserSession
    raise HTTPException(
        401, "Требуется активная сессия", headers={"WWW-Authenticate": "Bearer"}
    )


Identity = Annotated[tuple[User, UserSession], Depends(authenticate)]


async def login_response(
    db: AsyncSession,
    response: Response,
    profile: TelegramUser,
    signature: str | None = None,
    *,
    local: bool = False,
) -> AccessToken:
    """Возвращает токен после фиксации транзакции."""
    try:
        token = await issue(
            db, profile, get_settings().session_ttl, signature, local=local
        )
    except InactiveAccount as exc:
        raise HTTPException(403, "Аккаунт отключён") from exc
    except UsedLogin as exc:
        raise HTTPException(401, "Повторно откройте Mini App") from exc
    response.headers["Cache-Control"] = "no-store"
    return AccessToken(access_token=token)


@router.post("/auth/telegram", dependencies=[Depends(limit_login)])
async def telegram(body: TelegramLogin, db: DB, response: Response) -> AccessToken:
    """Обменивает свежие подписанные данные Telegram на одну сессию."""
    settings = get_settings()
    if not settings.bot_token or not settings.bot_token.get_secret_value():
        raise HTTPException(503, "Вход Telegram не настроен")
    try:
        profile, signature = verify(
            body.init_data,
            settings.bot_token.get_secret_value(),
            int(time()),
            settings.init_data_ttl,
        )
    except ValueError as exc:
        raise HTTPException(401, "Недействительные данные Telegram") from exc
    await registration_allowed(db, profile.id)
    return await login_response(db, response, profile, signature)


async def registration_allowed(db: AsyncSession, telegram_id: int) -> None:
    """Закрытая регистрация не пускает новых, кроме владельца и назначенных."""
    if is_owner(telegram_id) or await db.scalar(
        select(User.id).where(User.telegram_id == telegram_id)
    ):
        return
    settings = await load(db)
    if settings["registration_open"]:
        return
    assigned = await db.get(AdminAssignment, telegram_id)
    if assigned is not None and assigned.status == "active":
        return
    raise HTTPException(403, detail("registration_closed", settings))


@router.post("/auth/dev/login", dependencies=[Depends(limit_login)])
async def dev_login(body: LocalLogin, db: DB, response: Response) -> AccessToken:
    """Создаёт сессию выбранного локального аккаунта."""
    if not get_settings().dev_auth:
        raise HTTPException(404, "Локальный вход отключён")
    return await login_response(
        db,
        response,
        TelegramUser(id=body.account, first_name=f"Разработка {body.account}"),
        local=True,
    )


@router.get("/users/me", response_model=Profile)
async def me(identity: Identity) -> User:
    """Возвращает актуальный профиль владельца сессии."""
    return identity[0]


@router.post("/auth/logout", status_code=204)
async def logout(db: DB, identity: Identity) -> Response:
    """Отзывает текущий токен."""
    await db.execute(
        update(UserSession)
        .where(UserSession.token_hash == identity[1].token_hash)
        .values(revoked_at=func.now())
    )
    await db.commit()
    return Response(status_code=204)


@router.post("/auth/logout-all", status_code=204)
async def logout_all(db: DB, identity: Identity) -> Response:
    """Отзывает все сессии аккаунта, включая текущую."""
    await db.execute(select(User.id).where(User.id == identity[0].id).with_for_update())
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == identity[0].id, UserSession.revoked_at.is_(None))
        .values(revoked_at=func.now())
    )
    await db.commit()
    return Response(status_code=204)
