"""Проверка ограничений локального входа."""

import pytest
from pydantic import ValidationError

from interview_app.core.config import Settings


def test_dev_auth_requires_local_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_DEV_AUTH", raising=False)
    assert not Settings(_env_file=None).dev_auth
    with pytest.raises(ValidationError):
        Settings(env="production", dev_auth=True)
