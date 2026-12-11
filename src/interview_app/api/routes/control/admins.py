"""Администраторы и наборы прав. Все маршруты — только владелец."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from interview_app.api.routes.control.deps import DB, Owner
from interview_app.modules.control.access import assignment_state, is_owner
from interview_app.modules.control.audit import record
from interview_app.modules.control.models import (
    AdminAssignment,
    AdminGrant,
    AuditRecord,
    Preset,
    PresetPermission,
)
from interview_app.modules.control.permissions import ALL, PRESETS, missing
from interview_app.modules.identity.models import User

router = APIRouter()
MAX_ID = 2**53 - 1


def _telegram_id(value: object) -> object:
    """Принимает положительное целое или строку цифр; bool и дроби — нет."""
    if isinstance(value, bool):
        raise ValueError("Telegram ID — положительное целое число")
    if isinstance(value, str):
        value = value.strip()
        if not value.isdigit() or len(value) > 16:
            raise ValueError("Telegram ID — положительное целое число")
        return int(value)
    return value


TelegramId = Annotated[int, BeforeValidator(_telegram_id), Field(ge=1, le=MAX_ID)]
Permissions = Annotated[list[str], Field(max_length=len(ALL))]


class Strict(BaseModel):
    """Лишние поля отклоняются: роль или владельца передать нельзя."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Appoint(Strict):
    """Назначение администратора."""

    telegram_id: TelegramId
    permissions: Permissions = []
    preset: str | None = Field(None, max_length=64)
    expires_at: datetime | None = None
    note: str | None = Field(None, max_length=2000)


class PermissionUpdate(Strict):
    """Полная замена прав с ревизией."""

    permissions: Permissions
    preset: str | None = Field(None, max_length=64)
    revision: int


class StatusUpdate(Strict):
    """Статус, срок и заметка администратора."""

    status: Literal["active", "suspended"] | None = None
    expires_at: datetime | None = None
    clear_expiry: bool = False
    note: str | None = Field(None, max_length=2000)
    revision: int


class PresetBody(Strict):
    """Пользовательский набор прав."""

    name: str = Field(min_length=1, max_length=64)
    permissions: Permissions


class ApplyPreset(Strict):
    """Применение набора к администраторам."""

    preset: str = Field(min_length=1, max_length=64)
    telegram_ids: list[TelegramId] = Field(min_length=1, max_length=200)
    dry_run: bool = True


def checked(permissions: list[str]) -> set[str]:
    """Только известные права с выполненными зависимостями."""
    chosen = set(permissions)
    unknown = sorted(chosen - ALL)
    if unknown:
        raise HTTPException(422, f"Неизвестные права: {', '.join(unknown)}")
    gaps = missing(chosen)
    if gaps:
        first, needs = next(iter(gaps.items()))
        raise HTTPException(422, f"Право {first} требует: {', '.join(needs)}")
    return chosen


def future(value: datetime | None) -> datetime | None:
    """Проверяет, что срок задан с часовым поясом и в будущем."""
    if value is None:
        return None
    if value.tzinfo is None:
        raise HTTPException(422, "Укажите дату со смещением часового пояса")
    if value <= datetime.now(UTC):
        raise HTTPException(422, "Срок должен быть в будущем")
    return value


async def grants(db: DB, telegram_id: int) -> set[str]:
    """Текущие права администратора."""
    return set(
        await db.scalars(
            select(AdminGrant.permission).where(AdminGrant.telegram_id == telegram_id)
        )
    )


async def replace_grants(db: DB, telegram_id: int, permissions: set[str]) -> None:
    """Заменяет права одной операцией в транзакции."""
    await db.execute(delete(AdminGrant).where(AdminGrant.telegram_id == telegram_id))
    if permissions:
        await db.execute(
            insert(AdminGrant),
            [
                {"telegram_id": telegram_id, "permission": p}
                for p in sorted(permissions)
            ],
        )


def card(row: AdminAssignment, user: User | None, count: int, now: datetime) -> dict:
    """Карточка администратора без служебных полей."""
    return {
        "telegram_id": str(row.telegram_id),
        "status": assignment_state(row, user is not None, now),
        "preset": row.preset,
        "note": row.note,
        "expires_at": row.expires_at,
        "appointed_at": row.appointed_at,
        "last_active_at": row.last_active_at,
        "revision": row.revision,
        "permission_count": count,
        "user": None
        if user is None
        else {
            "username": user.username,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "photo_url": user.photo_url,
            "last_login_at": user.last_login_at,
        },
    }


