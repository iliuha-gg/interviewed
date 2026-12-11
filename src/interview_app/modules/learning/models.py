"""Точки чтения, общие для устройств пользователя."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from interview_app.db.base import Base


class LessonProgress(Base):
    """Одна запись на открытый урок, статус определяется датой завершения."""

    __tablename__ = "lesson_progress"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    lesson_id: Mapped[str] = mapped_column(ForeignKey("lessons.id"), primary_key=True)
    concept_id: Mapped[str | None] = mapped_column(ForeignKey("theory_concepts.id"))
    first_opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revision: Mapped[int]
    __table_args__ = (
        CheckConstraint("revision > 0", name="positive_revision"),
        Index("ix_progress_resume", "user_id", "last_opened_at"),
    )
