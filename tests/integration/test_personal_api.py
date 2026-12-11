"""Проверка полного пути с двумя устройствами и выделенной базой."""

import asyncio
import hashlib
import hmac
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import time
from urllib.parse import urlencode

import pytest
from httpx import ASGITransport, AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from interview_app.core.config import get_settings
from interview_app.db.session import get_session
from interview_app.main import create_app
from interview_app.modules.catalog.importer import import_content
from interview_app.modules.identity.models import User, UserSession
from interview_app.modules.identity.service import digest

ROOT = Path(__file__).resolve().parents[2] / "source_materials/source_materials"
SECRET = "integration-only-token"
type Backend = tuple[AsyncClient, async_sessionmaker[AsyncSession]]


def signed(username: str, age: int = 0) -> str:
    user = json.dumps({"id": 9000000000, "username": username}, separators=(",", ":"))
    fields = {
        "user": user,
        "auth_date": str(int(time()) - age),
        "signature": "third-party",
    }
    data = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    key = hmac.new(b"WebAppData", SECRET.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(key, data.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


@pytest.fixture
async def backend(
    migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Backend]:
    engine = create_async_engine(migrated_database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def session() -> AsyncIterator[AsyncSession]:
        async with factory() as db:
            yield db

    monkeypatch.setattr(get_settings(), "bot_token", SecretStr(SECRET))
    monkeypatch.setattr(get_settings(), "dev_auth", True)
    monkeypatch.setattr("interview_app.api.routes.identity.monotonic", lambda: 123.0)
    app = create_app()
    app.dependency_overrides[get_session] = session
    try:
        async with factory.begin() as db:
            await import_content(db, ROOT)
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://local/api/v1/"
        ) as client:
            yield client, factory
    finally:
        await engine.dispose()


@pytest.mark.integration
async def test_sessions(backend: Backend) -> None:
    client, factory = backend

    async def login(raw: str) -> Response:
        return await client.post("auth/telegram", json={"initData": raw})

    assert (await login(signed("old", 3600))).status_code == 401
    assert (await login(signed("tamper").replace("tamper", "other"))).status_code == 401
    raw = signed("first")
    response = await login(raw)
    assert response.status_code == 200
    assert (await login(raw)).status_code == 401
    first = {"Authorization": "Bearer " + response.json()["access_token"]}
    me = (await client.get("users/me", headers=first)).json()
    assert me["telegram_id"] == 9000000000
    second = {
        "Authorization": "Bearer "
        + (await login(signed("updated"))).json()["access_token"]
    }
    profile = (await client.get("users/me", headers=first)).json()
    assert (profile["id"], profile["username"]) == (me["id"], "updated")
    assert (await client.post("auth/logout", headers=first)).status_code == 204
    assert (await client.get("users/me", headers=first)).status_code == 401
    token = (await login(signed("again"))).json()["access_token"]
    async with factory.begin() as db:
        await db.execute(
            update(UserSession)
            .where(UserSession.token_hash == digest(token))
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    assert (
        await client.get("users/me", headers={"Authorization": "Bearer " + token})
    ).status_code == 401
    third = {
        "Authorization": "Bearer "
        + (await login(signed("third"))).json()["access_token"]
    }
    assert (await client.post("auth/logout-all", headers=second)).status_code == 204
    for headers in (second, third):
        assert (await client.get("users/me", headers=headers)).status_code == 401
    active = {
        "Authorization": "Bearer "
        + (await login(signed("active"))).json()["access_token"]
    }
    async with factory.begin() as db:
        await db.execute(
            update(User).where(User.telegram_id == 9000000000).values(is_active=False)
        )
    assert (await client.get("users/me", headers=active)).status_code == 403
    assert (await login(signed("blocked"))).status_code == 403


@pytest.mark.integration
async def test_reading(backend: Backend) -> None:
    client, factory = backend

    async def device(account: int) -> dict[str, str]:
        token = (await client.post("auth/dev/login", json={"account": account})).json()[
            "access_token"
        ]
        return {"Authorization": "Bearer " + token}

    phone, desktop, other = await device(1), await device(1), await device(2)
    path = "progress/lessons/py-types"

    async def put(headers: dict[str, str], **change: object) -> Response:
        return await client.put(path, headers=headers, json=change)

    assert (await client.get("dashboard")).status_code == 401
    assert (await client.get("progress/continue", headers=phone)).json() is None
    assert (await client.get(path, headers=phone)).json()["status"] == "not_started"
    assert (await put(phone, revision=0, concept_id="missing")).status_code == 422
    opened = await put(phone, revision=0, concept_id="concept-001")
    assert opened.json()["status"] == "in_progress"
    results = await asyncio.gather(
        put(phone, revision=1, completed=True),
        put(desktop, revision=1, completed=False),
    )
    assert sorted(r.status_code for r in results) == [200, 409]
    completed = (await put(phone, revision=2, completed=True)).json()
    again = (await put(phone, revision=3, completed=True)).json()
    assert again["completed_at"] == completed["completed_at"]
    assert (await put(desktop, revision=4, completed=False)).json()[
        "completed_at"
    ] is None
    assert (await client.get("progress", headers=phone)).json()[
        "completed_lessons"
    ] == 0
    assert (await client.get("progress/continue", headers=other)).json() is None
    async with factory.begin() as db:
        await import_content(db, ROOT)
    saved = (
        await client.get("progress/continue?subject_id=python", headers=desktop)
    ).json()
    assert (saved["concept_id"], saved["revision"]) == ("concept-001", 5)
    lessons = (
        await client.get("progress/chapters/chapter-01", headers=desktop)
    ).json()["lessons"]
    for lesson in lessons:
        result = await client.put(
            "progress/lessons/" + lesson["lesson_id"],
            headers=phone,
            json={"completed": True, "revision": lesson["revision"]},
        )
        assert result.status_code == 200
    subject = (await client.get("progress/subjects/python", headers=desktop)).json()
    python = json.loads((ROOT / "theory/python.json").read_text())
    total = sum(len(chapter["lessons"]) for chapter in python["chapters"])
    assert (subject["reading_percent"], subject["coverage_percent"]) == (
        round(len(lessons) * 100 / total, 1),
        24,
    )
    dashboard = (await client.get("dashboard", headers=desktop)).json()
    assert dashboard["progress"]["covered_source_questions"] == 30
    assert dashboard["progress"]["coverage_percent"] == 3.75
    activity = (await client.get("statistics/activity", headers=desktop)).json()
    assert sum(row["lesson_completions"] for row in activity) == len(lessons) + 1
    assert dashboard["current_streak"] == 1
    empty = (await client.get("progress/subjects/oop", headers=phone)).json()
    assert empty["reading_percent"] == 0 and empty["coverage_percent"] == 0
    assert (
        await client.get("progress/lessons/missing", headers=phone)
    ).status_code == 404
    for _ in range(30):
        last = await client.post("auth/dev/login", json={"account": 1})
        if last.status_code == 429:
            break
    assert last.status_code == 429
