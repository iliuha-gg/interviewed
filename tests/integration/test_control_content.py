"""Content Studio, обратная связь и аналитика (этап 12.1D)."""

import copy
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from conftest import apply_migrations, reset_test_schema
from control_fixtures import Stand, ensure_content, new_id
from sqlalchemy import text

from interview_app.modules.control.settings import forget

pytestmark = pytest.mark.integration


@pytest.fixture
async def studio(stand: Stand, migrated_database_url: str) -> AsyncIterator[Stand]:
    """Курс в базе. Правки редакции остаются в базе и закрывают повторный импорт
    исходников, поэтому после теста схема пересоздаётся, как в test_admin.py."""
    await ensure_content(stand.factory)
    try:
        yield stand
    finally:
        forget()
        await stand.factory.kw["bind"].dispose()
        await reset_test_schema(migrated_database_url)
        apply_migrations(migrated_database_url)


async def admin(stand: Stand, owner: dict, *perms: str) -> dict:
    """Администратор с правами."""
    telegram_id = new_id()
    res = await stand.client.post(
        "control/admins",
        headers=owner,
        json={"telegram_id": telegram_id, "permissions": list(perms)},
    )
    assert res.status_code == 201, res.text
    return await stand.login(telegram_id)


async def started_question(stand: Stand, user: dict) -> tuple[str, dict]:
    """Начинает тренировку и возвращает путь попытки и первый вопрос."""
    subject = (await stand.client.get("catalog/subjects")).json()[0]["id"]
    attempt = await stand.client.post(
        "quiz/attempts",
        headers=user,
        json={
            "request_key": str(uuid4()),
            "mode": "practice",
            "count": 5,
            "subject_id": subject,
        },
    )
    assert attempt.status_code in (200, 201), attempt.text
    path = f"quiz/attempts/{attempt.json()['id']}"
    question = (await stand.client.get(f"{path}/questions/1", headers=user)).json()
    return path, question


async def test_studio_permissions_versions_and_history(studio: Stand) -> None:
    stand = studio
    owner = await stand.login(stand.owner)
    reader = await admin(stand, owner, "content.read")
    editor = await admin(stand, owner, "content.read", "content.questions.edit")
    historian = await admin(stand, owner, "content.read", "content.history.read")
    user = await stand.login(new_id())
    path, before = await started_question(stand, user)
    key = before["question_id"]

    listing = await stand.client.get("control/content/quiz?q=" + key, headers=reader)
    assert [i["id"] for i in listing.json()["items"]] == [key]
    card = (
        await stand.client.get(f"control/content/quiz/{key}", headers=reader)
    ).json()
    assert card["source"]["id"] == card["doc"]["source_question_id"]
    doc = copy.deepcopy(card["doc"])
    doc["options"][0]["text"] += " (уточнено)"

    async def save(headers: dict, action: str, revision: str) -> object:
        return await stand.client.post(
            f"control/content/quiz/{key}",
            headers=headers,
            json={"doc": doc, "action": action, "revision": revision},
        )

    assert (await save(reader, "draft", card["revision"])).status_code == 403
    drafted = await save(editor, "draft", card["revision"])
    assert drafted.status_code == 200, drafted.text
    refused = await save(editor, "publish", drafted.json()["revision"])
    assert refused.status_code == 403 and "content.publish" in refused.json()["detail"]
    assert (
        await save(editor, "archive", drafted.json()["revision"])
    ).status_code == 403
    stale = await save(owner, "publish", card["revision"])
    assert stale.status_code == 409  # ревизия устарела после черновика
    published = await save(owner, "publish", drafted.json()["revision"])
    assert published.status_code == 200, published.text
    live = (await stand.client.get(f"control/content/quiz/{key}", headers=owner)).json()
    assert live["live"]["version"] == card["live"]["version"] + 1
    assert live["live"]["options"][0]["text"].endswith("(уточнено)")
    # Начатая попытка показывает ту версию, с которой началась.
    after = (await stand.client.get(f"{path}/questions/1", headers=user)).json()
    assert after["options"] == before["options"] and after["prompt"] == before["prompt"]
    async with stand.factory() as db:
        versions = await db.scalar(
            text("SELECT count(*) FROM test_question_versions WHERE question_id = :k"),
            {"k": key},
        )
    assert versions >= 2
    assert (
        await stand.client.get(f"control/content/quiz/{key}/history", headers=reader)
    ).status_code == 403
    history = (
        await stand.client.get(f"control/content/quiz/{key}/history", headers=historian)
    ).json()
    assert {"content.draft", "content.publish"} <= {h["action"] for h in history}
    bad = copy.deepcopy(doc)
    bad["options"] = bad["options"][:2]
    checked = await stand.client.post(
        "control/content/quiz/check", headers=reader, json={"doc": bad}
    )
    assert checked.json()["ok"] is False and checked.json()["error"]
    code = copy.deepcopy(doc)
    code["code"] = {"language": "python", "code": "import os\nos.system('x'"}
    syntax = await stand.client.post(
        "control/content/quiz/check", headers=reader, json={"doc": code}
    )
    assert syntax.json()["ok"] is False  # синтаксис проверен, код не исполнялся
    assert (
        await stand.client.get("control/content-export", headers=reader)
    ).status_code == 403


