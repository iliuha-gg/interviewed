"""Пользователи, центр доступа и приглашения."""

import csv
import io
import secrets
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert

from interview_app.api.routes.control.deps import DB, Owner, allow, any_of
from interview_app.core.config import get_settings
from interview_app.modules.control.access import Principal, is_owner
from interview_app.modules.control.audit import record
from interview_app.modules.control.models import (
    AdminAssignment,
    AuditRecord,
    Invitation,
    UserAccess,
    UserNote,
)
from interview_app.modules.control.settings import load, store
from interview_app.modules.identity.models import User

router = APIRouter()
PAGE = 30


class Strict(BaseModel):
    """Лишние поля отклоняются."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


Action = Literal[
    "approve", "reject", "revoke", "beta_on", "beta_off", "block", "unblock"
]
NEEDS: dict[str, str] = {
    "approve": "users.access.grant",
    "reject": "users.access.grant",
    "beta_on": "users.access.grant",
    "revoke": "users.access.revoke",
    "beta_off": "users.access.revoke",
    "block": "users.block",
    "unblock": "users.unblock",
}


class AccessChange(Strict):
    """Решение о доступе; срок — только для одобрения."""

    action: Action
    expires_at: datetime | None = None


class NoteBody(Strict):
    """Служебная заметка."""

    body: str = Field(min_length=1, max_length=2000)


class Policy(Strict):
    """Глобальная политика — только владелец."""

    access_mode: Literal["public", "invite", "approval"] | None = None
    registration_open: bool | None = None


class Maintenance(Strict):
    """Режим обслуживания — владелец или право system.maintenance.manage."""

    maintenance: bool
    maintenance_message: str | None = Field(None, min_length=1, max_length=500)


class NewInvitation(Strict):
    """Параметры приглашения. Права администратора выдать нельзя."""

    label: str | None = Field(None, max_length=120)
    max_uses: int | None = Field(None, ge=1, le=10000)
    expires_in_days: int | None = Field(None, ge=1, le=365)
    grants_beta: bool = False
    access_days: int | None = Field(None, ge=1, le=3650)


def like(q: str) -> str:
    """Шаблон ILIKE с экранированием."""
    return "%" + q.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"


USERS = """
WITH base AS (
  SELECT u.id, u.telegram_id, u.username, u.first_name, u.last_name, u.photo_url,
    u.created_at, u.last_login_at, u.is_active,
    coalesce(a.state, 'none') AS state, coalesce(a.beta, false) AS beta,
    a.expires_at AS access_expires_at, a.requested_at,
    greatest(u.last_login_at,
      (SELECT max(started_at) FROM quiz_attempts q WHERE q.user_id = u.id),
      (SELECT max(last_opened_at) FROM lesson_progress p WHERE p.user_id = u.id))
      AS last_seen,
    (SELECT count(*) FROM quiz_attempts q WHERE q.user_id = u.id
       AND q.status = 'completed') AS attempts,
    (SELECT count(DISTINCT lesson_id) FROM lesson_completions c
       WHERE c.user_id = u.id) AS lessons,
    (m.telegram_id IS NOT NULL) AS is_admin
  FROM users u
  LEFT JOIN control_user_access a ON a.user_id = u.id
  LEFT JOIN control_admins m ON m.telegram_id = u.telegram_id AND m.status <> 'revoked'
  WHERE (:q = '' OR u.username ILIKE :like OR u.first_name ILIKE :like
         OR u.last_name ILIKE :like OR u.telegram_id::text = :q)
    AND (CAST(:reg_from AS date) IS NULL OR u.created_at >= CAST(:reg_from AS date))
    AND (CAST(:reg_to AS date) IS NULL
         OR u.created_at < CAST(:reg_to AS date) + 1)
)
SELECT * FROM base
WHERE (:access = '' OR (:access = 'blocked' AND NOT is_active)
       OR (:access = 'beta' AND beta)
       OR (:access NOT IN ('blocked', 'beta') AND state = :access AND is_active))
  AND (:active = 0 OR last_seen >= now() - make_interval(days => :active))
  AND (:inactive = 0 OR last_seen < now() - make_interval(days => :inactive))
  AND (:engaged = '' OR (:engaged = 'none' AND attempts = 0 AND lessons = 0)
       OR (:engaged = 'learning' AND (attempts > 0 OR lessons > 0)))
