"""Учётные записи сотрудников, сессии, черновики и аудит."""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from interview_app.db.base import Base


class Staff(Base):
    """Сотрудник с независимой от Telegram учётной записью."""

    __tablename__ = "admin_staff"
    login: Mapped[str] = mapped_column(primary_key=True)
    password_hash: Mapped[str]
    role: Mapped[str]
    active: Mapped[bool]


class BrowserSession(Base):
    """Хеш случайного токена с абсолютным сроком действия."""

    __tablename__ = "admin_sessions"
    digest: Mapped[str] = mapped_column(primary_key=True)
    login: Mapped[str] = mapped_column(ForeignKey("admin_staff.login"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class LoginLimit(Base):
    """Окно запросов на вход с атомарным счётчиком."""

    __tablename__ = "admin_login_limits"
    key: Mapped[str] = mapped_column(primary_key=True)
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    hits: Mapped[int]


class EditorialRecord(Base):
    """Черновик и версия последнего управляемого изменения сущности."""

    __tablename__ = "admin_edits"
    kind: Mapped[str] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(primary_key=True)
    revision: Mapped[int]
    draft: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    state: Mapped[str]
    label: Mapped[str]


class Audit(Base):
    """Неизменяемая через интерфейс запись административного действия."""

    __tablename__ = "admin_audit"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actor: Mapped[str]
    action: Mapped[str]
    entity: Mapped[str]
    summary: Mapped[str]
    __table_args__ = (Index("ix_admin_audit_time", "at"),)