async def locked(db: DB, telegram_id: int) -> AdminAssignment:
    """Назначение с блокировкой строки."""
    row = await db.get(AdminAssignment, telegram_id, with_for_update=True)
    if row is None:
        raise HTTPException(404, "Администратор не найден")
    return row


@router.get("/control/admins")
async def list_admins(
    db: DB, _: Owner, q: str = "", status: str = "", limit: int = 100
) -> list[dict]:
    """Поиск по ID, имени и username; статус вычисляется на лету."""
    count = (
        select(func.count())
        .where(AdminGrant.telegram_id == AdminAssignment.telegram_id)
        .scalar_subquery()
    )
    stmt = (
        select(AdminAssignment, User, count)
        .outerjoin(User, User.telegram_id == AdminAssignment.telegram_id)
        .order_by(AdminAssignment.appointed_at.desc())
        .limit(min(max(limit, 1), 200))
    )
    text = q.strip()[:64]
    if text:
        like = (
            "%"
            + text.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
            + "%"
        )
        conditions = [
            User.username.ilike(like),
            User.first_name.ilike(like),
            User.last_name.ilike(like),
        ]
        if text.isdigit() and len(text) <= 16:
            conditions.append(AdminAssignment.telegram_id == int(text))
        stmt = stmt.where(or_(*conditions))
    now = datetime.now(UTC)
    rows = [card(a, u, n, now) for a, u, n in (await db.execute(stmt)).all()]
    return [r for r in rows if not status or r["status"] == status]


@router.post("/control/admins", status_code=201)
async def appoint(body: Appoint, db: DB, owner: Owner) -> dict:
    """Назначает по Telegram ID; до первого входа статус «ожидает»."""
    if is_owner(body.telegram_id):
        raise HTTPException(409, "Владелец не назначается администратором")
    permissions = checked(body.permissions)
    expires = future(body.expires_at)
    row = await db.get(AdminAssignment, body.telegram_id, with_for_update=True)
    if row is not None and row.status != "revoked":
        raise HTTPException(409, "Этот Telegram ID уже назначен администратором")
    now = datetime.now(UTC)
    if row is None:
        row = AdminAssignment(telegram_id=body.telegram_id, revision=1)
        db.add(row)
    else:
        row.revision += 1
    row.status = "active"
    row.preset = body.preset
    row.note = body.note
    row.expires_at = expires
    row.appointed_at = now
    row.updated_at = now
    try:
        await db.flush()
    except IntegrityError as exc:  # параллельное назначение того же ID
        await db.rollback()
        raise HTTPException(
            409, "Этот Telegram ID уже назначен администратором"
        ) from exc
    await replace_grants(db, body.telegram_id, permissions)
    record(
        db,
        owner.telegram_id,
        "owner",
        "admin.appoint",
        f"admin/{body.telegram_id}",
        after={
            "permissions": permissions,
            "preset": body.preset,
            "expires_at": expires,
        },
    )
    await db.commit()
    return {"telegram_id": str(body.telegram_id), "revision": row.revision}


@router.get("/control/admins/{telegram_id}")
async def admin_profile(telegram_id: int, db: DB, _: Owner) -> dict:
    """Профиль администратора, права и история действий."""
    row = await db.get(AdminAssignment, telegram_id)
    if row is None:
        raise HTTPException(404, "Администратор не найден")
    user = await db.scalar(select(User).where(User.telegram_id == telegram_id))
    granted = await grants(db, telegram_id)
    actions = (
        await db.scalars(
            select(AuditRecord)
            .where(
                or_(
                    AuditRecord.actor == telegram_id,
                    AuditRecord.target == f"admin/{telegram_id}",
                )
            )
            .order_by(AuditRecord.id.desc())
            .limit(30)
        )
    ).all()
    result = card(row, user, len(granted), datetime.now(UTC))
    result["permissions"] = sorted(granted)
    result["history"] = [
        {
            "at": a.at,
            "action": a.action,
            "target": a.target,
            "result": a.result,
            "by_self": a.actor == telegram_id,
        }
        for a in actions
    ]
    return result


