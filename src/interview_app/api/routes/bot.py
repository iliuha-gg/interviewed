"""Webhook бота: ответ на /start кнопкой Mini App без отдельного процесса."""

import hmac
import re
from typing import Annotated, Any
from urllib.parse import urlencode

from fastapi import APIRouter, Header, HTTPException

from interview_app.core.config import get_settings

router = APIRouter(tags=["telegram"])
PAYLOAD = re.compile(r"[A-Za-z0-9_-]{1,64}")
WELCOME = (
    "interviewed. — Get ready. Get interviewed.\n\n"
    "Подготовка к собеседованию Python Backend: 800 вопросов, уроки, "
    "тренировки и экзамены. Прогресс сохраняется между устройствами."
)
BUTTON = "Открыть interviewed."


def start_reply(chat_id: int, text: str, webapp_url: str) -> dict[str, Any]:
    """Строит ответ webhook на /start; параметр ссылки передаётся в Mini App."""
    payload = text.partition(" ")[2].strip()
    url = webapp_url
    if PAYLOAD.fullmatch(payload):
        url += ("&" if "?" in url else "?") + urlencode({"startapp": payload})
    return {
        "method": "sendMessage",
        "chat_id": chat_id,
        "text": WELCOME,
        "reply_markup": {
            "inline_keyboard": [[{"text": BUTTON, "web_app": {"url": url}}]]
        },
    }


@router.post("/telegram/webhook")
async def webhook(
    update: dict[str, Any],
    secret: Annotated[
        str | None, Header(alias="X-Telegram-Bot-Api-Secret-Token")
    ] = None,
) -> dict[str, Any]:
    """Принимает обновления только с секретом, заданным при setWebhook."""
    settings = get_settings()
    expected = settings.webhook_secret
    if not expected or not settings.webapp_url:
        raise HTTPException(404, "Бот не настроен")
    if not secret or not hmac.compare_digest(secret, expected):
        raise HTTPException(401, "Неверный секрет webhook")
    message = update.get("message") or {}
    chat = message.get("chat") or {}
    text = message.get("text")
    if (
        chat.get("type") == "private"
        and isinstance(chat.get("id"), int)
        and isinstance(text, str)
        and (text == "/start" or text.startswith("/start "))
    ):
        return start_reply(chat["id"], text, settings.webapp_url)
    return {}
