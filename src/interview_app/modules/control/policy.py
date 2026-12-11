"""Решение о доступе к обучению. Прогресс никогда не удаляется."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.modules.control.access import is_owner, resolve
from interview_app.modules.control.settings import SPECS, valid
from interview_app.modules.identity.models import User

MESSAGES = {
    "blocked": "Доступ к interviewed. заблокирован. Если это ошибка, напишите боту.",
    "denied": "Доступ закрыт. Если вы считаете это ошибкой, напишите боту.",
    "expired": "Срок доступа истёк. Попросите новое приглашение.",
    "invite_required": "Сейчас вход только по приглашению.",
    "request": "Доступ выдаётся по заявке. Отправьте её — мы ответим в боте.",
    "pending": "Заявка на рассмотрении. Мы сообщим, когда доступ откроется.",
    "registration_closed": "Регистрация новых пользователей временно закрыта.",
}
QUERY = text("""
    SELECT (SELECT coalesce(jsonb_object_agg(key, value), '{}') FROM control_settings)
             AS settings,
           a.state, a.blocked, a.expires_at
    FROM (SELECT 1) one
    LEFT JOIN control_user_access a ON a.user_id = :user
""")


def settings_from(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Значения из БД поверх умолчаний; неверные игнорируются."""
    values = {k: s.default for k, s in SPECS.items()}
    for key, value in (raw or {}).items():
        if key in SPECS and valid(key, value):
            values[key] = value
    return values


def reason(settings: dict[str, Any], row: Any, now: datetime) -> str | None:
    """Код ограничения или None, если доступ есть."""
    if settings["maintenance"]:
        return "maintenance"
    state = row.state if row is not None else None
    if row is not None and row.blocked:
        return "blocked"
    if state in ("revoked", "rejected"):
        return "denied"
    if state == "approved" and row.expires_at is not None and row.expires_at <= now:
        return "expired"
    mode = settings["access_mode"]
    if mode == "public" or state == "approved":
        return None
    if mode == "invite":
        return "invite_required"
    return "pending" if state == "requested" else "request"


async def decide(db: AsyncSession, user: User) -> tuple[str | None, dict[str, Any]]:
    """Один запрос к БД; владелец и действующие администраторы проходят всегда."""
    if is_owner(user.telegram_id):
        return None, {}
    row = (await db.execute(QUERY, {"user": user.id})).one()
    settings = settings_from(row.settings)
    code = reason(settings, row if row.state is not None else None, datetime.now(UTC))
    if code is None:
        return None, settings
    if code != "blocked" and (await resolve(db, user)).role != "user":
        return None, settings
    return code, settings


def detail(code: str, settings: dict[str, Any]) -> dict[str, str]:
    """Тело ответа 403 для экрана ограниченного доступа."""
    message = (
        settings.get("maintenance_message") or SPECS["maintenance_message"].default
        if code == "maintenance"
        else MESSAGES[code]
    )
    return {"access": code, "message": message}
