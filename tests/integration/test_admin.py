"""Браузерные контракты панели на изолированной PostgreSQL."""

import copy
import json
import re
import secrets
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from analytics_fixtures import ROOT, Case, attempt, pool
from conftest import apply_migrations, reset_test_schema
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from interview_app.core.config import get_settings
from interview_app.db.session import get_session
from interview_app.main import create_app
from interview_app.modules.admin import content, reports, security, transfer
from interview_app.modules.admin.models import Audit, BrowserSession
from interview_app.modules.catalog.importer import import_content
from interview_app.modules.catalog.models import TestQuestionVersion as Version

pytestmark = pytest.mark.integration
BASE = "http://test/admin"


def keys(value: object) -> set[str]:
    """Собирает имена полей JSON: в тексте уроков слова вроде telegram_id допустимы."""
    if isinstance(value, dict):
        return set(value).union(*(keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(keys(v) for v in value))
    return set()


def hidden(response: Response, name: str) -> str:
    field = re.search(rf'name="{name}"\s+value="([^"]+)"', response.text)
    assert field, response.text[:250]
    return field[1]


async def signin(case: Case, role: str = "owner") -> str:
    client, db, _ = case
    password = secrets.token_urlsafe(20)
    await security.create_staff(db, role, password, role)
    page = await client.get(BASE + "/login")
    response = await client.post(
        BASE + "/login",
        data={"login": role, "password": password, "csrf": hidden(page, "csrf")},
    )
    assert page.headers["referrer-policy"] == "same-origin"
    assert response.status_code == 303, response.text
    assert "HttpOnly" in response.headers["set-cookie"]
    return hidden(await client.get(BASE), "csrf")


async def edit(
    client: AsyncClient,
    csrf: str,
    kind: str,
    key: str,
    document: dict,
    action: str = "publish",
) -> Response:
    path = BASE + "/content/" + kind + "/" + key
    page = await client.get(path)
    return await client.post(
        path,
        data={
            "csrf": csrf,
            "revision": hidden(page, "revision"),
            "document": json.dumps(document),
            "action": action,
        },
    )


async def test_admin_sessions_roles_and_users(case: Case) -> None:
    client, db, uid = case
    assert (await client.get(BASE)).status_code == 303
    assert (
        await client.post(BASE + "/users/" + str(uid), data={"action": "block"})
    ).status_code == 401
    csrf = await signin(case, "support")
    for path in ("/staff", "/export", "/audit", "/content/quiz", "/sources"):
        assert (await client.get(BASE + path)).status_code == 403
    assert (await client.post(BASE + "/import", data={"csrf": csrf})).status_code == 403
    assert (await client.get(BASE + "/users?q=-85")).status_code == 200
    path = BASE + "/users/" + str(uid)
    assert (await client.post(path, data={"action": "block"})).status_code == 403
    assert (
        await client.post(
            path,
            data={"action": "block", "csrf": csrf},
            headers={"Origin": "https://other.invalid"},
        )
    ).status_code == 403
    assert (
        await client.post(path, data={"action": "block", "csrf": csrf})
    ).status_code == 303
    assert (await client.get("users/me")).status_code == 401
    assert (
        await client.post(path, data={"action": "unblock", "csrf": csrf})
    ).status_code == 303
    assert (await client.get("users/me")).status_code == 401
    assert (await client.post(BASE + "/logout", data={"csrf": csrf})).status_code == 303
    assert (await client.get(BASE + "/users")).status_code == 303
    csrf = await signin(case)
    assert (
        await client.post(BASE + "/staff/owner", data={"csrf": csrf, "action": "block"})
    ).status_code == 409
    assert (await client.get(BASE + "/audit")).status_code == 200
    assert (
        await db.scalar(
            select(func.count()).select_from(Audit).where(Audit.action == "block")
        )
        == 1
    )
    await db.execute(
        update(BrowserSession).values(expires_at=datetime.now(UTC) - timedelta(days=1))
    )
    assert (await client.get(BASE)).status_code == 303


@pytest.fixture
async def published_case(
    migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Case]:
    """Разделяет транзакции HTTP-запросов для проверки кеша после commit."""
    engine = create_async_engine(migrated_database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(get_settings(), "dev_auth", True)
    app = create_app()

    async def session() -> AsyncIterator[AsyncSession]:
        async with factory() as db:
            yield db

    app.dependency_overrides[get_session] = session
    try:
        async with factory.begin() as db:
            await import_content(db, ROOT)
        async with (
            AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test/api/v1/"
            ) as client,
            factory() as db,
        ):
            login = await client.post("auth/dev/login", json={"account": 85})
            client.headers["Authorization"] = "Bearer " + login.json()["access_token"]
            uid = UUID((await client.get("users/me")).json()["id"])
            yield client, db, uid
    finally:
        await engine.dispose()
        await reset_test_schema(migrated_database_url)
        apply_migrations(migrated_database_url)


async def test_content_versions_and_visibility(published_case: Case) -> None:
    case = published_case
    client, db, _ = case
    csrf = await signin(case, "editor")
    assert (await client.get(BASE + "/users")).status_code == 403
    sources = await client.get(BASE + "/sources?q=1")
    assert sources.status_code == 200 and "/admin/content/quiz/bank-001" in sources.text
    initial = await content.live(db, "quiz", "bank-001")
    assert (
        await edit(client, csrf, "quiz", "bank-001", initial, "unpublish")
    ).status_code == 409
    s = {"id": "test-editorial", "title": "Тестовый предмет", "position": 0}
    assert (await edit(client, csrf, "subject", "new", s)).status_code == 303
    assert (
        await edit(client, csrf, "subject", s["id"], s, "archive")
    ).status_code == 303
    assert s["id"] not in (await client.get("catalog/subjects")).text
    chapter = await content.live(db, "chapter", "chapter-01")
    assert (
        await edit(
            client,
            csrf,
            "chapter",
            "new",
            dict(
                chapter,
                id="new-chapter",
                subject_id=s["id"],
                source_section_id=901,
                status="planned",
            ),
        )
    ).status_code == 303
    lesson = await content.live(db, "lesson", "py-types")
    public = await client.get("catalog/lessons/py-types")
    lesson["title"] = "Тест редакции <имя>"
    assert (
        await edit(client, csrf, "lesson", lesson["id"], lesson, "draft")
    ).status_code == 303
    assert (await client.get("catalog/lessons/py-types")).json()["title"] != lesson[
        "title"
    ]
    bad = copy.deepcopy(lesson)
    bad["concepts"][0]["source_question_ids"] = [799]
    assert (await edit(client, csrf, "lesson", lesson["id"], bad)).status_code == 409
    r = await edit(client, csrf, "lesson", lesson["id"], lesson)
    assert r.status_code == 303, r.text
    p = await client.get(
        "catalog/lessons/py-types", headers={"If-None-Match": public.headers["etag"]}
    )
    assert p.status_code == 200 and p.json()["title"] == lesson["title"]
    assert (
        "Тест редакции &lt;имя&gt;" in (await client.get(BASE + "/content/lesson")).text
    )
    question = (await pool(db))[0]
    origin = await attempt(case, [question], 1)
    key = question["question_id"]
    doc = await content.live(db, "quiz", key)
    bad = dict(doc, correct_option_id="absent")
    assert (await edit(client, csrf, "quiz", key, bad)).status_code == 409
    doc.update(prompt="Новая редакция", adaptation_reason="Уточнение условия")
    response = await edit(client, csrf, "quiz", key, doc)
    assert response.status_code == 303, response.text
    old = await db.get(Version, (key, 1))
    assert old.prompt != doc["prompt"] and await db.get(Version, (key, 2))
    assert (await client.get(f"quiz/attempts/{origin}/review")).json()[0][
        "prompt"
    ] == old.prompt
    assert (
        await edit(client, csrf, "lesson", "py-types", lesson, "unpublish")
    ).status_code == 303
    assert (await client.get("catalog/lessons/py-types")).status_code == 404


async def test_atomic_exchange(case: Case) -> None:
    client, db, _ = case
    csrf = await signin(case)

    async def send(
        bundle: dict, action: str = "preview", receipt: str = ""
    ) -> Response:
        return await client.post(
            BASE + "/import",
            data={
                "csrf": csrf,
                # Как JSON.stringify в панели: UTF-8 без \uXXXX, иначе x3 к размеру.
                "document": json.dumps(bundle, ensure_ascii=False),
                "action": action,
                "receipt": receipt,
            },
        )

    full = (await client.get(BASE + "/export")).json()
    assert len(full["files"]["questions.json"]["sections"]) == 29
    assert "telegram_id" not in keys(full)
    result = await send(full)
    assert result.status_code == 200, result.text
    counts = result.json()["counts"]
    assert set(counts) == {"same"} and counts["same"] > 800
    bundle = (await client.get(BASE + "/export?chapter=chapter-01")).json()
    lesson = bundle["files"]["theory/python.json"]["chapters"][0]["lessons"][0]
    key = lesson["id"]
    lesson["title"] = "Уточнённый урок"
    lesson["version"] += 1
    preview = await send(bundle)
    assert preview.status_code == 200, preview.text
    assert preview.json()["counts"]["changed"] == 1
    assert (await content.live(db, "lesson", key))["title"] != lesson["title"]
    assert (await send(bundle, "apply", "wrong")).status_code == 409
    assert (await send(bundle, "apply", preview.json()["receipt"])).status_code == 200
    assert (await content.live(db, "lesson", key))["title"] == lesson["title"]
    assert (await send(full)).status_code == 409
    with pytest.raises(ValueError, match="Конфликт"):
        await import_content(db, ROOT)
    assert (await send((await client.get(BASE + "/export")).json())).status_code == 200
    qs = bundle["files"]["tests/python.json"]["questions"]
    qs.append(qs[0])
    assert (await send(bundle)).status_code == 409


async def test_rate_limit_and_exam_metrics(case: Case) -> None:
    client, db, _ = case
    q = (await pool(db))[:2]
    await attempt(case, q, 0, mode="exam", status="active")
    await attempt(case, q, 0, mode="exam", status="abandoned")
    assert (await reports.dashboard(db))["metrics"]["accuracy"] is None
    await attempt(case, q, 1)
    assert (await reports.dashboard(db))["metrics"]["accuracy"] == 50
    await signin(case, "support")
    nonce = hidden(await client.get(BASE + "/login"), "csrf")
    for _ in range(9):
        r = await client.post(
            BASE + "/login",
            data={"login": "support", "password": "invalid", "csrf": nonce},
        )
    assert r.status_code == 429


async def test_restore_export_to_empty_database(migrated_database_url: str) -> None:
    """Восстанавливает карточки и черновики в чистой выделенной PostgreSQL."""
    engine = create_async_engine(migrated_database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    try:
        async with factory() as db:
            await import_content(db, ROOT)
            key = "py-types"
            lesson = await content.live(db, "lesson", key)
            await content.save(
                db,
                "qa",
                "lesson",
                key,
                lesson,
                "archive",
                await content.revision(db, "lesson", key),
            )
            draft = {"id": "restored-draft", "title": "Черновик"}
            await content.save(
                db,
                "qa",
                "subject",
                draft["id"],
                draft,
                "draft",
                await content.revision(db, "subject", draft["id"]),
            )
            bundle = await transfer.export(db)
            await db.rollback()
        await reset_test_schema(migrated_database_url)
        apply_migrations(migrated_database_url)
        async with factory.begin() as db:
            preview = await transfer.apply_bundle(db, "qa", bundle, "", "", False)
            assert preview["counts"]["added"] >= 800
            await transfer.apply_bundle(
                db, "qa", bundle, "", "", True, preview["receipt"]
            )
        async with factory() as db:
            restored = await transfer.export(db)
            assert restored["files"] == bundle["files"]
            assert restored["drafts"] == bundle["drafts"]
    finally:
        await engine.dispose()
        await reset_test_schema(migrated_database_url)
        apply_migrations(migrated_database_url)
