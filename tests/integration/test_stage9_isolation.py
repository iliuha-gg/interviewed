"""Этап 9: закрытость персональных API и изоляция двух учащихся."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from interview_app.core.config import get_settings
from interview_app.db.session import get_session
from interview_app.main import create_app
from interview_app.modules.catalog.importer import import_content

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2] / "source_materials/source_materials"
PUBLIC = ("/health", "/api/v1/catalog/", "/api/v1/auth/")


@pytest.fixture
async def client(
    migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[AsyncClient]:
    """Клиент приложения с dev-входом поверх выделенной тестовой базы."""
    engine = create_async_engine(migrated_database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def session() -> AsyncIterator[AsyncSession]:
        async with factory() as db:
            yield db

    monkeypatch.setattr(get_settings(), "dev_auth", True)
    app = create_app()
    app.dependency_overrides[get_session] = session
    try:
        async with factory.begin() as db:
            await import_content(db, ROOT)
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as http:
            http.app = app  # type: ignore[attr-defined]
            yield http
    finally:
        await engine.dispose()


async def login(client: AsyncClient, account: int) -> dict[str, str]:
    """Возвращает заголовок авторизации локального аккаунта."""
    reply = await client.post("/api/v1/auth/dev/login", json={"account": account})
    return {"Authorization": "Bearer " + reply.json()["access_token"]}


def protected_paths(client: AsyncClient) -> list[str]:
    """Все персональные GET-маршруты учащегося из схемы OpenAPI."""
    schema = client.app.openapi()  # type: ignore[attr-defined]
    return [
        path.replace("{attempt_id}", str(uuid4()))
        .replace("{position}", "1")
        .replace("{question_id}", "bank-001")
        .replace("{lesson_id}", "py-types")
        .replace("{subject_id}", "python")
        .replace("{chapter_id}", "python-basics")
        for path, operations in schema["paths"].items()
        if "get" in operations
        and not path.startswith(PUBLIC)
        and not path.startswith("/api/v1/admin")
    ]


async def test_protected_endpoints_require_session(client: AsyncClient) -> None:
    """Без сессии, с поддельным токеном и после выхода доступ закрыт."""
    paths = protected_paths(client)
    assert len(paths) >= 25
    token = await login(client, 93)
    assert (await client.post("/api/v1/auth/logout", headers=token)).status_code == 204
    for path in paths:
        for headers in ({}, {"Authorization": "Bearer forged"}, token):
            reply = await client.get(path, headers=headers)
            assert reply.status_code == 401, (path, headers.keys())


async def test_two_users_are_isolated(client: AsyncClient) -> None:
    """Второй учащийся не видит и не изменяет данные первого."""
    a, b = await login(client, 91), await login(client, 92)
    api = "/api/v1/"
    lesson = await client.put(
        api + "progress/lessons/py-types",
        headers=a,
        json={"revision": 0, "completed": True},
    )
    assert lesson.status_code == 200
    attempts: dict[str, str] = {}
    revisions: dict[str, int] = {}
    for mode in ("practice", "exam"):
        state = await client.post(
            api + "quiz/attempts",
            headers=a,
            json={"request_key": str(uuid4()), "mode": mode, "count": 2},
        )
        assert state.status_code in {200, 201}, state.text
        aid = state.json()["id"]
        attempts[mode] = aid
        question = (
            await client.get(f"{api}quiz/attempts/{aid}/questions/1", headers=a)
        ).json()
        body = {
            "revision": state.json()["revision"],
            "question_id": question["question_id"],
            "option_id": question["options"][0]["id"],
        }
        url = f"{api}quiz/attempts/{aid}/questions/1/answer"
        answered = await client.put(url, headers=a, json=body)
        assert answered.status_code == 200
        revisions[mode] = answered.json()["attempt"]["revision"]
        assert (await client.put(url, headers=b, json=body)).status_code == 404
        if mode == "exam":
            hidden = await client.get(
                f"{api}quiz/attempts/{aid}/questions/1", headers=a
            )
            assert "feedback" not in hidden.json()
    finish = await client.post(
        f"{api}quiz/attempts/{attempts['practice']}/complete",
        headers=a,
        json={"revision": revisions["practice"], "early": True},
    )
    assert finish.status_code == 200, finish.text

    for aid in attempts.values():
        base = f"{api}quiz/attempts/{aid}"
        for suffix in ("", "/questions/1", "/results", "/review"):
            assert (await client.get(base + suffix, headers=b)).status_code == 404
        for verb, suffix, body in (
            ("PUT", "/position", {"position": 2, "revision": 1}),
            ("POST", "/abandon", {"revision": 1}),
            ("POST", "/retake", {"request_key": str(uuid4())}),
        ):
            reply = await client.request(verb, base + suffix, headers=b, json=body)
            assert reply.status_code == 404, (suffix, reply.status_code)
    exam_results = await client.get(
        f"{api}quiz/attempts/{attempts['exam']}/results", headers=a
    )
    assert "correct_option_id" not in exam_results.text

    assert (await client.get(api + "quiz/attempts", headers=b)).json() == []
    assert (await client.get(api + "statistics/attempts", headers=b)).json() == []
    overview = (await client.get(api + "statistics/overview", headers=b)).json()
    assert overview["total_attempts"] == 0
    mistakes = (await client.get(api + "mistakes/overview", headers=b)).json()
    assert mistakes["ever_incorrect"] == 0
    assert (await client.get(api + "mistakes", headers=b)).json() == []
    own = (await client.get(api + "progress/lessons/py-types", headers=b)).json()
    assert own.get("status", "not_started") == "not_started"
    me_a = (await client.get(api + "users/me", headers=a)).json()
    me_b = (await client.get(api + "users/me", headers=b)).json()
    assert me_a["id"] != me_b["id"]
    assert (await client.get(api + "dashboard", headers=b)).json()["profile"][
        "id"
    ] == me_b["id"]

    forged = await client.post(
        api + "quiz/attempts",
        headers=b,
        json={
            "request_key": str(uuid4()),
            "mode": "practice",
            "count": 1,
            "telegram_id": me_a["telegram_id"],
            "user_id": me_a["id"],
        },
    )
    assert forged.status_code == 422
    assert (await client.get(api + "quiz/attempts", headers=a)).status_code == 200
    a_total = (await client.get(api + "statistics/overview", headers=a)).json()
    assert a_total["total_attempts"] == 2


async def test_dev_login_disabled_outside_development(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Без dev_auth локальный вход и выданные им токены отклоняются."""
    token = await login(client, 94)
    monkeypatch.setattr(get_settings(), "dev_auth", False)
    reply = await client.post("/api/v1/auth/dev/login", json={"account": 94})
    assert reply.status_code == 404
    assert (await client.get("/api/v1/users/me", headers=token)).status_code == 403
    telegram = await client.post("/api/v1/auth/telegram", json={"initData": "x=1"})
    assert telegram.status_code in {401, 503}
