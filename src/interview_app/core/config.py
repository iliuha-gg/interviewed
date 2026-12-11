"""Типизированная конфигурация приложения из переменных окружения."""

import hmac
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, PostgresDsn, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки backend, загружаемые из окружения и файла ``.env``."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="APP_",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
    )

    name: str = "Telegram Interview App"
    env: Literal["development", "test", "staging", "production"] = "development"
    debug: bool = False
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    api_prefix: str = "/api/v1"
    database_url: PostgresDsn = Field(
        default="postgresql+asyncpg://interview_app:change_me@localhost:54329/interview_app"
    )
    database_echo: bool = False
    database_pool_size: int = Field(default=2, ge=1, le=50)
    database_max_overflow: int = Field(default=1, ge=0, le=100)
    content_root: Path = Path("source_materials/source_materials")
    bot_token: SecretStr | None = None
    init_data_ttl: int = Field(300, ge=1, le=86400)
    session_ttl: int = Field(604800, ge=1, le=2592000)
    dev_auth: bool = False
    cors_origins: list[str] = []
    webapp_url: str | None = None
    allowed_hosts: list[str] = ["*"]
    max_body_bytes: int = Field(256 * 1024, ge=1024, le=8 * 1024 * 1024)
    write_rate_limit: int = Field(240, ge=1, le=100000)
    login_rate_limit: int = Field(30, ge=1, le=100000)
    # Единственный владелец: Telegram ID после проверки подписи initData.
    # Нет значения — владельца нет (fail closed); неверное — ошибка запуска.
    owner_telegram_id: int | None = Field(None, ge=1, le=2**53 - 1)
    # Имя бота без @ для ссылок-приглашений t.me/<bot>?start=invite_…
    bot_username: str | None = Field(None, pattern=r"^[A-Za-z][A-Za-z0-9_]{3,31}$")
    # Отправитель рассылок в процессе API. Выключен по умолчанию: тесты и стенд
    # никогда не обращаются к Bot API. Очередь хранится в PostgreSQL.
    broadcast_worker: bool = False
    broadcast_rate: int = Field(20, ge=1, le=30)
    broadcast_idle_seconds: int = Field(3600, ge=10, le=86400)
    # Заголовок с адресом клиента, который выставляет прокси хостинга
    # (Fly.io: Fly-Client-IP). Только если прокси перезаписывает его всегда.
    client_ip_header: str | None = Field(None, pattern=r"^[A-Za-z0-9-]{1,64}$")
    # Production: собранный frontend (frontend/dist) раздаётся этим же процессом.
    static_dir: Path | None = None
    # Версия сборки (git SHA или тег), задаётся при сборке образа.
    version: str = Field("dev", max_length=64, pattern=r"^[A-Za-z0-9._+-]+$")
    # json — одна строка JSON на событие (production), text — для разработки.
    log_format: Literal["text", "json"] = "text"

    @model_validator(mode="after")
    def check_environment(self) -> "Settings":
        """Ограничивает локальный вход средой разработки и тестами."""
        if self.dev_auth and self.env not in {"development", "test"}:
            raise ValueError("Локальный вход доступен только в development/test")
        if self.env == "production" and self.debug:
            raise ValueError("Debug запрещён в production")
        if self.env == "production" and (
            "*" in self.allowed_hosts or not self.bot_token or not self.webapp_url
        ):
            raise ValueError(
                "Production требует APP_ALLOWED_HOSTS, APP_BOT_TOKEN и APP_WEBAPP_URL"
            )
        if self.env == "production" and "change_me" in str(self.database_url):
            raise ValueError("Production: задайте настоящий пароль APP_DATABASE_URL")
        if self.env == "production" and self.dev_auth:
            raise ValueError("Production: APP_DEV_AUTH должен быть false")
        if self.webapp_url and not self.webapp_url.startswith("https://"):
            raise ValueError("Telegram открывает Mini App только по HTTPS")
        return self

    @property
    def webhook_secret(self) -> str | None:
        """Секрет заголовка webhook выводится из токена: отдельной настройки нет."""
        if not self.bot_token or not self.bot_token.get_secret_value():
            return None
        token = self.bot_token.get_secret_value().encode()
        return hmac.new(token, b"interview-webhook", "sha256").hexdigest()

    @field_validator(
        "owner_telegram_id",
        "bot_username",
        "static_dir",
        "client_ip_header",
        mode="before",
    )
    @classmethod
    def empty_owner(cls, value: object) -> object:
        """Пустая строка в окружении означает «владелец не задан»."""
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("api_prefix")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        """Гарантирует единый формат префикса API."""
        normalized = value.rstrip("/")
        if not normalized.startswith("/"):
            raise ValueError("Префикс API должен начинаться с символа '/'")
        return normalized

    @property
    def sqlalchemy_database_url(self) -> str:
        """Возвращает URL как строку для SQLAlchemy и Alembic."""
        return str(self.database_url)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Возвращает один неизменяемый набор настроек на процесс."""
    return Settings()
