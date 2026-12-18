"""Защитные слои HTTP: заголовки, 413, 422 без эха, Host и частота записей."""

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from interview_app.core.config import Settings, get_settings
from interview_app.main import create_app


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    get_settings.cache_clear()
    yield monkeypatch
    get_settings.cache_clear()


async def client(host: str = "test") -> AsyncClient:
    get_settings.cache_clear()
    return AsyncClient(
        transport=ASGITransport(app=create_app()), base_url=f"http://{host}"
    )


@pytest.fixture
async def http(env: pytest.MonkeyPatch) -> AsyncIterator[AsyncClient]:
    async with await client() as c:
        yield c


async def test_api_responses_carry_security_headers(http: AsyncClient) -> None:
    reply = await http.get("/api/v1/missing")
    assert reply.headers["x-content-type-options"] == "nosniff"
    assert reply.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in reply.headers["content-security-policy"]
    assert reply.headers["referrer-policy"] == "no-referrer"
    assert "strict-transport-security" not in reply.headers  # только production
    docs = await http.get("/docs")
    assert "content-security-policy" not in docs.headers  # Swagger UI в dev


async def test_validation_errors_do_not_echo_input(http: AsyncClient) -> None:
    reply = await http.post(
        "/api/v1/auth/telegram",
        json={"initData": 7, "leak": "query_id=SECRET&hash=abc"},
    )
    assert reply.status_code == 422
    assert "SECRET" not in reply.text
    assert all("input" not in error for error in reply.json()["detail"])
    assert reply.json()["detail"][0]["loc"]


async def test_oversized_bodies_are_rejected(http: AsyncClient) -> None:
    big = b"x" * (300 * 1024)
    declared = await http.post("/api/v1/auth/telegram", content=big)
    assert declared.status_code == 413

    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(5):
            yield b"y" * (64 * 1024)

    streamed = await http.post(
        "/api/v1/auth/telegram",
        content=chunks(),
        headers={"Content-Type": "application/json"},
    )
    assert streamed.status_code == 413


async def test_unknown_host_is_rejected(env: pytest.MonkeyPatch) -> None:
    env.setenv("APP_ALLOWED_HOSTS", '["mini.example.org"]')
    async with await client("evil.example") as evil:
        assert (await evil.get("/api/v1/missing")).status_code == 400
    async with await client("mini.example.org") as good:
        assert (await good.get("/api/v1/missing")).status_code == 404


async def test_write_rate_limit_per_session(env: pytest.MonkeyPatch) -> None:
    env.setenv("APP_WRITE_RATE_LIMIT", "3")
    async with await client() as http:
        a = {"Authorization": "Bearer one"}
        codes = [
            (await http.post("/api/v1/missing", headers=a)).status_code
            for _ in range(4)
        ]
        assert codes == [404, 404, 404, 429]
        other = await http.post(
            "/api/v1/missing", headers={"Authorization": "Bearer two"}
        )
        assert other.status_code == 404  # у другой сессии своё окно
        read = await http.get("/api/v1/missing", headers=a)
        assert read.status_code == 404  # чтение не ограничивается


def test_production_requires_explicit_hosts_and_bot(env: pytest.MonkeyPatch) -> None:
    # _env_file=None отключает файл, но не переменные процесса CI.
    for key in (
        "DATABASE_URL",
        "BOT_TOKEN",
        "WEBAPP_URL",
        "ALLOWED_HOSTS",
        "DEV_AUTH",
        "DEBUG",
    ):
        env.delenv(f"APP_{key}", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, env="production")
    base = {
        "_env_file": None,
        "env": "production",
        "allowed_hosts": ["mini.example.org"],
        "bot_token": "1:x",
        "webapp_url": "https://mini.example.org/",
    }
    with pytest.raises(ValidationError):  # пароль-заглушка из примеров
        Settings(**base)
    ready = Settings(
        **base, database_url="postgresql+asyncpg://app:Strong-Pass-1@db:5432/app"
    )
    assert not ready.dev_auth


async def test_database_outage_is_503_not_500(env: pytest.MonkeyPatch) -> None:
    from interview_app.db.session import get_session

    async def refused() -> AsyncIterator[None]:
        raise ConnectionRefusedError("connect call failed")
        yield

    get_settings.cache_clear()
    app = create_app()
    app.dependency_overrides[get_session] = refused
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as http:
        for path in ("/health", "/api/v1/catalog/subjects"):
            reply = await http.get(path)
            assert reply.status_code == 503, path
            assert "connect call failed" not in reply.text


def test_audit_redacts_secrets() -> None:
    """Токены, initData, коды приглашений и хеши не попадают в аудит."""
    from interview_app.modules.control.audit import redact

    value = redact(
        {
            "initData": "x",
            "nested": {"bot_token": "y", "code": "z", "keep": "ok"},
            "perms": {"b", "a"},
            "long": "a" * 600,
        }
    )
    assert value["initData"] == value["nested"]["bot_token"] == "***"
    assert value["nested"]["code"] == "***" and value["nested"]["keep"] == "ok"
    assert value["perms"] == ["a", "b"] and len(value["long"]) == 501


def test_client_ip_uses_configured_proxy_header(env: pytest.MonkeyPatch) -> None:
    """Fly.io: адрес из Fly-Client-IP; без настройки заголовок игнорируется."""
    from interview_app.core.security import client_ip

    scope = {
        "type": "http",
        "client": ("10.0.0.1", 1234),
        "headers": [(b"fly-client-ip", b"203.0.113.7")],
    }
    get_settings.cache_clear()
    assert client_ip(scope) == "10.0.0.1"  # по умолчанию — только TCP-адрес
    env.setenv("APP_CLIENT_IP_HEADER", "Fly-Client-IP")
    get_settings.cache_clear()
    assert client_ip(scope) == "203.0.113.7"
    assert client_ip({**scope, "headers": []}) == "10.0.0.1"
    get_settings.cache_clear()


def test_editor_only_exposes_public_errors() -> None:
    """Редактор видит подсказки, но не внутренние ошибки обработки документа."""
    from interview_app.modules.admin.content import ContentError, error_message

    assert error_message(ContentError("Проверьте ID")) == "Проверьте ID"
    assert "private" not in error_message(ValueError("private"))
    assert len(error_message(ContentError("a" * 601))) == 600
