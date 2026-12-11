"""Владелец, роли и делегированные администраторы (этап 12.1A–B)."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from control_fixtures import Stand, new_id
from sqlalchemy import select, update

from interview_app.modules.control.models import AdminAssignment, AuditRecord

pytestmark = pytest.mark.integration


async def role(stand: Stand, headers: dict) -> dict:
    res = await stand.client.get("control/me", headers=headers)
    assert res.status_code == 200
    return res.json()


async def appoint(stand: Stand, owner: dict, telegram_id: int, **body: object) -> dict:
    res = await stand.client.post(
        "control/admins", headers=owner, json={"telegram_id": telegram_id, **body}
    )
    assert res.status_code == 201, res.text
    return res.json()


async def test_roles_and_owner_only_endpoints(stand: Stand) -> None:
    owner = await stand.login(stand.owner)
    user = await stand.login(new_id())
    assert (await role(stand, owner))["role"] == "owner"
    assert len((await role(stand, owner))["permissions"]) == 43
    assert await role(stand, user) == {"role": "user", "permissions": []}
    # Полный администратор всё равно не получает маршруты владельца.
    admin_id = new_id()
    await appoint(stand, owner, admin_id, permissions=["audit.read"], preset="full")
    full = (await stand.client.get("control/registry", headers=owner)).json()
    await stand.client.put(
        f"control/admins/{admin_id}/permissions",
        headers=owner,
        json={"permissions": [p["key"] for p in full["permissions"]], "revision": 1},
    )
    admin = await stand.login(admin_id)
    assert (await role(stand, admin))["role"] == "admin"
    for path in ("control/registry", "control/admins", "control/presets"):
        assert (await stand.client.get(path, headers=admin)).status_code == 403
        assert (await stand.client.get(path, headers=user)).status_code == 403
        assert (await stand.client.get(path)).status_code == 401
    escalate = await stand.client.post(
        "control/admins", headers=admin, json={"telegram_id": new_id()}
    )
    assert escalate.status_code == 403
    self_edit = await stand.client.put(
        f"control/admins/{admin_id}/permissions",
        headers=admin,
        json={"permissions": [], "revision": 2},
    )
    assert self_edit.status_code == 403
    async with stand.factory() as db:
        denied = await db.scalar(
            select(AuditRecord).where(
                AuditRecord.actor == admin_id, AuditRecord.result == "denied"
            )
        )
        assert denied is not None and denied.action == "authorization.denied"


async def test_owner_missing_fails_closed(
    stand: Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    from interview_app.core.config import get_settings

    headers = await stand.login(stand.owner)
    monkeypatch.setattr(get_settings(), "owner_telegram_id", None)
    assert (await role(stand, headers))["role"] == "user"
    assert (
        await stand.client.get("control/admins", headers=headers)
    ).status_code == 403
    # Другой ID в настройке — прежний владелец сразу теряет доступ.
    monkeypatch.setattr(get_settings(), "owner_telegram_id", new_id())
    assert (await role(stand, headers))["role"] == "user"


@pytest.mark.parametrize(
    "value", [0, -5, "abc", "12a", True, 1.5, 2**53, "", None, "1" * 17]
)
async def test_invalid_telegram_ids_rejected(stand: Stand, value: object) -> None:
    owner = await stand.login(stand.owner)
    res = await stand.client.post(
        "control/admins", headers=owner, json={"telegram_id": value}
    )
    assert res.status_code == 422


async def test_appointment_lifecycle(stand: Stand) -> None:
    owner = await stand.login(stand.owner)
    target = new_id()
    # Строка цифр допустима: так JS не теряет точность больших ID.
    await appoint(
        stand, owner, str(target), permissions=["users.read"], note="модератор"
    )
    card = (await stand.client.get(f"control/admins/{target}", headers=owner)).json()
    assert card["status"] == "pending" and card["user"] is None
    assert card["telegram_id"] == str(target)
    dup = await stand.client.post(
        "control/admins", headers=owner, json={"telegram_id": target}
    )
    assert dup.status_code == 409
    me_owner = await stand.client.post(
        "control/admins", headers=owner, json={"telegram_id": stand.owner}
    )
    assert me_owner.status_code == 409
    mass = await stand.client.post(
        "control/admins",
        headers=owner,
        json={"telegram_id": new_id(), "role": "owner"},
    )
    assert mass.status_code == 422
    # Первый подтверждённый вход активирует назначение.
    admin = await stand.login(target, "mod_user")
    assert await role(stand, admin) == {"role": "admin", "permissions": ["users.read"]}
    card = (await stand.client.get(f"control/admins/{target}", headers=owner)).json()
    assert card["status"] == "active" and card["user"]["username"] == "mod_user"
    found = (await stand.client.get("control/admins?q=mod_us", headers=owner)).json()
    assert [a["telegram_id"] for a in found] == [str(target)]

    async def status(**body: object) -> int:
        rev = (await stand.client.get(f"control/admins/{target}", headers=owner)).json()
        res = await stand.client.put(
            f"control/admins/{target}",
            headers=owner,
            json={**body, "revision": rev["revision"]},
        )
        return res.status_code

    assert await status(status="suspended") == 200
    assert (await role(stand, admin))["role"] == "user"
    assert await status(status="active") == 200
    assert (await role(stand, admin))["role"] == "admin"
    past = datetime.now(UTC) - timedelta(minutes=1)
    assert await status(expires_at=past.isoformat()) == 422
    async with stand.factory() as db:
        await db.execute(
            update(AdminAssignment)
            .where(AdminAssignment.telegram_id == target)
            .values(expires_at=past)
        )
        await db.commit()
    assert (await role(stand, admin))["role"] == "user"
    card = (await stand.client.get(f"control/admins/{target}", headers=owner)).json()
    assert card["status"] == "expired"
    assert await status(clear_expiry=True) == 200
    assert (await role(stand, admin))["role"] == "admin"
    assert (
        await stand.client.delete(f"control/admins/{target}", headers=owner)
    ).status_code == 204
    assert (await role(stand, admin))["role"] == "user"
    card = (await stand.client.get(f"control/admins/{target}", headers=owner)).json()
    assert card["status"] == "revoked" and card["permission_count"] == 0
    actions = [h["action"] for h in card["history"]]
    for action in (
        "admin.appoint",
        "admin.suspend",
        "admin.reactivate",
        "admin.expiry",
        "admin.revoke",
    ):
        assert action in actions
    # Повторное назначение после отзыва разрешено.
    await appoint(stand, owner, target, permissions=["audit.read"])
    assert (await role(stand, admin))["permissions"] == ["audit.read"]


async def test_permission_dependencies_and_concurrency(stand: Stand) -> None:
    owner = await stand.login(stand.owner)
    target = new_id()
    for bad in (["users.block"], ["content.publish"], ["unknown.perm"]):
        res = await stand.client.post(
            "control/admins",
            headers=owner,
            json={"telegram_id": target, "permissions": bad},
        )
        assert res.status_code == 422
    await appoint(stand, owner, target, permissions=["users.read"])
    admin = await stand.login(target)

    async def put(perms: list[str]) -> int:
        res = await stand.client.put(
            f"control/admins/{target}/permissions",
            headers=owner,
            json={"permissions": perms, "revision": 1},
        )
        return res.status_code

    codes = await asyncio.gather(put(["feedback.read"]), put(["audit.read"]))
    assert sorted(codes) == [200, 409]
    granted = (await role(stand, admin))["permissions"]
    assert granted in (["feedback.read"], ["audit.read"])
    # Сразу после сохранения прав сессия видит новое состояние.
    rev = (await stand.client.get(f"control/admins/{target}", headers=owner)).json()
    res = await stand.client.put(
        f"control/admins/{target}/permissions",
        headers=owner,
        json={"permissions": [], "revision": rev["revision"]},
    )
    assert res.status_code == 200
    assert (await role(stand, admin))["role"] == "user"


async def test_presets_do_not_silently_change_admins(stand: Stand) -> None:
    owner = await stand.login(stand.owner)
    target = new_id()
    await appoint(stand, owner, target, permissions=["analytics.overview"])
    made = await stand.client.post(
        "control/presets",
        headers=owner,
        json={"name": f"Ночная смена {target}", "permissions": ["feedback.read"]},
    )
    assert made.status_code == 201
    key = made.json()["key"]
    taken = await stand.client.post(
        "control/presets",
        headers=owner,
        json={"name": "Moderator", "permissions": []},
    )
    assert taken.status_code == 409
    preview = await stand.client.post(
        "control/presets/apply",
        headers=owner,
        json={"preset": key, "telegram_ids": [target]},
    )
    assert preview.json()["changes"] == [
        {
            "telegram_id": str(target),
            "add": ["feedback.read"],
            "remove": ["analytics.overview"],
        }
    ]
    card = (await stand.client.get(f"control/admins/{target}", headers=owner)).json()
    assert card["permissions"] == ["analytics.overview"]
    applied = await stand.client.post(
        "control/presets/apply",
        headers=owner,
        json={"preset": key, "telegram_ids": [target], "dry_run": False},
    )
    assert applied.json()["applied"] is True
    preset_id = key.split(":")[1]
    edit = await stand.client.put(
        f"control/presets/{preset_id}",
        headers=owner,
        json={
            "name": f"Ночная смена {target}",
            "permissions": ["feedback.read", "feedback.manage"],
        },
    )
    assert edit.status_code == 200
    card = (await stand.client.get(f"control/admins/{target}", headers=owner)).json()
    assert card["permissions"] == ["feedback.read"]
    assert (
        await stand.client.delete(f"control/presets/{preset_id}", headers=owner)
    ).status_code == 204
    names = [
        p["key"]
        for p in (await stand.client.get("control/presets", headers=owner)).json()
    ]
    assert key not in names and "full" in names


async def test_local_accounts_are_never_privileged(
    stand: Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    from interview_app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "dev_auth", True)
    monkeypatch.setattr(get_settings(), "owner_telegram_id", 7)
    res = await stand.client.post("auth/dev/login", json={"account": 7})
    headers = {"Authorization": "Bearer " + res.json()["access_token"]}
    assert (await role(stand, headers))["role"] == "user"
