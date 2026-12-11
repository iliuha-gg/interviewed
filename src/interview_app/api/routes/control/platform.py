"""Флаги функций, состояние системы, журнал аудита и настройки владельца.

Здесь нет и не будет выполнения команд, SQL, просмотра файлов и редактирования
секретов или переменных окружения: только реестры, описанные в коде.
"""

import platform as host
from datetime import UTC, datetime
from time import perf_counter
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert

from interview_app.api.routes.control.deps import DB, Current, Owner, allow
from interview_app.api.routes.health import migration_head
from interview_app.core import errors
from interview_app.core.config import get_settings
from interview_app.modules.control import flags
from interview_app.modules.control.access import Principal
from interview_app.modules.control.audit import record
from interview_app.modules.control.models import AuditRecord, Flag
from interview_app.modules.control.settings import SPECS, load, store, valid

router = APIRouter()
TelegramIds = list[Annotated[int, Field(ge=1, le=2**53 - 1)]]


@router.get("/features")
async def features(db: DB, principal: Current) -> dict[str, bool]:
    """Значения флагов для текущего пользователя."""
    return await flags.evaluate(db, principal)


@router.get("/control/features")
async def feature_list(
    db: DB, principal: Annotated[Principal, allow("features.read")]
) -> dict:
    """Реестр флагов с текущим состоянием."""
    rows = {f.key: f for f in await db.scalars(select(Flag))}
    items = []
    for key, spec in flags.REGISTRY.items():
        f = rows.get(key)
        items.append(
            {
                "key": key,
                "title": spec.title,
                "description": spec.description,
                "enabled": spec.default if f is None else f.enabled,
                "audience": "everyone" if f is None else f.audience,
                "users": [str(u) for u in (f.users if f else [])],
                "updated_at": f.updated_at if f else None,
                "updated_by": str(f.updated_by) if f and f.updated_by else None,
            }
        )
    return {"items": items, "can_manage": principal.can("features.manage")}


class FlagChange(BaseModel):
    """Новое состояние флага."""

    model_config = ConfigDict(extra="forbid")
    enabled: bool
    audience: Literal["everyone", "owner", "admins", "beta", "selected"] = "everyone"
    users: TelegramIds = Field(default_factory=list, max_length=500)


@router.put("/control/features/{key}")
async def feature_set(
    key: str,
    body: FlagChange,
    db: DB,
    principal: Annotated[Principal, allow("features.manage")],
) -> dict:
    """Только ключи реестра; изменение попадает в журнал."""
    if key not in flags.REGISTRY:
        raise HTTPException(404, "Неизвестная функция")
    old = await db.get(Flag, key, with_for_update=True)
    before = (
        None
        if old is None
        else {"enabled": old.enabled, "audience": old.audience, "users": old.users}
    )
    after = {
        "enabled": body.enabled,
        "audience": body.audience,
        "users": sorted(set(body.users)),
    }
    statement = insert(Flag).values(key=key, **after, updated_by=principal.telegram_id)
    await db.execute(
        statement.on_conflict_do_update(
            index_elements=[Flag.key],
            set_={
                **after,
                "updated_by": principal.telegram_id,
                "updated_at": func.now(),
            },
        )
    )
    record(
        db,
        principal.telegram_id,
        principal.role,
        "feature.update",
        f"feature/{key}",
        before,
        after,
    )
    await db.commit()
    return {"key": key, **after}


SIZES = text("""
SELECT relname AS name, greatest(reltuples, 0)::bigint AS rows
FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace
  AND relname = ANY(:tables)
ORDER BY relname
""")
TABLES = [
    "users",
    "quiz_attempts",
    "quiz_items",
    "lesson_progress",
    "control_audit",
    "control_feedback",
    "control_deliveries",
    "admin_audit",
]