@router.put("/control/admins/{telegram_id}/permissions")
async def set_permissions(
    telegram_id: int, body: PermissionUpdate, db: DB, owner: Owner
) -> dict:
    """Заменяет права одной транзакцией; ревизия защищает от гонки правок."""
    permissions = checked(body.permissions)
    row = await locked(db, telegram_id)
    if row.status == "revoked":
        raise HTTPException(409, "Права отозваны. Назначьте администратора заново")
    if row.revision != body.revision:
        raise HTTPException(409, "Права изменены в другом окне. Обновите данные")
    before = await grants(db, telegram_id)
    await replace_grants(db, telegram_id, permissions)
    row.preset = body.preset
    row.revision += 1
    row.updated_at = datetime.now(UTC)
    record(
        db,
        owner.telegram_id,
        "owner",
        "admin.permissions",
        f"admin/{telegram_id}",
        before={"removed": before - permissions},
        after={"added": permissions - before, "preset": body.preset},
    )
    await db.commit()
    return {"revision": row.revision, "permissions": sorted(permissions)}


@router.put("/control/admins/{telegram_id}")
async def update_admin(
    telegram_id: int, body: StatusUpdate, db: DB, owner: Owner
) -> dict:
    """Приостановка, возобновление, срок и заметка."""
    row = await locked(db, telegram_id)
    if row.status == "revoked":
        raise HTTPException(409, "Права отозваны. Назначьте администратора заново")
    if row.revision != body.revision:
        raise HTTPException(409, "Данные изменены в другом окне. Обновите страницу")
    before = {"status": row.status, "expires_at": row.expires_at, "note": row.note}
    actions = []
    if body.status and body.status != row.status:
        row.status = body.status
        actions.append(
            "admin.suspend" if body.status == "suspended" else "admin.reactivate"
        )
    if body.clear_expiry and row.expires_at is not None:
        row.expires_at = None
        actions.append("admin.expiry")
    elif body.expires_at is not None:
        row.expires_at = future(body.expires_at)
        actions.append("admin.expiry")
    if body.note is not None and body.note != (row.note or ""):
        row.note = body.note or None
        actions.append("admin.note")
    if not actions:
        return {"revision": row.revision}
    row.revision += 1
    row.updated_at = datetime.now(UTC)
    after = {"status": row.status, "expires_at": row.expires_at, "note": row.note}
    for action in actions:
        record(
            db,
            owner.telegram_id,
            "owner",
            action,
            f"admin/{telegram_id}",
            before,
            after,
        )
    await db.commit()
    return {"revision": row.revision}


@router.delete("/control/admins/{telegram_id}", status_code=204)
async def revoke(telegram_id: int, db: DB, owner: Owner) -> Response:
    """Полный отзыв: права удаляются, запись остаётся для истории."""
    row = await locked(db, telegram_id)
    before = await grants(db, telegram_id)
    await replace_grants(db, telegram_id, set())
    row.status = "revoked"
    row.revision += 1
    row.updated_at = datetime.now(UTC)
    record(
        db,
        owner.telegram_id,
        "owner",
        "admin.revoke",
        f"admin/{telegram_id}",
        before={"permissions": before},
    )
    await db.commit()
    return Response(status_code=204)


async def preset_list(db: DB) -> list[dict]:
    """Встроенные и пользовательские наборы."""
    custom = (await db.scalars(select(Preset).order_by(Preset.name))).all()
    perms: dict[int, list[str]] = {}
    for preset_id, permission in (
        await db.execute(
            select(PresetPermission.preset_id, PresetPermission.permission)
        )
    ).all():
        perms.setdefault(preset_id, []).append(permission)
    return [
        {"key": k, "name": name, "permissions": sorted(p), "builtin": True}
        for k, (name, p) in PRESETS.items()
    ] + [
        {
            "key": f"custom:{p.id}",
            "name": p.name,
            "permissions": sorted(set(perms.get(p.id, [])) & ALL),
            "builtin": False,
        }
        for p in custom
    ]


async def preset_permissions(db: DB, key: str) -> set[str]:
    """Права набора по ключу."""
    for preset in await preset_list(db):
        if preset["key"] == key:
            return set(preset["permissions"])
    raise HTTPException(404, "Набор не найден")


