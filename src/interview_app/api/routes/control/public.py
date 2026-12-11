"""Доступ глазами пользователя: состояние, заявка, приглашение."""

import re
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, text
from sqlalchemy.dialects.postgresql import insert

from interview_app.api.routes.control.broadcasts import notify_owner
from interview_app.api.routes.control.deps import DB
from interview_app.api.routes.identity import Identity
from interview_app.modules.control.audit import record
from interview_app.modules.control.models import Redemption, UserAccess
from interview_app.modules.control.policy import decide, detail

router = APIRouter()
CODE = re.compile(r"[A-Za-z0-9_-]{16,48}")


class AccessRequest(BaseModel):
    """Заявка на доступ с необязательным комментарием."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    note: str | None = Field(None, max_length=500)


class Redeem(BaseModel):
    """Код из ссылки-приглашения."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    code: str = Field(min_length=1, max_length=64)


@router.get("/access/me")
async def access_me(db: DB, identity: Identity) -> dict:
    """Текущее ограничение (или его отсутствие) для экрана доступа."""
    code, settings = await decide(db, identity[0])
    return {"allowed": code is None, **(detail(code, settings) if code else {})}


@router.post("/access/request")
async def request_access(body: AccessRequest, db: DB, identity: Identity) -> dict:
    """Повторная заявка идемпотентна; отклонённую или заблокированную не открывает."""
    code, settings = await decide(db, identity[0])
    if code not in ("request", "pending"):
        raise HTTPException(409, "Заявка сейчас не требуется")
    user = identity[0]
    statement = insert(UserAccess).values(
        user_id=user.id,
        state="requested",
        requested_at=datetime.now(UTC),
        request_note=body.note,
    )
    await db.execute(
        statement.on_conflict_do_update(
            index_elements=[UserAccess.user_id],
            set_={
                "state": "requested",
                "request_note": body.note,
                "requested_at": func.coalesce(UserAccess.requested_at, func.now()),
                "updated_at": func.now(),
            },
            where=UserAccess.state.in_(("none", "requested")),
        )
    )
    if code == "request":
        record(
            db, user.telegram_id, "user", "access.request", f"user/{user.telegram_id}"
        )
        if settings["notify_access_requests"]:
            name = " ".join(filter(None, (user.first_name, user.last_name)))
            await notify_owner(
                db,
                f"access-{user.id}",
                f"interviewed.: новая заявка на доступ — {name or 'без имени'}"
                f" (ID {user.telegram_id}). Откройте Gode Mode → Доступ.",
            )
    await db.commit()
    return {"access": "pending", "message": detail("pending", settings)["message"]}


@router.post("/access/redeem")
async def redeem(body: Redeem, db: DB, identity: Identity) -> dict:
    """Атомарный счётчик: параллельные погашения не превышают лимит."""
    user = identity[0]
    if not CODE.fullmatch(body.code):
        raise HTTPException(404, "Приглашение недействительно")
    invitation = (
        await db.execute(
            text("""
            UPDATE control_invitations SET uses = uses + 1
            WHERE code = :code AND revoked_at IS NULL
              AND (expires_at IS NULL OR expires_at > now())
              AND (max_uses IS NULL OR uses < max_uses)
            RETURNING id, grants_beta, access_days
            """),
            {"code": body.code},
        )
    ).one_or_none()
    if invitation is None:
        raise HTTPException(404, "Приглашение недействительно, истекло или исчерпано")
    used = await db.scalar(
        insert(Redemption)
        .values(invitation_id=invitation.id, user_id=user.id)
        .on_conflict_do_nothing()
        .returning(Redemption.user_id)
    )
    if used is None:  # уже погашено этим пользователем: счётчик не растёт
        await db.rollback()
        return {"redeemed": False, "message": "Приглашение уже использовано вами"}
    now = datetime.now(UTC)
    expires = (
        now + timedelta(days=invitation.access_days) if invitation.access_days else None
    )
    values = {"state": "approved", "decided_at": now, "expires_at": expires}
    statement = insert(UserAccess).values(
        user_id=user.id, beta=invitation.grants_beta, **values
    )
    applied = await db.scalar(
        statement.on_conflict_do_update(
            index_elements=[UserAccess.user_id],
            set_={
                **values,
                "beta": UserAccess.beta | invitation.grants_beta,
                "updated_at": now,
            },
            # Блокировку и явный отказ приглашение не снимает.
            where=UserAccess.state.notin_(("revoked", "rejected"))
            & ~UserAccess.blocked,
        ).returning(UserAccess.user_id)
    )
    if applied is None:
        await db.rollback()
        raise HTTPException(
            403, "Приглашение не может открыть доступ этой учётной записи"
        )
    record(
        db,
        user.telegram_id,
        "user",
        "invitation.redeem",
        f"invitation/{invitation.id}",
        after={"beta": invitation.grants_beta, "access_days": invitation.access_days},
    )
    await db.commit()
    return {"redeemed": True, "message": "Приглашение принято. Добро пожаловать!"}
