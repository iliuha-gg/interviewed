"""Запись аудита в той же транзакции, что и действие, с маскированием."""

import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.modules.control.models import AuditRecord

SENSITIVE = re.compile(
    r"token|secret|password|init_?data|hash|code|authorization", re.I
)


def redact(value: Any) -> Any:
    """Заменяет значения чувствительных ключей и обрезает длинные строки."""
    if isinstance(value, dict):
        return {
            k: "***" if SENSITIVE.search(str(k)) else redact(v)
            for k, v in value.items()
        }
    if isinstance(value, list | tuple | set | frozenset):
        items = sorted(value) if isinstance(value, set | frozenset) else value
        return [redact(v) for v in items][:200]
    if isinstance(value, str) and len(value) > 500:
        return value[:500] + "…"
    if isinstance(value, int | float | bool | str) or value is None:
        return value
    return str(value)


def record(
    db: AsyncSession,
    actor: int | None,
    role: str,
    action: str,
    target: str,
    before: Any = None,
    after: Any = None,
    result: str = "ok",
) -> None:
    """Добавляет запись; фиксируется вместе с изменением."""
    db.add(
        AuditRecord(
            actor=actor,
            role=role,
            action=action,
            target=target[:160],
            before=redact(before),
            after=redact(after),
            result=result,
        )
    )
