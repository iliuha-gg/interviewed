"""Контракты прогресса доступной теории."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field


class Metrics(BaseModel):
    """Счётчики доступных уроков и полного исходного банка."""

    available_lessons: int = 0
    completed_lessons: int = 0
    total_source_questions: int = 0
    covered_source_questions: int = 0

    @computed_field
    @property
    def remaining_lessons(self) -> int:
        """Количество оставшихся уроков."""
        return self.available_lessons - self.completed_lessons

    @computed_field
    @property
    def reading_percent(self) -> float | None:
        """Доля завершённых уроков среди доступных."""
        if self.available_lessons:
            return round(100 * self.completed_lessons / self.available_lessons, 2)
        return None

    @computed_field
    @property
    def coverage_percent(self) -> float | None:
        """Доля уникальных изученных номеров полного банка."""
        if self.total_source_questions:
            return round(
                100 * self.covered_source_questions / self.total_source_questions, 2
            )
        return None


class Scope(Metrics):
    """Прогресс именованного предмета или главы."""

    id: str
    title: str


class LessonState(BaseModel):
    """Последняя позиция и версия состояния урока."""

    lesson_id: str
    chapter_id: str
    subject_id: str
    title: str
    status: Literal["not_started", "in_progress", "completed"] = "not_started"
    concept_id: str | None = None
    revision: int = 0
    first_opened_at: datetime | None = None
    last_opened_at: datetime | None = None
    completed_at: datetime | None = None


class ChapterDetail(Scope):
    """Прогресс главы вместе с доступными уроками."""

    lessons: list[LessonState]


class SubjectDetail(Scope):
    """Прогресс предмета по главам."""

    chapters: list[Scope]


class ReadingUpdate(BaseModel):
    """Открытие урока либо изменение его отметки и позиции."""

    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)
    completed: bool | None = None
    concept_id: str | None = None
