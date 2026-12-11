"""Таблицы управления платформой. Права хранятся строками из реестра."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from interview_app.db.base import Base

NOW = func.now()
TS = DateTime(timezone=True)


class AdminAssignment(Base):
    """Назначение администратора по Telegram ID, в том числе до регистрации."""

    __tablename__ = "control_admins"
    telegram_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    status: Mapped[str] = mapped_column(String(16))
    preset: Mapped[str | None] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(TS)
    appointed_at: Mapped[datetime] = mapped_column(TS, server_default=NOW)
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=NOW)
    last_active_at: Mapped[datetime | None] = mapped_column(TS)
    revision: Mapped[int] = mapped_column(Integer, server_default="1")
    __table_args__ = (
        CheckConstraint("telegram_id > 0", name="positive_id"),
        CheckConstraint("status IN ('active','suspended','revoked')", name="status"),
    )


class AdminGrant(Base):
    """Одно выданное право; пара уникальна."""

    __tablename__ = "control_admin_grants"
    telegram_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("control_admins.telegram_id", ondelete="CASCADE"),
        primary_key=True,
    )
    permission: Mapped[str] = mapped_column(String(64), primary_key=True)


class Preset(Base):
    """Пользовательский набор прав владельца."""

    __tablename__ = "control_presets"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=NOW)


class PresetPermission(Base):
    """Право в пользовательском наборе."""

    __tablename__ = "control_preset_permissions"
    preset_id: Mapped[int] = mapped_column(
        ForeignKey("control_presets.id", ondelete="CASCADE"), primary_key=True
    )
    permission: Mapped[str] = mapped_column(String(64), primary_key=True)


class Setting(Base):
    """Значение из реестра настроек продукта."""

    __tablename__ = "control_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=NOW)
    updated_by: Mapped[int | None] = mapped_column(BigInteger)


class UserAccess(Base):
    """Решение о доступе к обучению; прогресс при отзыве не трогается."""

    __tablename__ = "control_user_access"
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    state: Mapped[str] = mapped_column(String(16), server_default="none")
    blocked: Mapped[bool] = mapped_column(server_default="false")
    beta: Mapped[bool] = mapped_column(server_default="false")
    expires_at: Mapped[datetime | None] = mapped_column(TS)
    requested_at: Mapped[datetime | None] = mapped_column(TS)
    request_note: Mapped[str | None] = mapped_column(String(500))
    decided_at: Mapped[datetime | None] = mapped_column(TS)
    decided_by: Mapped[int | None] = mapped_column(BigInteger)
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=NOW)
    __table_args__ = (
        CheckConstraint(
            "state IN ('none','requested','approved','rejected','revoked')",
            name="state",
        ),
        Index("ix_control_user_access_state", "state", "requested_at"),
    )


class UserNote(Base):
    """Служебная заметка о пользователе или администраторе."""

    __tablename__ = "control_notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, index=True)
    author: Mapped[int] = mapped_column(BigInteger)
    body: Mapped[str] = mapped_column(String(2000))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=NOW)


class Invitation(Base):
    """Приглашение по ссылке; счётчик не может превысить лимит."""

    __tablename__ = "control_invitations"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    label: Mapped[str | None] = mapped_column(String(120))
    created_by: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=NOW)
    expires_at: Mapped[datetime | None] = mapped_column(TS)
    max_uses: Mapped[int | None]
    uses: Mapped[int] = mapped_column(server_default="0")
    grants_beta: Mapped[bool] = mapped_column(server_default="false")
    access_days: Mapped[int | None]
    revoked_at: Mapped[datetime | None] = mapped_column(TS)
    __table_args__ = (
        CheckConstraint(
            "max_uses IS NULL OR (max_uses > 0 AND uses <= max_uses)", name="uses"
        ),
        CheckConstraint("access_days IS NULL OR access_days > 0", name="days"),
    )


class Redemption(Base):
    """Погашение приглашения; один пользователь — одно погашение."""

    __tablename__ = "control_redemptions"
    invitation_id: Mapped[int] = mapped_column(
        ForeignKey("control_invitations.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    at: Mapped[datetime] = mapped_column(TS, server_default=NOW)


class Flag(Base):
    """Состояние функции из реестра."""

    __tablename__ = "control_flags"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    enabled: Mapped[bool]
    audience: Mapped[str] = mapped_column(String(16))
    users: Mapped[list[int]] = mapped_column(JSONB, server_default="[]")
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=NOW)
    updated_by: Mapped[int | None] = mapped_column(BigInteger)
    __table_args__ = (
        CheckConstraint(
            "audience IN ('everyone','owner','admins','beta','selected')",
            name="audience",
        ),
    )


class Feedback(Base):
    """Обращение пользователя; текст хранится как обычный текст."""

    __tablename__ = "control_feedback"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    category: Mapped[str] = mapped_column(String(32))
    body: Mapped[str] = mapped_column(String(2000))
    question_id: Mapped[str | None] = mapped_column(String(96))
    lesson_id: Mapped[str | None] = mapped_column(String(96))
    status: Mapped[str] = mapped_column(String(16), server_default="new")
    assignee: Mapped[int | None] = mapped_column(BigInteger)
    admin_note: Mapped[str | None] = mapped_column(String(2000))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=NOW)
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=NOW)
    __table_args__ = (
        CheckConstraint(
            "status IN ('new','in_progress','resolved','dismissed')", name="status"
        ),
        Index("ix_control_feedback_status", "status", "created_at"),
        Index("ix_control_feedback_question", "question_id"),
    )


class Broadcast(Base):
    """Рассылка; ключ запроса защищает от повторного создания."""

    __tablename__ = "control_broadcasts"
    id: Mapped[int] = mapped_column(primary_key=True)
    request_key: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=NOW)
    text: Mapped[str] = mapped_column(String(4096))
    audience: Mapped[str] = mapped_column(String(16))
    selected: Mapped[list[int]] = mapped_column(JSONB, server_default="[]")
    status: Mapped[str] = mapped_column(String(16), server_default="draft")
    recipients: Mapped[int] = mapped_column(server_default="0")
    sent: Mapped[int] = mapped_column(server_default="0")
    failed: Mapped[int] = mapped_column(server_default="0")
    started_by: Mapped[int | None] = mapped_column(BigInteger)
    started_at: Mapped[datetime | None] = mapped_column(TS)
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','sending','done','cancelled')", name="status"
        ),
    )


class Delivery(Base):
    """Доставка одному получателю; пара уникальна, повтор не отправит дважды."""

    __tablename__ = "control_deliveries"
    broadcast_id: Mapped[int] = mapped_column(
        ForeignKey("control_broadcasts.id", ondelete="CASCADE"), primary_key=True
    )
    telegram_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    status: Mapped[str] = mapped_column(String(16), server_default="pending")
    attempts: Mapped[int] = mapped_column(server_default="0")
    next_at: Mapped[datetime] = mapped_column(TS, server_default=NOW)
    error: Mapped[str | None] = mapped_column(String(200))
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','sending','sent','failed','blocked','cancelled')",
            name="status",
        ),
        Index("ix_control_deliveries_queue", "status", "next_at"),
    )


class AuditRecord(Base):
    """Неизменяемая через интерфейс запись действия в Mini App."""

    __tablename__ = "control_audit"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    at: Mapped[datetime] = mapped_column(TS, server_default=NOW)
    actor: Mapped[int | None] = mapped_column(BigInteger)
    role: Mapped[str] = mapped_column(String(8))
    action: Mapped[str] = mapped_column(String(64))
    target: Mapped[str] = mapped_column(String(160))
    before: Mapped[Any | None] = mapped_column(JSONB)
    after: Mapped[Any | None] = mapped_column(JSONB)
    result: Mapped[str] = mapped_column(String(8))
    __table_args__ = (
        CheckConstraint("result IN ('ok','denied','failed')", name="result"),
        Index("ix_control_audit_at", "at"),
        Index("ix_control_audit_actor", "actor", "at"),
        Index("ix_control_audit_action", "action", "at"),
    )
