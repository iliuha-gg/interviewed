"""Границы срока действия и неоднозначные поля подписанного входа."""

import hmac
from urllib.parse import urlencode

import pytest

from interview_app.modules.identity.telegram import verify


@pytest.mark.parametrize(
    ("age", "valid"), [(0, True), (300, True), (-1, False), (301, False)]
)
def test_time_window(age: int, valid: bool) -> None:
    fields = {"auth_date": str(1000 - age), "user": '{"id":42}'}
    key = hmac.digest(b"WebAppData", b"test-secret", "sha256")
    lines = "\n".join(f"{k}={v}" for k, v in sorted(fields.items())).encode()
    signature = hmac.digest(key, lines, "sha256").hex()
    raw = urlencode({**fields, "hash": signature})
    if valid:
        profile, fingerprint = verify(raw, "test-secret", 1000, 300)
        assert (profile.id, fingerprint) == (42, signature)
    else:
        with pytest.raises(ValueError):
            verify(raw, "test-secret", 1000, 300)
    with pytest.raises(ValueError):
        verify(raw + "&user=duplicate", "test-secret", 1000, 300)


TOKEN = "123456:test-token"


def signed(fields: dict[str, str], token: str = TOKEN) -> str:
    """Строка initData, подписанная как в Telegram."""
    key = hmac.digest(b"WebAppData", token.encode(), "sha256")
    lines = "\n".join(f"{k}={v}" for k, v in sorted(fields.items())).encode()
    return urlencode({**fields, "hash": hmac.digest(key, lines, "sha256").hex()})


USER = '{"id":42,"first_name":"Анна","username":"anna","language_code":"ru"}'
BASE = {"auth_date": "1000", "query_id": "AAE", "user": USER}


def test_valid_payload_returns_signed_profile() -> None:
    profile, _ = verify(signed(BASE), TOKEN, 1000, 300)
    assert (profile.id, profile.first_name, profile.username) == (42, "Анна", "anna")


@pytest.mark.parametrize(
    "raw",
    [
        signed(BASE, "999:other-bot"),  # подпись другого бота
        signed(BASE).replace("%22id%22%3A42", "%22id%22%3A43"),  # подмена id
        signed(BASE) + "&extra=1",  # добавленное неподписанное поле
        signed(BASE).rsplit("&hash=", 1)[0],  # нет подписи
        signed({"auth_date": "1000", "query_id": "AAE"}),  # нет пользователя
        signed({"user": USER}),  # нет auth_date
        signed({**BASE, "user": '{"id":-5}'}),  # недопустимый id
        "",
        "hash=00",
        "not a query string",
    ],
)
def test_manipulated_or_missing_payload_is_rejected(raw: str) -> None:
    with pytest.raises(ValueError):
        verify(raw, TOKEN, 1000, 300)