"""
SORTS = {
    "created": "created_at",
    "seen": "last_seen",
    "attempts": "attempts",
    "lessons": "lessons",
    "name": "lower(coalesce(first_name, username, ''))",
}


def person(row: Any) -> dict:
    """Строка списка; Telegram ID строкой, чтобы JS не терял точность."""
    owner = is_owner(row.telegram_id)
    return {
        "telegram_id": str(row.telegram_id),
        "username": row.username,
        "first_name": row.first_name,
        "last_name": row.last_name,
        "photo_url": row.photo_url,
        "created_at": row.created_at,
        "last_seen": row.last_seen,
        "access": "blocked" if not row.is_active else row.state,
        "beta": row.beta,
        "access_expires_at": row.access_expires_at,
        "attempts": row.attempts,
        "lessons": row.lessons,
        "role": "owner" if owner else "admin" if row.is_admin else "user",
    }


def filters(
    q: str,
    access: str,
    reg_from: date | None,
    reg_to: date | None,
    active: int,
    inactive: int,
    engaged: str,
) -> dict:
    """Параметры выборки пользователей."""
    q = q.strip()[:64]
    return {
        "q": q,
        "like": like(q),
        "access": access,
        "reg_from": reg_from,
        "reg_to": reg_to,
        "active": active,
        "inactive": inactive,
        "engaged": engaged,
    }


Days = Annotated[int, Query(ge=0, le=3650)]
AccessFilter = Literal[
    "", "none", "approved", "requested", "rejected", "revoked", "blocked", "beta"
]


@router.get("/control/users")
async def users(
    db: DB,
    _: Annotated[Principal, allow("users.read")],
    q: str = "",
    access: AccessFilter = "",
    registered_from: date | None = None,
    registered_to: date | None = None,
    active_days: Days = 0,
    inactive_days: Days = 0,
    engaged: Literal["", "none", "learning"] = "",
    sort: Literal["created", "seen", "attempts", "lessons", "name"] = "created",
    order: Literal["asc", "desc"] = "desc",
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
) -> dict:
    """Поиск, фильтры, сортировка и постраничный вывод на сервере."""
    params = filters(
        q, access, registered_from, registered_to, active_days, inactive_days, engaged
    )
    direction = "ASC" if order == "asc" else "DESC"
    sql = (
        USERS
        + f" ORDER BY {SORTS[sort]} {direction} NULLS LAST, telegram_id"
        + " LIMIT :limit OFFSET :offset"
    )
    rows = (
        await db.execute(
            text(sql), {**params, "limit": PAGE + 1, "offset": (page - 1) * PAGE}
        )
    ).all()
    return {"items": [person(r) for r in rows[:PAGE]], "more": len(rows) > PAGE}


async def target(db: DB, telegram_id: int) -> User:
    """Пользователь по Telegram ID."""
    user = await db.scalar(select(User).where(User.telegram_id == telegram_id))
    if user is None:
        raise HTTPException(404, "Пользователь не найден")
    return user


async def protected(db: DB, principal: Principal, telegram_id: int) -> None:
    """Владельца не меняет никто; администраторов — только владелец."""
    if is_owner(telegram_id):
        raise HTTPException(403, "Учётная запись владельца защищена")
    if principal.role == "owner":
        return
    admin = await db.get(AdminAssignment, telegram_id)
    if admin is not None and admin.status != "revoked":
        raise HTTPException(403, "Учётную запись администратора меняет только владелец")


@router.get("/control/users/export")
async def export(
    db: DB, principal: Annotated[Principal, allow("users.export")]
) -> Response:
    """CSV без токенов и сессий; защита от формул в таблицах."""
    rows = (
        await db.execute(
            text(USERS + " ORDER BY created_at"),
            filters("", "", None, None, 0, 0, ""),
        )
    ).all()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            "telegram_id",
            "username",
            "first_name",
            "last_name",
            "registered",
            "last_seen",
            "access",
            "beta",
            "completed_attempts",
            "lessons",
        ]
    )

    def safe(value: object) -> str:
        text_value = "" if value is None else str(value)
        return "'" + text_value if text_value[:1] in "=+-@\t\r" else text_value

    for r in rows:
        p = person(r)
        writer.writerow(
            [
                safe(v)
                for v in (
                    p["telegram_id"],
                    p["username"],
                    p["first_name"],
                    p["last_name"],
                    p["created_at"],
                    p["last_seen"],
                    p["access"],
                    p["beta"],
                    p["attempts"],
                    p["lessons"],
                )
            ]
        )
    record(
        db,
        principal.telegram_id,
        principal.role,
        "users.export",
        "users",
        after={"rows": len(rows)},
    )
    await db.commit()
    return Response(
        out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="interviewed-users.csv"',
            "Cache-Control": "no-store",
        },
    )


STATS = text("""
SELECT
  (SELECT count(DISTINCT lesson_id) FROM lesson_completions WHERE user_id = :u)
    AS lessons_completed,
  (SELECT count(*) FROM lesson_progress WHERE user_id = :u) AS lessons_opened,
  (SELECT count(*) FROM quiz_attempts WHERE user_id = :u AND mode = 'practice')
    AS practice,
  (SELECT count(*) FROM quiz_attempts WHERE user_id = :u AND mode = 'exam') AS exams,
  (SELECT round(avg(s), 1) FROM (
     SELECT 100.0 * count(*) FILTER (WHERE i.correct) / nullif(a.total, 0) AS s
     FROM quiz_attempts a JOIN quiz_items i ON i.attempt_id = a.id
     WHERE a.user_id = :u AND a.status = 'completed' AND a.mode = 'practice'
     GROUP BY a.id) t) AS practice_score,
  (SELECT round(avg(s), 1) FROM (
     SELECT 100.0 * count(*) FILTER (WHERE i.correct) / nullif(a.total, 0) AS s
     FROM quiz_attempts a JOIN quiz_items i ON i.attempt_id = a.id
     WHERE a.user_id = :u AND a.status = 'completed' AND a.mode = 'exam'
     GROUP BY a.id) t) AS exam_score
