"""Проверки жизнеспособности и готовности backend.

``/health/live`` — процесс отвечает (без БД): для перезапуска контейнера.
``/health/ready`` и ``/health`` — PostgreSQL доступен и схема на актуальной
миграции: для балансировщика и проверки после развёртывания. Ответы не
раскрывают адресов, версий СУБД и конфигурации.
"""

from functools import lru_cache
from typing import Annotated, Literal

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.core.config import get_settings
from interview_app.db.session import get_session

router = APIRouter(tags=["Состояние"])


class HealthResponse(BaseModel):
    """Результат проверки сервера и PostgreSQL."""

    status: Literal["ok"]
    database: Literal["connected"]


class Live(BaseModel):
    """Процесс жив."""

    status: Literal["ok"]
    version: str


@lru_cache(maxsize=1)
def migration_head() -> str | None:
    """Head миграций из каталога alembic (None — каталога нет рядом)."""
    try:
        return ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    except Exception:  # noqa: BLE001 — образ без alembic не должен падать
        return None


async def database(session: AsyncSession) -> str | None:
    """Текущая ревизия схемы или 503."""
    try:
        return await session.scalar(text("SELECT version_num FROM alembic_version"))
    except (SQLAlchemyError, OSError) as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="База данных временно недоступна",
        ) from error


@router.get("/health/live", response_model=Live)
async def live() -> Live:
    """Не обращается к базе."""
    return Live(status="ok", version=get_settings().version)


@router.get("/health", response_model=HealthResponse)
@router.get("/health/ready", response_model=HealthResponse)
async def health(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> HealthResponse:
    """PostgreSQL отвечает и миграции применены до head."""
    current = await database(session)
    head = migration_head()
    if head is not None and current != head:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Схема базы не обновлена",
        )
    return HealthResponse(status="ok", database="connected")
