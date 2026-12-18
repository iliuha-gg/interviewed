"""Рассылки, флаги, состояние системы, аудит и настройки (этап 12.1E).

Настоящий Bot API не вызывается: транспорт подменён, а TelegramTransport
в этих тестах падает при любом обращении.
"""

from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from control_fixtures import TOKEN, Stand, ensure_content, new_id
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from interview_app.modules.control import broadcast
from interview_app.modules.control.settings import forget

pytestmark = pytest.mark.integration


class Fake:
    """Транспорт-заглушка с заранее заданными ответами."""

    def __init__(self, plan: dict[int, broadcast.Outcome] | None = None) -> None:
        self.plan = plan or {}
        self.sent: list[tuple[int, str]] = []

    async def send(self, chat_id: int, text: str) -> broadcast.Outcome:
        self.sent.append((chat_id, text))
        return self.plan.get(chat_id, broadcast.Outcome("sent"))


@pytest.fixture
async def ops(stand: Stand, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Stand]:
    """Запрещает сеть; чистит глобальное состояние после теста."""

    async def no_network(*_: object) -> None:
        raise AssertionError("Bot API must not be called in tests")

    monkeypatch.setattr(broadcast.TelegramTransport, "send", no_network)
    # Уведомления из других тестов (заявки на доступ) не должны попасть в пачку.
    async with stand.factory() as db:
        await db.execute(text("UPDATE control_broadcasts SET status = 'cancelled'"))
        await db.commit()
    yield stand
    async with stand.factory() as db:
        await db.execute(text("DELETE FROM control_settings"))
        await db.execute(text("DELETE FROM control_flags"))
        await db.execute(text("UPDATE control_broadcasts SET status = 'cancelled'"))
        await db.commit()
    forget()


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


async def test_broadcast_lifecycle(ops: Stand, monkeypatch: pytest.MonkeyPatch) -> None:
    stand = ops
    owner = await stand.login(stand.owner)
    creator = await admin(stand, owner, "broadcasts.read", "broadcasts.create")
    sender = await admin(stand, owner, "broadcasts.read", "broadcasts.send")
    users = [new_id() for _ in range(3)]
    for u in users:
        await stand.login(u)
    target = {"audience": "selected", "selected": users}
    count = await stand.client.post(
        "control/broadcasts/count", headers=creator, json=target
    )
    assert count.json()["count"] == 3
    key = str(uuid4())
    body = {**target, "request_key": key, "text": "Новые вопросы\x07 по asyncio"}
    first = await stand.client.post("control/broadcasts", headers=creator, json=body)
    again = await stand.client.post("control/broadcasts", headers=creator, json=body)
    assert first.status_code == again.status_code == 201
    item = first.json()
    assert (
        again.json()["id"] == item["id"] and item["text"] == "Новые вопросы по asyncio"
    )
    path = f"control/broadcasts/{item['id']}"
    assert (
        await stand.client.post(f"{path}/send", headers=creator, json={"expected": 3})
    ).status_code == 403
    assert (
        await stand.client.post(f"{path}/send", headers=sender, json={"expected": 2})
    ).status_code == 409
    fake = Fake()
    monkeypatch.setattr(broadcast, "default_transport", lambda: fake)
    tested = await stand.client.post(f"{path}/test", headers=owner)
    assert tested.status_code == 200 and fake.sent == [
        (stand.owner, "[Тест] Новые вопросы по asyncio")
    ]
    fake.sent.clear()
    started = await stand.client.post(
        f"{path}/send", headers=sender, json={"expected": 3}
    )
    assert started.status_code == 200 and started.json()["recipients"] == 3
    assert (
        await stand.client.post(f"{path}/send", headers=sender, json={"expected": 3})
    ).status_code == 409  # повторный запуск не ставит доставки ещё раз
    fake.plan = {
        users[1]: broadcast.Outcome("blocked", error="403"),
        users[2]: broadcast.Outcome("retry", 60, "429"),
    }
    assert await broadcast.process(stand.factory, fake) == 3
    assert sorted(c for c, _ in fake.sent) == sorted(users)
    state = (await stand.client.get(path, headers=sender)).json()
    assert state["deliveries"] == {"sent": 1, "blocked": 1, "pending": 1}
    assert state["status"] == "sending" and state["sent"] == 1 and state["failed"] == 1
    fake.sent.clear()
    assert await broadcast.process(stand.factory, fake) == 0  # retry_after соблюдён
    due = await broadcast.next_due(stand.factory)
    assert due is not None and 50 < due <= 60  # отправитель проснётся к повтору
    async with stand.factory() as db:
        await db.execute(
            text(
                "UPDATE control_deliveries SET next_at = now() WHERE broadcast_id = :b"
            ),
            {"b": item["id"]},
        )
        await db.commit()
    fake.plan = {}
    assert await broadcast.process(stand.factory, fake) == 1
    assert fake.sent == [(users[2], "Новые вопросы по asyncio")]
    done = (await stand.client.get(path, headers=sender)).json()
    assert done["status"] == "done" and done["sent"] == 2 and done["finished_at"]


