"""Сообщения об ошибках в материалах и входящие для администраторов."""

import unicodedata
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select, text

from interview_app.api.routes.control.deps import DB, allow
from interview_app.api.routes.identity import Identity
from interview_app.modules.control.access import Principal
from interview_app.modules.control.audit import record
from interview_app.modules.control.models import Feedback
from interview_app.modules.control.settings import load

router = APIRouter()
Category = Literal["question", "answer", "explanation", "code", "technical", "general"]
ID = r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$"
PER_HOUR = 10


def plain(value: str) -> str:
    """Обычный текст: без управляющих символов; HTML хранится как текст."""
    return "".join(
        ch for ch in value if ch in "\n\t" or unicodedata.category(ch)[0] != "C"
    ).strip()


class Report(BaseModel):
    """Сообщение пользователя."""

    model_config = ConfigDict(extra="forbid")
    category: Category
    body: str = Field(min_length=3, max_length=2000)
    question_id: str | None = Field(None, pattern=ID)
    lesson_id: str | None = Field(None, pattern=ID)

    @field_validator("body")
    @classmethod
    def clean_body(cls, value: str) -> str:
        """Удаляет управляющие символы."""
        value = plain(value)
        if len(value) < 3:
            raise ValueError("Опишите проблему подробнее")
        return value


class Triage(BaseModel):
    """Изменение обращения администратором."""

    model_config = ConfigDict(extra="forbid")
    status: Literal["new", "in_progress", "resolved", "dismissed"] | None = None
    admin_note: str | None = Field(None, max_length=2000)
    assign_to_me: bool | None = None


@router.post("/feedback", status_code=201)
async def report(body: Report, db: DB, identity: Identity) -> dict:
    """Не чаще 10 сообщений в час; работает и без доступа к обучению."""
    user = identity[0]
    if not (await load(db))["feedback_enabled"]:
        raise HTTPException(403, "Обратная связь временно отключена")
    recent = await db.scalar(
        select(func.count())
        .select_from(Feedback)
        .where(
            Feedback.user_id == user.id,
            Feedback.created_at > text("now() - interval '1 hour'"),
        )
    )
    if recent >= PER_HOUR:
        raise HTTPException(429, "Слишком много сообщений. Попробуйте через час")
    item = Feedback(
        user_id=user.id,
        category=body.category,
        body=body.body,
        question_id=body.question_id,
        lesson_id=body.lesson_id,
    )
    db.add(item)
    await db.commit()
    return {"id": item.id, "message": "Спасибо! Мы проверим и исправим."}


@router.get("/control/feedback")
async def inbox(
    db: DB,
    _: Annotated[Principal, allow("feedback.read")],
    status: Literal["", "new", "in_progress", "resolved", "dismissed"] = "new",
    category: Literal[
        "", "question", "answer", "explanation", "code", "technical", "general"
    ] = "",
    question: Annotated[str, Query(max_length=96)] = "",
    page: Annotated[int, Query(ge=1, le=1000)] = 1,
) -> dict:
    """Входящие с фильтрами; пользователь — только имя и ID."""
    rows = (
        (
            await db.execute(
                text("""
        SELECT f.*, u.telegram_id, u.username, u.first_name, u.last_name
        FROM control_feedback f LEFT JOIN users u ON u.id = f.user_id
        WHERE (:status = '' OR f.status = :status)
          AND (:category = '' OR f.category = :category)
          AND (:question = '' OR f.question_id = :question)
        ORDER BY f.created_at DESC LIMIT 31 OFFSET :offset"""),
                {
                    "status": status,
                    "category": category,
                    "question": question,
                    "offset": (page - 1) * 30,
                },
            )
        )
        .mappings()
        .all()
    )
    counts = dict(
        (
            await db.execute(
                text("SELECT status, count(*) FROM control_feedback GROUP BY status")
            )
        ).all()
    )
    return {
        "items": [
            {
                "id": r["id"],
                "category": r["category"],
                "body": r["body"],
                "question_id": r["question_id"],
                "lesson_id": r["lesson_id"],
                "status": r["status"],
                "assignee": str(r["assignee"]) if r["assignee"] else None,
                "admin_note": r["admin_note"],
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
                "user": None
                if r["telegram_id"] is None
                else {
                    "telegram_id": str(r["telegram_id"]),
                    "username": r["username"],
                    "first_name": r["first_name"],
                    "last_name": r["last_name"],
                },
            }
            for r in rows[:30]
        ],
        "more": len(rows) > 30,
        "counts": counts,
    }


@router.put("/control/feedback/{item_id}")
async def triage(
    item_id: int,
    body: Triage,
    db: DB,
    principal: Annotated[Principal, allow("feedback.read")],
) -> dict:
    """«Решено»/«отклонено» — feedback.resolve; остальное — feedback.manage."""
    closing = body.status in ("resolved", "dismissed")
    managing = (
        body.status in ("new", "in_progress")
        or body.admin_note is not None
        or body.assign_to_me is not None
    )
    if (closing and not principal.can("feedback.resolve")) or (
        managing and not principal.can("feedback.manage")
    ):
        raise HTTPException(403, "Недостаточно прав")
    item = await db.get(Feedback, item_id, with_for_update=True)
    if item is None:
        raise HTTPException(404, "Обращение не найдено")
    before = {"status": item.status, "assignee": item.assignee}
    if body.status:
        item.status = body.status
    if body.admin_note is not None:
        item.admin_note = plain(body.admin_note) or None
    if body.assign_to_me is not None:
        item.assignee = principal.telegram_id if body.assign_to_me else None
    item.updated_at = datetime.now(UTC)
    record(
        db,
        principal.telegram_id,
        principal.role,
        "feedback.update",
        f"feedback/{item_id}",
        before,
        {"status": item.status, "assignee": item.assignee},
    )
    await db.commit()
    return {"id": item.id, "status": item.status}
