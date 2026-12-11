"""Доступ, приглашения, пользователи и сводка (этап 12.1C)."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from control_fixtures import Stand, ensure_content, new_id
from sqlalchemy import text

from interview_app.modules.control.settings import forget

pytestmark = pytest.mark.integration


@pytest.fixture
async def ops(stand: Stand) -> AsyncIterator[Stand]:
    """Возвращает глобальные настройки к умолчаниям после теста."""
    yield stand
    async with stand.factory() as db:
        await db.execute(text("DELETE FROM control_settings"))
        await db.commit()
    forget()


async def admin(stand: Stand, owner: dict, *perms: str) -> tuple[int, dict]:
    """Назначает администратора с правами и входит от его имени."""
    telegram_id = new_id()
    res = await stand.client.post(
        "control/admins",
        headers=owner,
        json={"telegram_id": telegram_id, "permissions": list(perms)},
    )
    assert res.status_code == 201, res.text
    return telegram_id, await stand.login(telegram_id)


async def policy(stand: Stand, owner: dict, **body: object) -> None:
    res = await stand.client.put("control/access/policy", headers=owner, json=body)
    assert res.status_code == 200, res.text


async def learn(stand: Stand, headers: dict) -> tuple[int, dict]:
    res = await stand.client.get("dashboard", headers=headers)
    return res.status_code, res.json()


async def test_invite_mode_and_redemption(ops: Stand) -> None:
    stand = ops
    owner = await stand.login(stand.owner)
    _, inviter = await admin(stand, owner, "invitations.read", "invitations.create")
    user_id = new_id()
    user = await stand.login(user_id)
    assert (await learn(stand, user))[0] == 200
    await policy(stand, owner, access_mode="invite")
    code, body = await learn(stand, user)
    assert code == 403 and body["detail"]["access"] == "invite_required"
    assert (await stand.client.get("catalog/subjects")).status_code == 401
    assert (await learn(stand, owner))[0] == 200
    assert (await learn(stand, inviter))[0] == 200  # администратор проходит
    made = await stand.client.post(
        "control/invitations",
        headers=inviter,
        json={"max_uses": 2, "grants_beta": True, "access_days": 30, "role": "admin"},
    )
    assert made.status_code == 422  # роль через приглашение не выдаётся
    made = await stand.client.post(
        "control/invitations",
        headers=inviter,
        json={"max_uses": 2, "grants_beta": True, "access_days": 30},
    )
    assert made.status_code == 201
    invite = made.json()
    assert invite["start_param"] == "invite_" + invite["code"]
    redeemed = await stand.client.post(
        "access/redeem", headers=user, json={"code": invite["code"]}
    )
    assert redeemed.json()["redeemed"] is True
    again = await stand.client.post(
        "access/redeem", headers=user, json={"code": invite["code"]}
    )
    assert again.json()["redeemed"] is False
    assert (await learn(stand, user))[0] == 200
    assert (await stand.client.get("catalog/subjects", headers=user)).status_code == 200
    listing = (await stand.client.get("control/invitations", headers=inviter)).json()
    card = next(i for i in listing["items"] if i["id"] == invite["id"])
    assert card["uses"] == 1 and card["remaining"] == 1
    detail = (await stand.client.get(f"control/users/{user_id}", headers=owner)).json()
    assert detail["beta"] is True and detail["access"] == "approved"
    # Отозванное и просроченное приглашения не работают.
    assert (
        await stand.client.delete(
            f"control/invitations/{invite['id']}", headers=inviter
        )
    ).status_code == 403
    assert (
        await stand.client.delete(f"control/invitations/{invite['id']}", headers=owner)
    ).status_code == 204
    other = await stand.login(new_id())
    gone = await stand.client.post(
        "access/redeem", headers=other, json={"code": invite["code"]}
    )
    assert gone.status_code == 404
    late = (
        await stand.client.post("control/invitations", headers=owner, json={})
    ).json()
    async with stand.factory() as db:
        await db.execute(
            text(
                "UPDATE control_invitations SET expires_at = now() - interval '1 s'"
                " WHERE id = :i"
            ),
            {"i": late["id"]},
        )
        await db.commit()
    expired = await stand.client.post(
        "access/redeem", headers=other, json={"code": late["code"]}
    )
    assert expired.status_code == 404
    async with stand.factory() as db:
        logged = await db.scalar(
            text("SELECT count(*) FROM control_audit WHERE after::text LIKE :c"),
            {"c": "%" + invite["code"] + "%"},
        )
    assert logged == 0  # код приглашения не попадает в журнал


async def test_concurrent_redemption_respects_limit(ops: Stand) -> None:
    stand = ops
    owner = await stand.login(stand.owner)
    invite = (
        await stand.client.post(
            "control/invitations", headers=owner, json={"max_uses": 1}
        )
    ).json()
    users = [await stand.login(new_id()) for _ in range(6)]
    results = await asyncio.gather(
        *(
            stand.client.post("access/redeem", headers=h, json={"code": invite["code"]})
            for h in users
        )
    )
    assert sorted(r.status_code for r in results) == [200] + [404] * 5
    async with stand.factory() as db:
        uses = await db.scalar(
            text("SELECT uses FROM control_invitations WHERE id = :i"),
            {"i": invite["id"]},
        )
    assert uses == 1


async def test_approval_flow_and_revocation_keep_progress(ops: Stand) -> None:
    stand = ops
    owner = await stand.login(stand.owner)
    _, moderator = await admin(
        stand, owner, "users.read", "users.access.grant", "users.access.revoke"
    )
    user_id = new_id()
    user = await stand.login(user_id)
    await ensure_content(stand.factory)
    started = await stand.client.put(
        "progress/lessons/py-types", headers=user, json={"revision": 0}
    )
    assert started.status_code == 200, started.text
    await policy(stand, owner, access_mode="approval")
    code, body = await learn(stand, user)
    assert code == 403 and body["detail"]["access"] == "request"
    req = await stand.client.post(
        "access/request", headers=user, json={"note": "Готовлюсь к собеседованию"}
    )
    assert req.json()["access"] == "pending"
    assert (await learn(stand, user))[1]["detail"]["access"] == "pending"
    pending = (
        await stand.client.get("control/access/requests", headers=moderator)
    ).json()
    mine = next(i for i in pending["items"] if i["telegram_id"] == str(user_id))
    assert mine["note"] == "Готовлюсь к собеседованию"
    ok = await stand.client.post(
        f"control/users/{user_id}/access", headers=moderator, json={"action": "approve"}
    )
    assert ok.json()["state"] == "approved"
    assert (await learn(stand, user))[0] == 200  # та же сессия, без перезапуска
    await stand.client.post(
        f"control/users/{user_id}/access", headers=moderator, json={"action": "revoke"}
    )
    code, body = await learn(stand, user)
    assert code == 403 and body["detail"]["access"] == "denied"
    async with stand.factory() as db:
        kept = await db.scalar(
            text(
                "SELECT count(*) FROM lesson_progress p JOIN users u"
                " ON u.id = p.user_id WHERE u.telegram_id = :t"
            ),
            {"t": user_id},
        )
    assert kept == 1
    # Срок доступа истекает без участия администратора.
    soon = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    await stand.client.post(
        f"control/users/{user_id}/access",
        headers=moderator,
        json={"action": "approve", "expires_at": soon},
    )
    assert (await learn(stand, user))[0] == 200
    async with stand.factory() as db:
        await db.execute(
            text(
                "UPDATE control_user_access a SET expires_at = now() - interval '1 s'"
                " FROM users u WHERE u.id = a.user_id AND u.telegram_id = :t"
            ),
            {"t": user_id},
        )
        await db.commit()
    assert (await learn(stand, user))[1]["detail"]["access"] == "expired"
    history = (
        await stand.client.get(f"control/users/{user_id}", headers=owner)
    ).json()["history"]
    assert {"user.approve", "user.revoke"} <= {h["action"] for h in history}


async def test_maintenance_and_registration(ops: Stand) -> None:
    stand = ops
    owner = await stand.login(stand.owner)
    _, ops_admin = await admin(
        stand, owner, "system.health.read", "system.maintenance.manage"
    )
    _, plain = await admin(stand, owner, "audit.read")
    user = await stand.login(new_id())
    denied = await stand.client.put(
        "control/access/maintenance", headers=plain, json={"maintenance": True}
    )
    assert denied.status_code == 403
    assert (
        await stand.client.put(
            "control/access/policy", headers=ops_admin, json={"access_mode": "invite"}
        )
    ).status_code == 403
    on = await stand.client.put(
        "control/access/maintenance",
        headers=ops_admin,
        json={"maintenance": True, "maintenance_message": "Обновляем базу вопросов"},
    )
    assert on.status_code == 200
    code, body = await learn(stand, user)
    assert code == 403
    assert body["detail"] == {
        "access": "maintenance",
        "message": "Обновляем базу вопросов",
    }
    assert (await learn(stand, owner))[0] == 200
    await stand.client.put(
        "control/access/maintenance", headers=ops_admin, json={"maintenance": False}
    )
    assert (await learn(stand, user))[0] == 200
    await policy(stand, owner, registration_open=False)
    from control_fixtures import signed

    refused = await stand.client.post(
        "auth/telegram", json={"initData": signed(new_id())}
    )
    assert refused.status_code == 403
    assert refused.json()["detail"]["access"] == "registration_closed"
    assert (await stand.login(stand.owner)) is not None  # владелец входит
    bad = await stand.client.put(
        "control/access/policy", headers=owner, json={"access_mode": "everyone"}
    )
    assert bad.status_code == 422


async def test_user_management_permissions_and_protection(ops: Stand) -> None:
    stand = ops
    owner = await stand.login(stand.owner)
    moderator_id, moderator = await admin(
        stand,
        owner,
        "users.read",
        "users.block",
        "users.unblock",
        "users.notes.read",
        "users.notes.write",
    )
    other_admin, _ = await admin(stand, owner, "audit.read")
    _, analyst = await admin(stand, owner, "analytics.overview")
    _, exporter = await admin(stand, owner, "users.read", "users.export")
    user_id = new_id()
    user = await stand.login(user_id, f"learner{user_id % 100000}")
    async with stand.factory() as db:
        await db.execute(
            text(
                "UPDATE users SET first_name = '=HYPERLINK(1)' WHERE telegram_id = :t"
            ),
            {"t": user_id},
        )
        await db.commit()
    assert (await stand.client.get("control/users", headers=analyst)).status_code == 403
    found = (
        await stand.client.get(f"control/users?q={user_id}", headers=moderator)
    ).json()
    assert [u["telegram_id"] for u in found["items"]] == [str(user_id)]
    by_name = (
        await stand.client.get(
            f"control/users?q=learner{user_id % 100000}", headers=moderator
        )
    ).json()
    assert str(user_id) in [u["telegram_id"] for u in by_name["items"]]

    async def act(headers: dict, who: int, action: str) -> int:
        res = await stand.client.post(
            f"control/users/{who}/access", headers=headers, json={"action": action}
        )
        return res.status_code

    assert await act(moderator, user_id, "block") == 200
    assert (await stand.client.get("users/me", headers=user)).status_code == 403
    blocked = (
        await stand.client.get("control/users?access=blocked", headers=moderator)
    ).json()
    assert str(user_id) in [u["telegram_id"] for u in blocked["items"]]
    assert await act(moderator, user_id, "unblock") == 200
    assert (await stand.client.get("users/me", headers=user)).status_code == 200
    assert await act(moderator, user_id, "approve") == 403  # нет права grant
    assert await act(moderator, stand.owner, "block") == 403
    assert await act(owner, stand.owner, "block") == 403
    assert await act(moderator, other_admin, "block") == 403
    assert await act(moderator, moderator_id, "block") == 403
    assert await act(owner, other_admin, "block") == 200
    assert await act(owner, other_admin, "unblock") == 200
    note = await stand.client.post(
        f"control/users/{user_id}/notes", headers=moderator, json={"body": "<b>x</b>"}
    )
    assert note.status_code == 201
    seen = (
        await stand.client.get(f"control/users/{user_id}", headers=moderator)
    ).json()
    assert seen["notes"][0]["body"] == "<b>x</b>"  # хранится как текст
    hidden = (
        await stand.client.get(f"control/users/{user_id}", headers=exporter)
    ).json()
    assert hidden["notes"] is None
    assert (
        await stand.client.get("control/users/export", headers=moderator)
    ).status_code == 403
    csv_body = (await stand.client.get("control/users/export", headers=exporter)).text
    assert "'=HYPERLINK(1)" in csv_body and "token" not in csv_body.lower()


async def test_dashboard_counts_real_changes(ops: Stand) -> None:
    stand = ops
    owner = await stand.login(stand.owner)
    _, moderator = await admin(stand, owner, "users.read")

    async def totals() -> dict:
        res = await stand.client.get("control/dashboard?range=7d", headers=owner)
        assert res.status_code == 200
        return res.json()["totals"]

    assert (
        await stand.client.get("control/dashboard", headers=moderator)
    ).status_code == 403
    before = await totals()
    user_id = new_id()
    await stand.login(user_id)
    await stand.client.post(
        f"control/users/{user_id}/access", headers=owner, json={"action": "block"}
    )
    after = await totals()
    assert after["users"] == before["users"] + 1
    assert after["new_today"] == before["new_today"] + 1
    assert after["new_period"] == before["new_period"] + 1
    assert after["blocked"] == before["blocked"] + 1
    for period in ("today", "30d", "90d", "all"):
        data = (
            await stand.client.get(f"control/dashboard?range={period}", headers=owner)
        ).json()
        assert data["series"] and [r["day"] for r in data["retention"]] == [1, 7, 30]
    bad = await stand.client.get("control/dashboard?range=1y", headers=owner)
    assert bad.status_code == 422