async def test_broadcast_cancel_and_lease(ops: Stand) -> None:
    stand = ops
    owner = await stand.login(stand.owner)
    users = [new_id() for _ in range(2)]
    for u in users:
        await stand.login(u)
    item = (
        await stand.client.post(
            "control/broadcasts",
            headers=owner,
            json={
                "audience": "selected",
                "selected": users,
                "request_key": str(uuid4()),
                "text": "Отмена",
            },
        )
    ).json()
    path = f"control/broadcasts/{item['id']}"
    await stand.client.post(f"{path}/send", headers=owner, json={"expected": 2})
    async with stand.factory() as db:  # процесс «упал» с арендованной строкой
        await db.execute(
            text(
                "UPDATE control_deliveries SET status = 'sending',"
                " next_at = now() - interval '1 minute'"
                " WHERE broadcast_id = :b AND telegram_id = :t"
            ),
            {"b": item["id"], "t": users[0]},
        )
        await db.commit()
    cancelled = await stand.client.post(f"{path}/cancel", headers=owner)
    assert cancelled.json()["status"] == "cancelled"
    fake = Fake()
    assert await broadcast.process(stand.factory, fake) == 0 and fake.sent == []
    state = (await stand.client.get(path, headers=owner)).json()
    assert state["deliveries"] == {"cancelled": 2}
    assert (await stand.client.post(f"{path}/cancel", headers=owner)).status_code == 409


async def test_access_request_notifies_owner_once(ops: Stand) -> None:
    stand = ops
    owner = await stand.login(stand.owner)
    await stand.client.put(
        "control/access/policy", headers=owner, json={"access_mode": "approval"}
    )
    applicant = new_id()
    user = await stand.login(applicant)
    for _ in range(2):
        res = await stand.client.post(
            "access/request", headers=user, json={"note": "Хочу готовиться"}
        )
        assert res.status_code == 200
    async with stand.factory() as db:
        rows = (
            await db.execute(
                text(
                    "SELECT b.status, d.telegram_id FROM control_broadcasts b"
                    " JOIN control_deliveries d ON d.broadcast_id = b.id"
                    " JOIN users u ON b.request_key = 'access-' || u.id::text"
                    " WHERE u.telegram_id = :applicant AND b.created_by = 0"
                ),
                {"applicant": applicant},
            )
        ).all()
    assert rows == [("sending", stand.owner)]


async def test_feature_flags(ops: Stand) -> None:
    stand = ops
    await ensure_content(stand.factory)
    owner = await stand.login(stand.owner)
    reader = await admin(stand, owner, "features.read")
    beta_id = new_id()
    beta = await stand.login(beta_id)
    plain = await stand.login(new_id())
    flags = (await stand.client.get("control/features", headers=reader)).json()
    assert {f["key"] for f in flags["items"]} == {"report_button", "exam_mode"}
    assert flags["can_manage"] is False
    assert (
        await stand.client.put(
            "control/features/exam_mode", headers=reader, json={"enabled": False}
        )
    ).status_code == 403
    assert (
        await stand.client.put(
            "control/features/rate_limit", headers=owner, json={"enabled": False}
        )
    ).status_code == 404  # защиты безопасности не являются флагами
    res = await stand.client.put(
        "control/features/exam_mode",
        headers=owner,
        json={"enabled": True, "audience": "selected", "users": [beta_id]},
    )
    assert res.status_code == 200
    assert (await stand.client.get("features", headers=beta)).json()["exam_mode"]
    assert not (await stand.client.get("features", headers=plain)).json()["exam_mode"]
    subject = (await stand.client.get("catalog/subjects")).json()[0]["id"]

    async def exam(headers: dict) -> int:
        res = await stand.client.post(
            "quiz/attempts",
            headers=headers,
            json={
                "request_key": str(uuid4()),
                "mode": "exam",
                "count": 10,
                "subject_id": subject,
            },
        )
        return res.status_code

    assert await exam(plain) == 403
    assert await exam(beta) in (200, 201)
    history = (
        await stand.client.get("control/audit?action=feature.", headers=owner)
    ).json()
    assert history["items"][0]["target"] == "feature/exam_mode"


