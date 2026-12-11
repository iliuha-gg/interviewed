"""Зависимости авторизации. Каждый защищённый маршрут объявляет права явно.

Пример: ``@router.get("/x", dependencies=[allow("users.read")])`` или параметр
``principal: Annotated[Principal, allow("users.read")]``. Только владелец —
``owner_only``. Права проверяются на сервере при каждом запросе.
"""

from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.api.routes.identity import Identity
from interview_app.db.session import get_session
from interview_app.modules.control.access import Principal, resolve
from interview_app.modules.control.audit import record
from interview_app.modules.control.permissions import PERMISSIONS

DB = Annotated[AsyncSession, Depends(get_session)]
DENIED = "Недостаточно прав"


async def current(db: DB, identity: Identity) -> Principal:
    """Роль владельца сессии по текущему состоянию базы."""
    return await resolve(db, identity[0])


Current = Annotated[Principal, Depends(current)]


async def deny(db: AsyncSession, principal: Principal, request: Request) -> None:
    """Фиксирует отказ администратора или попытку изменения и отвечает 403."""
    if principal.role != "user" or request.method != "GET":
        actor = principal.telegram_id  # прочитать до rollback: объект истечёт
        await db.rollback()
        record(
            db,
            actor if actor > 0 else None,
            principal.role,
            "authorization.denied",
            f"{request.method} {request.url.path}",
            result="denied",
        )
        await db.commit()
    raise HTTPException(403, DENIED)


def allow(*permissions: str):  # noqa: ANN201
    """Требует все перечисленные права (владелец проходит всегда)."""
    unknown = [p for p in permissions if p not in PERMISSIONS]
    if unknown:
        raise ValueError(f"Неизвестные права: {unknown}")

    async def check(db: DB, principal: Current, request: Request) -> Principal:
        if principal.can(*permissions):
            return principal
        await deny(db, principal, request)
        raise AssertionError  # pragma: no cover

    return Depends(check)


def any_of(*permissions: str):  # noqa: ANN201
    """Требует хотя бы одно из прав."""

    async def check(db: DB, principal: Current, request: Request) -> Principal:
        if principal.role == "owner" or principal.permissions & set(permissions):
            return principal
        await deny(db, principal, request)
        raise AssertionError  # pragma: no cover

    return Depends(check)


async def _owner(db: DB, principal: Current, request: Request) -> Principal:
    if principal.role == "owner":
        return principal
    await deny(db, principal, request)
    raise AssertionError  # pragma: no cover


owner_only = Depends(_owner)
Owner = Annotated[Principal, owner_only]
