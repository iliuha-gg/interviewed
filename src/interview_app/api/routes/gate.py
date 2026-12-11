"""Проверка доступа к обучению для персональных маршрутов и каталога."""

from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from interview_app.api.routes.identity import DB, Identity, authenticate, bearer
from interview_app.modules.control.policy import decide, detail
from interview_app.modules.control.settings import cached


async def learner(db: DB, identity: Identity) -> None:
    """403 с кодом причины; проверяется при каждом запросе (отзыв — сразу)."""
    code, settings = await decide(db, identity[0])
    if code is not None:
        raise HTTPException(403, detail(code, settings))


async def catalog_gate(
    db: DB,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    """В публичном режиме каталог открыт; в закрытых — только с доступом."""
    settings = await cached(db)
    if settings["access_mode"] == "public" and not settings["maintenance"]:
        return
    identity = await authenticate(db, credentials)
    await learner(db, identity)
