"""Unit-тесты проверки доступности backend."""

from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import SQLAlchemyError

from interview_app.api.routes.health import migration_head
from interview_app.db.session import get_session
from interview_app.main import app


class AvailableSession:
    """Минимальная сессия с успешным ответом базы на актуальной миграции."""

    revision = migration_head()

    async def scalar(self, statement: Any) -> str | None:
        """Имитирует ревизию схемы."""
        return self.revision


class StaleSession(AvailableSession):
    """База доступна, но миграции не применены."""

    revision = "0000000000"


class UnavailableSession:
    """Минимальная сессия с ошибкой подключения."""

    async def scalar(self, statement: Any) -> None:
        """Имитирует недоступную PostgreSQL."""
        raise SQLAlchemyError("database unavailable")


async def request_health(session: Any) -> tuple[int, dict[str, Any]]:
    """Выполняет health-запрос с подменённой сессией."""

    async def override_session() -> AsyncIterator[Any]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.get("/health")
    finally:
        app.dependency_overrides.clear()
    return response.status_code, response.json()


@pytest.mark.asyncio
async def test_health_reports_connected_database() -> None:
    status_code, payload = await request_health(AvailableSession())

    assert status_code == 200
    assert payload == {"status": "ok", "database": "connected"}


@pytest.mark.asyncio
async def test_health_returns_503_for_database_error() -> None:
    status_code, payload = await request_health(UnavailableSession())

    assert status_code == 503
    assert payload == {"detail": "База данных временно недоступна"}


@pytest.mark.asyncio
async def test_ready_requires_current_migration() -> None:
    status_code, payload = await request_health(StaleSession())

    assert status_code == 503
    assert payload == {"detail": "Схема базы не обновлена"}


@pytest.mark.asyncio
async def test_live_does_not_touch_database() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/health/live")
    assert response.status_code == 200 and response.json()["status"] == "ok"
    assert len(response.headers["X-Request-ID"]) >= 8
