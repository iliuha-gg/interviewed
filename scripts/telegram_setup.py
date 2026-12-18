"""Настраивает бота через Bot API: команды, кнопку меню Mini App и webhook.

Токен читается только из APP_BOT_TOKEN и никогда не печатается. Зависимостей нет.

    export APP_BOT_TOKEN=... APP_WEBAPP_URL=https://example.org
    python scripts/telegram_setup.py [--dry-run | --info | --remove-webhook]

Webhook ставится на тот же origin: <origin><APP_API_PREFIX>/telegram/webhook.
"""

import argparse
import hmac
import json
import os
import sys
import urllib.error
import urllib.request
from urllib.parse import urlsplit

API = "https://api.telegram.org/bot{token}/{method}"
SHORT = "interviewed. Get ready. Get interviewed. Python Backend: 800 вопросов."
DESCRIPTION = (
    "interviewed. — подготовка к собеседованию Python Backend: уроки, "
    "800 вопросов, тренировки и экзамены. Get ready. Get interviewed."
)


def call(token: str, method: str, payload: dict | None = None) -> dict:
    """Вызывает метод Bot API; в ошибке нет URL с токеном."""
    request = urllib.request.Request(
        API.format(token=token, method=method),
        data=json.dumps(payload or {}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            reply = json.load(response)
    except urllib.error.HTTPError as error:
        reply = json.load(error)
    except urllib.error.URLError as error:
        sys.exit(f"{method}: нет связи с api.telegram.org ({error.reason})")
    if not reply.get("ok"):
        sys.exit(f"{method}: {reply.get('description', 'ошибка Bot API')}")
    return reply["result"]


def origin(url: str) -> str:
    """Схема и хост адреса Mini App: API обслуживается на том же origin."""
    parts = urlsplit(url)
    return parts.scheme + "://" + parts.netloc


def plan(webapp: str, prefix: str) -> list[tuple[str, dict]]:
    """Формирует открытый план настройки без токенов и ключей."""
    return [
        (
            "setMyCommands",
            {"commands": [{"command": "start", "description": "Открыть interviewed."}]},
        ),
        (
            "setChatMenuButton",
            {
                "menu_button": {
                    "type": "web_app",
                    "text": "interviewed.",
                    "web_app": {"url": webapp},
                }
            },
        ),
        (
            "setMyShortDescription",
            {"short_description": SHORT},
        ),
        ("setMyDescription", {"description": DESCRIPTION}),
        (
            "setWebhook",
            {
                "url": origin(webapp) + prefix + "/telegram/webhook",
                "secret_token": "***",
                "allowed_updates": ["message"],
                "drop_pending_updates": True,
            },
        ),
    ]


def main() -> None:
    """Разбирает аргументы и применяет или показывает настройку."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="только показать")
    group.add_argument("--info", action="store_true", help="состояние бота")
    group.add_argument("--remove-webhook", action="store_true")
    args = parser.parse_args()
    token = os.environ.get("APP_BOT_TOKEN", "").strip()
    webapp = os.environ.get("APP_WEBAPP_URL", "").strip()
    prefix = os.environ.get("APP_API_PREFIX", "/api/v1").rstrip("/")
    if not token:
        sys.exit("Задайте APP_BOT_TOKEN (выдаёт @BotFather)")
    if args.info:
        me = call(token, "getMe")
        hook = call(token, "getWebhookInfo")
        hook.pop("ip_address", None)
        print(json.dumps({"bot": "@" + me["username"], "webhook": hook}, indent=2))
        return
    if args.remove_webhook:
        call(token, "deleteWebhook", {"drop_pending_updates": True})
        print("Webhook удалён")
        return
    if not webapp.startswith("https://"):
        sys.exit("Задайте APP_WEBAPP_URL c https:// — Telegram не открывает HTTP")
    for method, payload in plan(webapp, prefix):
        if args.dry_run:
            print(method, json.dumps(payload, ensure_ascii=False))
            continue
        if method == "setWebhook":
            # Совпадает с Settings.webhook_secret. Секрет нужен только при отправке.
            secret = hmac.new(
                token.encode(), b"interview-webhook", "sha256"
            ).hexdigest()
            call(token, method, {**payload, "secret_token": secret})
        else:
            call(token, method, payload)
        print(method, "— готово")


if __name__ == "__main__":
    main()
