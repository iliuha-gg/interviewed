"""Проверка исходной строки Telegram Mini Apps."""

import hmac
from urllib.parse import parse_qsl

from pydantic import BaseModel, Field


class TelegramUser(BaseModel):
    """Подписанные поля профиля Telegram."""

    id: int = Field(gt=0, lt=2**63, strict=True)
    username: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    photo_url: str | None = None
    language_code: str | None = None


def verify(raw: str, token: str, now: int, ttl: int) -> tuple[TelegramUser, str]:
    """Проверяет HMAC, уникальность полей и время выпуска перед чтением профиля."""
    try:
        pairs = parse_qsl(
            raw,
            strict_parsing=True,
            keep_blank_values=True,
            errors="strict",
            max_num_fields=64,
        )
        fields = dict(pairs)
        if any(not k.isidentifier() or "\n" in v or "\r" in v for k, v in pairs):
            raise ValueError
        signature = fields.pop("hash")
        if len(fields) + 1 != len(pairs):
            raise ValueError
        data = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
        key = hmac.digest(b"WebAppData", token.encode(), "sha256")
        expected = hmac.digest(key, data.encode(), "sha256").hex()
        if not hmac.compare_digest(expected, signature):
            raise ValueError
        if not 0 <= now - int(fields["auth_date"]) <= ttl:
            raise ValueError
        return TelegramUser.model_validate_json(fields["user"]), expected
    except (KeyError, ValueError, TypeError) as exc:
        raise ValueError("Недействительные данные Telegram") from exc