async def test_feedback_flow(studio: Stand) -> None:
    stand = studio
    owner = await stand.login(stand.owner)
    manager = await admin(stand, owner, "feedback.read", "feedback.manage")
    resolver = await admin(stand, owner, "feedback.read", "feedback.resolve")
    user = await stand.login(new_id())
    sent = await stand.client.post(
        "feedback",
        headers=user,
        json={
            "category": "answer",
            "body": "<script>alert(1)</script> Неверный ключ\x00",
            "question_id": "bank-001",
        },
    )
    assert sent.status_code == 201
    item_id = sent.json()["id"]
    assert (
        await stand.client.post(
            "feedback", headers=user, json={"category": "spam", "body": "текст"}
        )
    ).status_code == 422
    inbox = (
        await stand.client.get("control/feedback?question=bank-001", headers=manager)
    ).json()
    item = next(i for i in inbox["items"] if i["id"] == item_id)
    assert item["body"] == "<script>alert(1)</script> Неверный ключ"
    assert (
        await stand.client.put(
            f"control/feedback/{item_id}", headers=manager, json={"status": "resolved"}
        )
    ).status_code == 403
    taken = await stand.client.put(
        f"control/feedback/{item_id}",
        headers=manager,
        json={"status": "in_progress", "assign_to_me": True, "admin_note": "Проверяю"},
    )
    assert taken.status_code == 200
    assert (
        await stand.client.put(
            f"control/feedback/{item_id}", headers=resolver, json={"admin_note": "x"}
        )
    ).status_code == 403
    done = await stand.client.put(
        f"control/feedback/{item_id}", headers=resolver, json={"status": "resolved"}
    )
    assert done.json()["status"] == "resolved"
    for _ in range(9):
        await stand.client.post(
            "feedback", headers=user, json={"category": "general", "body": "ещё одно"}
        )
    limited = await stand.client.post(
        "feedback", headers=user, json={"category": "general", "body": "лишнее"}
    )
    assert limited.status_code == 429
    await stand.client.put(
        "control/access/maintenance", headers=owner, json={"maintenance": False}
    )
    async with stand.factory() as db:
        await db.execute(
            text(
                "INSERT INTO control_settings(key, value) VALUES"
                " ('feedback_enabled', 'false')"
            )
        )
        await db.commit()
    other = await stand.login(new_id())
    off = await stand.client.post(
        "feedback", headers=other, json={"category": "general", "body": "привет"}
    )
    assert off.status_code == 403


async def test_question_analytics(studio: Stand) -> None:
    stand = studio
    owner = await stand.login(stand.owner)
    analyst = await admin(stand, owner, "analytics.overview", "analytics.learning")
    user = await stand.login(new_id())
    path, question = await started_question(stand, user)
    answered = await stand.client.put(
        f"{path}/questions/1/answer",
        headers=user,
        json={
            "revision": 0,
            "question_id": question["question_id"],
            "option_id": question["options"][0]["id"],
        },
    )
    assert answered.status_code == 200, answered.text
    assert (
        await stand.client.get("control/analytics/questions", headers=analyst)
    ).status_code == 403
    data = (
        await stand.client.get(
            "control/analytics/questions?sort=answered&range=all", headers=owner
        )
    ).json()
    row = next(i for i in data["items"] if i["question_id"] == question["question_id"])
    assert row["answered"] >= 1 and row["signal"] == "small_sample"
    learning = (
        await stand.client.get(
            "control/analytics/learning?range=today", headers=analyst
        )
    ).json()
    assert learning["rates"]["practice_started"] >= 1 and learning["subjects"]
    retention = (
        await stand.client.get("control/analytics/retention", headers=owner)
    ).json()
    assert retention["first_test"] >= 1 and retention["registered"] >= 1
    assert (await stand.client.get("control/analytics/users", headers=owner)).json()
    exported = await stand.client.get("control/analytics/export", headers=owner)
    assert exported.text.startswith("question_id,")
