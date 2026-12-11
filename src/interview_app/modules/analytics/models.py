"""Достоверные события завершения уроков."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from interview_app.db.base import Base


class LessonCompletion(Base):
    """Переход урока в состояние completed в конкретной ревизии."""

    __tablename__ = "lesson_completions"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    lesson_id: Mapped[str] = mapped_column(ForeignKey("lessons.id"), primary_key=True)
    revision: Mapped[int] = mapped_column(primary_key=True)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index("ix_completions_user_time", "user_id", "completed_at"),)
