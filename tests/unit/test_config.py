"""Unit-тесты конфигурации приложения."""

import pytest
from pydantic import ValidationError

from interview_app.core.config import Settings


def test_settings_normalize_api_prefix() -> None:
    settings = Settings(api_prefix="/api/v2/")

    assert settings.api_prefix == "/api/v2"
    assert settings.sqlalchemy_database_url.startswith("postgresql+asyncpg://")


def test_settings_reject_prefix_without_slash() -> None:
    with pytest.raises(ValidationError):
        Settings(api_prefix="api/v1")


def test_owner_id_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    """Пустое значение — владельца нет; неверное — запуск запрещён."""
    monkeypatch.setenv("APP_OWNER_TELEGRAM_ID", "")
    assert Settings(_env_file=None).owner_telegram_id is None
    monkeypatch.setenv("APP_OWNER_TELEGRAM_ID", "531")
    assert Settings(_env_file=None).owner_telegram_id == 531
    for bad in ("0", "-1", "abc", "1.5", str(2**53)):
        monkeypatch.setenv("APP_OWNER_TELEGRAM_ID", bad)
        with pytest.raises(ValidationError):
            Settings(_env_file=None)


def test_empty_optional_paths_are_unset() -> None:
    """Пустые значения из .env.example не включают раздачу текущего каталога."""
    settings = Settings(_env_file=".env.example")
    assert settings.static_dir is None and settings.bot_username is None