@router.get("/control/presets")
async def presets(db: DB, _: Owner) -> list[dict]:
    """Список наборов."""
    return await preset_list(db)


async def save_preset(db: DB, preset: Preset, permissions: set[str]) -> None:
    """Сохраняет набор и его права."""
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "Набор с таким названием уже есть") from exc
    await db.execute(
        delete(PresetPermission).where(PresetPermission.preset_id == preset.id)
    )
    if permissions:
        await db.execute(
            insert(PresetPermission),
            [{"preset_id": preset.id, "permission": p} for p in sorted(permissions)],
        )


def builtin_name(name: str) -> None:
    """Запрещает имена встроенных наборов."""
    if name.casefold() in {n.casefold() for n, _ in PRESETS.values()} | {"custom"}:
        raise HTTPException(409, "Название занято встроенным набором")


@router.post("/control/presets", status_code=201)
async def create_preset(body: PresetBody, db: DB, owner: Owner) -> dict:
    """Создание и дублирование: копия приходит как новый набор."""
    permissions = checked(body.permissions)
    builtin_name(body.name)
    preset = Preset(name=body.name, updated_at=datetime.now(UTC))
    db.add(preset)
    await save_preset(db, preset, permissions)
    record(
        db,
        owner.telegram_id,
        "owner",
        "preset.create",
        f"preset/{body.name}",
        after={"permissions": permissions},
    )
    await db.commit()
    return {"key": f"custom:{preset.id}"}


@router.put("/control/presets/{preset_id}")
async def update_preset(preset_id: int, body: PresetBody, db: DB, owner: Owner) -> dict:
    """Меняет только шаблон: права назначенных администраторов не трогаются."""
    permissions = checked(body.permissions)
    builtin_name(body.name)
    preset = await db.get(Preset, preset_id, with_for_update=True)
    if preset is None:
        raise HTTPException(404, "Набор не найден")
    before = await preset_permissions(db, f"custom:{preset_id}")
    preset.name = body.name
    preset.updated_at = datetime.now(UTC)
    await save_preset(db, preset, permissions)
    record(
        db,
        owner.telegram_id,
        "owner",
        "preset.update",
        f"preset/{body.name}",
        before={"permissions": before},
        after={"permissions": permissions},
    )
    await db.commit()
    return {"key": f"custom:{preset_id}"}


@router.delete("/control/presets/{preset_id}", status_code=204)
async def delete_preset(preset_id: int, db: DB, owner: Owner) -> Response:
    """Удаляет набор; назначенные права не меняются."""
    preset = await db.get(Preset, preset_id)
    if preset is None:
        raise HTTPException(404, "Набор не найден")
    record(db, owner.telegram_id, "owner", "preset.delete", f"preset/{preset.name}")
    await db.delete(preset)
    await db.commit()
    return Response(status_code=204)


@router.post("/control/presets/apply")
async def apply_preset(body: ApplyPreset, db: DB, owner: Owner) -> dict:
    """Сначала показывает изменения (dry_run), применяет только явно."""
    target = await preset_permissions(db, body.preset)
    name = next(p["name"] for p in await preset_list(db) if p["key"] == body.preset)
    changes = []
    for telegram_id in dict.fromkeys(body.telegram_ids):
        row = await db.get(
            AdminAssignment, telegram_id, with_for_update=not body.dry_run
        )
        if row is None or row.status == "revoked":
            raise HTTPException(404, f"Администратор {telegram_id} не найден")
        before = await grants(db, telegram_id)
        changes.append(
            {
                "telegram_id": str(telegram_id),
                "add": sorted(target - before),
                "remove": sorted(before - target),
            }
        )
        if not body.dry_run:
            await replace_grants(db, telegram_id, target)
            row.preset = name
            row.revision += 1
            row.updated_at = datetime.now(UTC)
            record(
                db,
                owner.telegram_id,
                "owner",
                "preset.apply",
                f"admin/{telegram_id}",
                before={"removed": before - target},
                after={"added": target - before, "preset": name},
            )
    if body.dry_run:
        await db.rollback()
    else:
        await db.commit()
    return {"applied": not body.dry_run, "changes": changes}
