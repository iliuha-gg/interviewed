"""Хранение попыток и закреплённых версий заданий."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from interview_app.db.base import Base


class Attempt(Base):
    """Одна попытка со своей конфигурацией и курсором."""

    __tablename__ = "quiz_attempts"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    request_key: Mapped[UUID]
    retake_of: Mapped[UUID | None] = mapped_column(ForeignKey("quiz_attempts.id"))
    subject_id: Mapped[str | None] = mapped_column(ForeignKey("subjects.id"))
    included_subjects: Mapped[list[str]] = mapped_column(ARRAY(String()))
    bank: Mapped[str]
    mode: Mapped[str]
    requested_count: Mapped[int | None]
    review_config: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))

    total: Mapped[int]
    answered: Mapped[int] = mapped_column(default=0)
    position: Mapped[int] = mapped_column(default=1)
    revision: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(default="active")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("user_id", "request_key"),
        Index("ix_quiz_user_started", "user_id", "started_at"),
        Index("ix_quiz_user_status", "user_id", "status", "started_at"),
        CheckConstraint(
            "position BETWEEN 1 AND total AND answered BETWEEN 0 AND total",
            name="counts",
        ),
        CheckConstraint(
            "mode IN ('practice','exam') AND bank IN ('main','extra')", name="config"
        ),
        CheckConstraint(
            "status IN ('active','completed','abandoned') AND "
            "((status='active') = (finished_at IS NULL))",
            name="lifecycle",
        ),
    )

    @property
    def is_review(self) -> bool:
        """Определяет тренировку по персональным ошибкам."""
        return self.review_config is not None


class AttemptItem(Base):
    """Позиция, порядок вариантов и единственный подтверждённый ответ."""

    __tablename__ = "quiz_items"
    attempt_id: Mapped[UUID] = mapped_column(
        ForeignKey("quiz_attempts.id"), primary_key=True
    )
    position: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[str] = mapped_column(String(96))
    version: Mapped[int]
    subject_id: Mapped[str]
    lesson_id: Mapped[str]
    concept_id: Mapped[str]
    chapter_id: Mapped[str]
    source_question_id: Mapped[int]
    option_order: Mapped[list[str]] = mapped_column(ARRAY(String(32)))
    selected: Mapped[str | None] = mapped_column(String(32))
    correct: Mapped[bool | None]
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("attempt_id", "question_id"),
        ForeignKeyConstraint(
            ["question_id", "version"],
            ["test_question_versions.question_id", "test_question_versions.version"],
        ),
        ForeignKeyConstraint(
            ["question_id", "version", "selected"],
            [
                "test_options.question_id",
                "test_options.question_version",
                "test_options.id",
            ],
        ),
        CheckConstraint(
            "(selected IS NULL) = (correct IS NULL) AND "
            "(selected IS NULL) = (confirmed_at IS NULL)",
            name="confirmed",
        ),
    )
