"""Webhook бота: секрет заголовка, ответ на /start и выключенное состояние."""

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from interview_app.core.config import Settings, get_settings
from interview_app.main import create_app

URL = "/api/v1/telegram/webhook"
WEBAPP = "https://mini.example.org/"


@pytest.fixture
async def client(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[AsyncClient]:
    monkeypatch.setenv("APP_BOT_TOKEN", "123456:test-token")
    monkeypatch.setenv("APP_WEBAPP_URL", WEBAPP)
    get_settings.cache_clear()
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://test"
    ) as http:
        yield http
    get_settings.cache_clear()


def start(text: str, chat_type: str = "private") -> dict:
    return {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "chat": {"id": 77, "type": chat_type},
            "text": text,
        },
    }


def secret() -> dict[str, str]:
    return {"X-Telegram-Bot-Api-Secret-Token": get_settings().webhook_secret or ""}


async def test_start_replies_with_mini_app_button(client: AsyncClient) -> None:
    reply = (await client.post(URL, json=start("/start"), headers=secret())).json()
    button = reply["reply_markup"]["inline_keyboard"][0][0]
    assert (reply["method"], reply["chat_id"]) == ("sendMessage", 77)
    assert button["web_app"]["url"] == WEBAPP
    deep = (
        await client.post(URL, json=start("/start lesson_py-types"), headers=secret())
    ).json()
    url = deep["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"]
    assert url == WEBAPP + "?startapp=lesson_py-types"
    odd = (
        await client.post(URL, json=start("/start <script>"), headers=secret())
    ).json()
    assert odd["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"] == WEBAPP


async def test_other_updates_are_acknowledged_silently(client: AsyncClient) -> None:
    for update in (start("привет"), start("/start", "group"), {"update_id": 2}):
        reply = await client.post(URL, json=update, headers=secret())
        assert (reply.status_code, reply.json()) == (200, {})


async def test_wrong_secret_is_rejected(client: AsyncClient) -> None:
    for headers in ({}, {"X-Telegram-Bot-Api-Secret-Token": "guess"}):
        reply = await client.post(URL, json=start("/start"), headers=headers)
        assert reply.status_code == 401
        assert "123456" not in reply.text


async def test_webhook_disabled_without_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("APP_BOT_TOKEN", raising=False)
    monkeypatch.delenv("APP_WEBAPP_URL", raising=False)
    get_settings.cache_clear()
    try:
        async with AsyncClient(
            transport=ASGITransport(app=create_app()), base_url="http://test"
        ) as http:
            assert (await http.post(URL, json=start("/start"))).status_code == 404
    finally:
        get_settings.cache_clear()


def test_webapp_url_must_be_https() -> None:
    with pytest.raises(ValueError):
        Settings(_env_file=None, webapp_url="http://mini.example.org")
    assert Settings(_env_file=None, bot_token=None).webhook_secret is None


def test_setup_preview_never_prints_credentials(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """План настройки не содержит токена и производного секрета webhook."""
    import runpy
    from pathlib import Path

    token = "123456:preview-only"
    monkeypatch.setenv("APP_BOT_TOKEN", token)
    monkeypatch.setenv("APP_WEBAPP_URL", WEBAPP)
    monkeypatch.setattr("sys.argv", ["telegram_setup.py", "--dry-run"])
    script = Path(__file__).resolve().parents[2] / "scripts/telegram_setup.py"
    runpy.run_path(str(script), run_name="__main__")
    output = capsys.readouterr()
    secret = Settings(_env_file=None).webhook_secret
    assert secret and secret not in output.out + output.err
    assert token not in output.out + output.err
    assert '"secret_token": "***"' in output.out


def test_setup_sends_secret_only_to_webhook(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Секрет отправляется только при установке webhook и совпадает с серверным."""
    import runpy
    from pathlib import Path

    token = "123456:setup-only"
    monkeypatch.setenv("APP_BOT_TOKEN", token)
    monkeypatch.setenv("APP_WEBAPP_URL", WEBAPP)
    monkeypatch.setattr("sys.argv", ["telegram_setup.py"])
    script = Path(__file__).resolve().parents[2] / "scripts/telegram_setup.py"
    main = runpy.run_path(str(script))["main"]
    sent: list[tuple[str, dict[str, object]]] = []

    def record(_: str, method: str, payload: dict[str, object]) -> None:
        sent.append((method, payload))

    monkeypatch.setitem(main.__globals__, "call", record)
    main()
    secret = Settings(_env_file=None).webhook_secret
    assert secret
    assert [(m, p["secret_token"]) for m, p in sent if "secret_token" in p] == [
        ("setWebhook", secret)
    ]
    output = capsys.readouterr()
    assert secret not in output.out + output.err
    assert token not in output.out + output.err