@router.get("/control/system")
async def system(
    db: DB, principal: Annotated[Principal, allow("system.health.read")]
) -> dict:
    """Только реальные измерения; недоступное помечено как null с причиной."""
    started = perf_counter()
    await db.execute(text("SELECT 1"))
    ping = round((perf_counter() - started) * 1000, 2)
    info = (
        (
            await db.execute(
                text("""SELECT current_setting('server_version') AS version,
              pg_database_size(current_database()) AS size,
              (SELECT count(*) FROM pg_stat_activity
               WHERE datname = current_database()) AS connections,
              (SELECT version_num FROM alembic_version LIMIT 1) AS migration""")
            )
        )
        .mappings()
        .one()
    )
    queue = dict(
        (
            await db.execute(
                text("""SELECT status, count(*) FROM control_deliveries
                  WHERE status IN ('pending', 'sending') GROUP BY status""")
            )
        ).all()
    )
    settings = get_settings()
    head = migration_head()
    result: dict[str, Any] = {
        "measured_at": datetime.now(UTC),
        "database": {
            "ping_ms": ping,
            "version": info["version"],
            "size_bytes": info["size"],
            "connections": info["connections"],
            "migration": info["migration"],
            "migration_head": head,
            "tables": [
                dict(r)
                for r in (await db.execute(SIZES, {"tables": TABLES})).mappings()
            ],
        },
        "process": {
            "uptime_s": errors.uptime(),
            "python": host.python_version(),
            "environment": settings.env,
            "internal_errors": errors.TOTAL["count"],
        },
        "configuration": {
            "bot": settings.bot_token is not None,
            "webapp_url": settings.webapp_url is not None,
            "owner": settings.owner_telegram_id is not None,
            "bot_username": settings.bot_username is not None,
            "broadcast_worker": settings.broadcast_worker,
        },
        "queue": {
            "pending": queue.get("pending", 0),
            "sending": queue.get("sending", 0),
        },
        "unavailable": {
            "cpu_memory": "Не измеряется приложением: смотрите метрики хостинга.",
            "request_latency": "Нет сбора метрик запросов; см. docs/PERFORMANCE.md.",
        },
    }
    if principal.can("system.errors.read"):
        result["errors"] = list(errors.RECENT)
    return result


@router.get("/control/audit")
async def audit(
    db: DB,
    _: Annotated[Principal, allow("audit.read")],
    actor: Annotated[int | None, Query(ge=1, le=2**53 - 1)] = None,
    action: Annotated[str, Query(max_length=64, pattern=r"^[a-z_.]*$")] = "",
    target: Annotated[str, Query(max_length=160)] = "",
    result: Literal["", "ok", "denied", "failed"] = "",
    since: datetime | None = None,
    until: datetime | None = None,
    before: Annotated[int | None, Query(ge=1)] = None,
) -> dict:
    """Журнал с фильтрами; страницы по курсору id (новые сверху)."""
    conditions = []
    if actor is not None:
        conditions.append(AuditRecord.actor == actor)
    if action:
        conditions.append(AuditRecord.action.startswith(action, autoescape=True))
    if target:
        conditions.append(AuditRecord.target.startswith(target, autoescape=True))
    if result:
        conditions.append(AuditRecord.result == result)
    if since:
        conditions.append(AuditRecord.at >= since)
    if until:
        conditions.append(AuditRecord.at < until)
    if before:
        conditions.append(AuditRecord.id < before)
    rows = list(
        await db.scalars(
            select(AuditRecord)
            .where(*conditions)
            .order_by(AuditRecord.id.desc())
            .limit(51)
        )
    )
    return {
        "items": [
            {
                "id": r.id,
                "at": r.at,
                "actor": str(r.actor) if r.actor else None,
                "role": r.role,
                "action": r.action,
                "target": r.target,
                "before": r.before,
                "after": r.after,
                "result": r.result,
            }
            for r in rows[:50]
        ],
        "next": rows[49].id if len(rows) > 50 else None,
    }


@router.get("/control/settings")
async def settings_read(db: DB, _: Owner) -> dict:
    """Настройки продукта (только владелец)."""
    return await load(db)


class SettingChange(BaseModel):
    """Новое значение одной настройки."""

    model_config = ConfigDict(extra="forbid")
    value: Any


@router.put("/control/settings/{key}")
async def settings_write(
    key: str, body: SettingChange, db: DB, principal: Owner
) -> dict:
    """Только ключи реестра с проверкой значения."""
    if key not in SPECS:
        raise HTTPException(404, "Неизвестная настройка")
    if not valid(key, body.value):
        raise HTTPException(422, "Недопустимое значение")
    before = (await load(db))[key]
    await store(db, key, body.value, principal.telegram_id)
    record(
        db,
        principal.telegram_id,
        principal.role,
        "settings.update",
        f"settings/{key}",
        {"value": before},
        {"value": body.value},
    )
    await db.commit()
    return {"key": key, "value": body.value}