async def test_system_audit_and_settings(ops: Stand) -> None:
    stand = ops
    owner = await stand.login(stand.owner)
    health = await admin(stand, owner, "system.health.read")
    auditor = await admin(stand, owner, "audit.read")
    res = await stand.client.get("control/system", headers=health)
    assert res.status_code == 200
    data = res.json()
    assert data["database"]["ping_ms"] >= 0 and data["database"]["migration"]
    assert data["database"]["migration"] == data["database"]["migration_head"]
    assert "errors" not in data and data["configuration"]["bot"] is True
    assert TOKEN not in res.text and "change_me" not in res.text
    assert (
        await stand.client.get("control/settings", headers=health)
    ).status_code == 403
    for key, value, code in (
        ("feedback_enabled", False, 200),
        ("feedback_enabled", "no", 422),
        ("invite_default_days", 400, 422),
        ("bot_token", "x", 404),
        ("APP_DATABASE_URL", "x", 404),
    ):
        res = await stand.client.put(
            f"control/settings/{key}", headers=owner, json={"value": value}
        )
        assert res.status_code == code, (key, res.text)
    assert (await stand.client.get("control/settings", headers=owner)).json()[
        "feedback_enabled"
    ] is False
    page = (await stand.client.get("control/audit", headers=auditor)).json()
    assert page["items"][0]["action"] == "settings.update"
    mine = (
        await stand.client.get(
            f"control/audit?actor={stand.owner}&result=ok", headers=auditor
        )
    ).json()
    assert mine["items"] and all(i["actor"] == str(stand.owner) for i in mine["items"])
    assert (await stand.client.get("control/audit", headers=health)).status_code == 403
    async with stand.factory() as db:
        with pytest.raises(DBAPIError):
            await db.execute(text("UPDATE control_audit SET action = 'x'"))
        await db.rollback()
        with pytest.raises(DBAPIError):
            await db.execute(text("DELETE FROM control_audit"))
        await db.rollback()
        await db.execute(text("SET LOCAL interview.audit_retention = 'on'"))
        deleted = await db.execute(
            text("DELETE FROM control_audit WHERE at < now() - interval '400 days'")
        )
        assert deleted.rowcount == 0
        await db.rollback()


async def test_worker_sleeps_when_idle_and_wakes_on_signal(
    ops: Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """В простое база не опрашивается (Neon может уснуть); wake() будит сразу."""
    import asyncio

    from interview_app.api.routes.control.broadcasts import notify_owner

    fake = Fake()
    calls = 0
    real = broadcast.process

    async def counted(*args: object, **kwargs: object) -> int:
        nonlocal calls
        calls += 1
        return await real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(broadcast, "process", counted)
    monkeypatch.setattr(broadcast, "BURST", 0.1)
    assert await broadcast.next_due(ops.factory) is None
    worker = asyncio.create_task(broadcast.run(ops.factory, lambda: fake))
    try:
        await asyncio.sleep(0.5)
        idle_calls = calls
        await asyncio.sleep(2.5)
        assert calls == idle_calls  # простой: ни одного опроса за 2,5 с
        async with ops.factory() as db:
            await notify_owner(db, "wake-" + uuid4().hex, "Новая заявка")
            await db.commit()
        for _ in range(50):
            if fake.sent:
                break
            await asyncio.sleep(0.1)
        assert fake.sent == [(ops.owner, "Новая заявка")]
    finally:
        worker.cancel()
        with pytest.raises(asyncio.CancelledError):
            await worker
