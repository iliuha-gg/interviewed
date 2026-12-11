"""Общий стенд тестов управления: настоящий подписанный вход Telegram."""

import hashlib
import hmac
import json
import secrets
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from time import time
from urllib.parse import urlencode

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from interview_app.core.config import get_settings
from interview_app.db.session import get_session
from interview_app.main import create_app

TOKEN = "control-tests-token"


def signed(telegram_id: int, username: str | None = None) -> str:
    """Свежий уникальный initData, подписанный тестовым токеном."""
    user = {"id": telegram_id, "first_name": f"U{telegram_id % 1000}"}
    if username:
        user["username"] = username
    fields = {
        "user": json.dumps(user, separators=(",", ":")),
        "auth_date": str(int(time())),
        "query_id": secrets.token_hex(8),
    }
    data = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    key = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(key, data.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def new_id() -> int:
    """Положительный ID в диапазоне Telegram, уникальный для теста."""
    return 6_000_000_000 + secrets.randbelow(1_000_000_000)


@dataclass
class Stand:
    """Клиент API, фабрика сессий БД и ID владельца."""

    client: AsyncClient
    factory: async_sessionmaker[AsyncSession]
    owner: int

    async def login(self, telegram_id: int, username: str | None = None) -> dict:
        """Возвращает заголовок авторизации для подписанного входа."""
        res = await self.client.post(
            "auth/telegram", json={"initData": signed(telegram_id, username)}
        )
        assert res.status_code == 200, res.text
        return {"Authorization": "Bearer " + res.json()["access_token"]}


@pytest.fixture
async def stand(
    migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Stand]:
    """Приложение с тестовым токеном бота и случайным владельцем."""
    engine = create_async_engine(migrated_database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def session() -> AsyncIterator[AsyncSession]:
        async with factory() as db:
            yield db

    owner = new_id()
    settings = get_settings()
    monkeypatch.setattr(settings, "bot_token", SecretStr(TOKEN))
    monkeypatch.setattr(settings, "owner_telegram_id", owner)
    monkeypatch.setattr(settings, "login_rate_limit", 100000)
    monkeypatch.setattr(settings, "write_rate_limit", 100000)
    app = create_app()
    app.dependency_overrides[get_session] = session
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://local/api/v1/"
        ) as client:
            yield Stand(client, factory, owner)
    finally:
        await engine.dispose()


CONTENT = Path(__file__).resolve().parents[2] / "source_materials/source_materials"


async def ensure_content(factory: async_sessionmaker[AsyncSession]) -> None:
    """Импортирует курс в пустую базу; правки редакции повторный импорт не трогает."""
    from sqlalchemy import text

    from interview_app.modules.catalog.importer import import_content

    async with factory.begin() as db:
        if not await db.scalar(text("SELECT EXISTS (SELECT 1 FROM test_questions)")):
            await import_content(db, CONTENT)