""")
SUBJECTS = text("""
SELECT s.title, count(*) AS answered,
  round(100.0 * count(*) FILTER (WHERE i.correct) / count(*), 1) AS accuracy
FROM quiz_items i JOIN quiz_attempts a ON a.id = i.attempt_id
JOIN subjects s ON s.id = i.subject_id
WHERE a.user_id = :u AND i.confirmed_at IS NOT NULL
  AND (a.mode = 'practice' OR a.status = 'completed')
GROUP BY s.id, s.title ORDER BY answered DESC
""")


@router.get("/control/users/{telegram_id}")
async def user_detail(
    telegram_id: int, db: DB, principal: Annotated[Principal, allow("users.read")]
) -> dict:
    """Профиль, доступ, прогресс; заметки — только с users.notes.read."""
    user = await target(db, telegram_id)
    row = (
        await db.execute(
            text(USERS + " AND telegram_id = :tid"),
            {**filters("", "", None, None, 0, 0, ""), "tid": telegram_id},
        )
    ).one()
    stats = (await db.execute(STATS, {"u": user.id})).mappings().one()
    subjects = (await db.execute(SUBJECTS, {"u": user.id})).mappings().all()
    history = (
        await db.scalars(
            select(AuditRecord)
            .where(AuditRecord.target == f"user/{telegram_id}")
            .order_by(AuditRecord.id.desc())
            .limit(30)
        )
    ).all()
    notes = None
    if principal.can("users.notes.read"):
        notes = [
            {"id": n.id, "author": str(n.author), "body": n.body, "at": n.created_at}
            for n in await db.scalars(
                select(UserNote)
                .where(UserNote.telegram_id == telegram_id)
                .order_by(UserNote.id.desc())
                .limit(50)
            )
        ]
    return {
        **person(row),
        "language_code": user.language_code,
        "request_note": (
            await db.get(UserAccess, user.id) or UserAccess()
        ).request_note,
        "stats": dict(stats),
        "subjects": [dict(s) for s in subjects],
        "history": [
            {
                "at": h.at,
                "action": h.action,
                "actor": str(h.actor) if h.actor else None,
                "role": h.role,
                "before": h.before,
                "after": h.after,
            }
            for h in history
        ],
        "notes": notes,
    }


def snapshot(access: UserAccess | None, user: User) -> dict:
    """Состояние доступа для аудита."""
    return {
        "state": access.state if access else "none",
        "beta": bool(access and access.beta),
        "blocked": not user.is_active,
        "expires_at": access.expires_at if access else None,
    }


@router.post("/control/users/{telegram_id}/access")
async def change_access(
    telegram_id: int,
    body: AccessChange,
    db: DB,
    principal: Annotated[Principal, any_of(*sorted(set(NEEDS.values())))],
) -> dict:
    """Каждое действие требует своего права; прогресс не трогается."""
    if not principal.can(NEEDS[body.action]):
        raise HTTPException(403, "Недостаточно прав")
    await protected(db, principal, telegram_id)
    user = await target(db, telegram_id)
    await db.execute(
        insert(UserAccess).values(user_id=user.id).on_conflict_do_nothing()
    )
    access = await db.get(
        UserAccess, user.id, with_for_update=True, populate_existing=True
    )
    assert access is not None
    before = snapshot(access, user)
    now = datetime.now(UTC)
    match body.action:
        case "approve":
            if body.expires_at is not None and (
                body.expires_at.tzinfo is None or body.expires_at <= now
            ):
                raise HTTPException(422, "Срок доступа должен быть в будущем")
            access.state, access.expires_at = "approved", body.expires_at
        case "reject":
            access.state = "rejected"
        case "revoke":
            access.state, access.expires_at = "revoked", None
        case "beta_on" | "beta_off":
            access.beta = body.action == "beta_on"
        case "block" | "unblock":
            blocked = body.action == "block"
            access.blocked = blocked
            await db.execute(
                update(User).where(User.id == user.id).values(is_active=not blocked)
            )
            user.is_active = not blocked
    if body.action in ("approve", "reject", "revoke"):
        access.decided_at, access.decided_by = now, principal.telegram_id
    access.updated_at = now
    after = snapshot(access, user)
    record(
        db,
        principal.telegram_id,
        principal.role,
        f"user.{body.action}",
        f"user/{telegram_id}",
        before,
        after,
    )
    await db.commit()
    return after


@router.post("/control/users/{telegram_id}/notes", status_code=201)
async def add_note(
    telegram_id: int,
    body: NoteBody,
    db: DB,
    principal: Annotated[Principal, allow("users.notes.write")],
) -> dict:
    """Заметка видна только тем, у кого есть users.notes.read."""
    if is_owner(telegram_id) and principal.role != "owner":
        raise HTTPException(403, "Учётная запись владельца защищена")
    await target(db, telegram_id)
    note = UserNote(
        telegram_id=telegram_id, author=principal.telegram_id, body=body.body
    )
    db.add(note)
    record(
        db, principal.telegram_id, principal.role, "user.note", f"user/{telegram_id}"
    )
    await db.commit()
    return {"id": note.id}


ACCESS_VIEW = ("users.access.grant", "users.access.revoke", "system.maintenance.manage")


@router.get("/control/access")
async def access_center(
    db: DB, principal: Annotated[Principal, any_of(*ACCESS_VIEW)]
) -> dict:
    """Режим доступа, обслуживание и заявки."""
    settings = await load(db)
    counts = (
        await db.execute(
            text(
                "SELECT count(*) FILTER (WHERE state='requested') AS pending,"
                " count(*) FILTER (WHERE state='approved') AS approved,"
                " count(*) FILTER (WHERE beta) AS beta FROM control_user_access"
            )
        )
    ).one()
    return {
        "access_mode": settings["access_mode"],
        "registration_open": settings["registration_open"],
        "maintenance": settings["maintenance"],
        "maintenance_message": settings["maintenance_message"],
        "pending": counts.pending,
        "approved": counts.approved,
        "beta": counts.beta,
        "can_policy": principal.role == "owner",
        "can_maintenance": principal.can("system.maintenance.manage"),
    }


@router.get("/control/access/requests")
async def requests(
    db: DB, _: Annotated[Principal, allow("users.access.grant")], page: int = 1
) -> dict:
    """Заявки по времени подачи."""
    rows = (
        await db.execute(
            text(
                USERS + " ORDER BY requested_at NULLS LAST LIMIT :limit OFFSET :offset"
            ),
            {
                **filters("", "requested", None, None, 0, 0, ""),
                "limit": PAGE + 1,
                "offset": (max(page, 1) - 1) * PAGE,
            },
        )
    ).all()
    notes = {
        a.user_id: a.request_note
        for a in await db.scalars(
            select(UserAccess).where(UserAccess.user_id.in_([r.id for r in rows]))
        )
    }
    return {
        "items": [
            {**person(r), "requested_at": r.requested_at, "note": notes.get(r.id)}
            for r in rows[:PAGE]
        ],
        "more": len(rows) > PAGE,
    }


@router.put("/control/access/policy")
async def set_policy(body: Policy, db: DB, owner: Owner) -> dict:
    """Владелец всегда проходит проверку доступа, поэтому заблокировать себя нельзя."""
    settings = await load(db)
    changes = body.model_dump(exclude_none=True)
    for key, value in changes.items():
        await store(db, key, value, owner.telegram_id)
    if changes:
        record(
            db,
            owner.telegram_id,
            "owner",
            "access.policy",
            "settings/access",
            {k: settings[k] for k in changes},
            changes,
        )
    await db.commit()
    return {**settings, **changes}


@router.put("/control/access/maintenance")
async def set_maintenance(
    body: Maintenance,
    db: DB,
    principal: Annotated[Principal, allow("system.maintenance.manage")],
) -> dict:
    """Обслуживание закрывает обучение всем, кроме владельца и администраторов."""
    settings = await load(db)
    changes: dict[str, Any] = {"maintenance": body.maintenance}
    if body.maintenance_message:
        changes["maintenance_message"] = body.maintenance_message
    for key, value in changes.items():
        await store(db, key, value, principal.telegram_id)
    record(
        db,
        principal.telegram_id,
        principal.role,
        "access.maintenance",
        "settings/maintenance",
        {k: settings[k] for k in changes},
        changes,
    )
    await db.commit()
    return {**settings, **changes}


def link(code: str) -> str | None:
    """Ссылка t.me через /start: webhook передаст параметр в Mini App."""
    bot = get_settings().bot_username
    return f"https://t.me/{bot}?start=invite_{code}" if bot else None


def invitation_view(i: Invitation, now: datetime) -> dict:
    """Карточка приглашения со статусом."""
    status = (
        "revoked"
        if i.revoked_at
        else "expired"
        if i.expires_at and i.expires_at <= now
        else "exhausted"
        if i.max_uses is not None and i.uses >= i.max_uses
        else "active"
    )
    return {
        "id": i.id,
        "label": i.label,
        "code": i.code,
        "link": link(i.code),
        "start_param": f"invite_{i.code}",
        "created_by": str(i.created_by),
        "created_at": i.created_at,
        "expires_at": i.expires_at,
        "max_uses": i.max_uses,
        "uses": i.uses,
        "remaining": None if i.max_uses is None else max(i.max_uses - i.uses, 0),
        "grants_beta": i.grants_beta,
        "access_days": i.access_days,
        "status": status,
    }


@router.get("/control/invitations")
async def invitations(
    db: DB, _: Annotated[Principal, allow("invitations.read")], page: int = 1
) -> dict:
    """Приглашения, новые сверху."""
    rows = (
        await db.scalars(
            select(Invitation)
            .order_by(Invitation.id.desc())
            .limit(PAGE + 1)
            .offset((max(page, 1) - 1) * PAGE)
        )
    ).all()
    now = datetime.now(UTC)
    settings = await load(db)
    return {
        "items": [invitation_view(i, now) for i in rows[:PAGE]],
        "more": len(rows) > PAGE,
        "defaults": {
            "expires_in_days": settings["invite_default_days"] or None,
            "max_uses": settings["invite_default_uses"] or None,
        },
        "bot_configured": get_settings().bot_username is not None,
    }


@router.post("/control/invitations", status_code=201)
async def create_invitation(
    body: NewInvitation,
    db: DB,
    principal: Annotated[Principal, allow("invitations.create")],
) -> dict:
    """Код — 144 бита случайности; в журнал не попадает."""
    now = datetime.now(UTC)
    invitation = Invitation(
        code=secrets.token_urlsafe(18),
        label=body.label,
        created_by=principal.telegram_id,
        created_at=now,
        expires_at=now + timedelta(days=body.expires_in_days)
        if body.expires_in_days
        else None,
        max_uses=body.max_uses,
        uses=0,
        grants_beta=body.grants_beta,
        access_days=body.access_days,
    )
    db.add(invitation)
    await db.flush()
    record(
        db,
        principal.telegram_id,
        principal.role,
        "invitation.create",
        f"invitation/{invitation.id}",
        after=body.model_dump(),
    )
    await db.commit()
    return invitation_view(invitation, now)


@router.delete("/control/invitations/{invitation_id}", status_code=204)
async def revoke_invitation(
    invitation_id: int,
    db: DB,
    principal: Annotated[Principal, allow("invitations.revoke")],
) -> Response:
    """Отзыв не отменяет уже выданный доступ."""
    invitation = await db.get(Invitation, invitation_id, with_for_update=True)
    if invitation is None:
        raise HTTPException(404, "Приглашение не найдено")
    if invitation.revoked_at is None:
        invitation.revoked_at = datetime.now(UTC)
        record(
            db,
            principal.telegram_id,
            principal.role,
            "invitation.revoke",
            f"invitation/{invitation_id}",
        )
        await db.commit()
    return Response(status_code=204)
