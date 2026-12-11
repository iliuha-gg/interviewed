"""Параметры подбора и публичное представление ошибок."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from interview_app.modules.catalog.schemas import TheoryReference
from interview_app.modules.quiz.schemas import Bank, Command

MistakeStatus = Literal["active", "resolved"]


class ReviewFilter(Command):
    """Ограничения подбора, сохраняемые вместе с попыткой."""

    chapter_id: str | None = Field(None, min_length=1, max_length=64)
    from_attempt: UUID | None = None
    frequent: bool = False


class ReviewStart(ReviewFilter):
    """Новая тренировка по ошибкам в выбранном банке."""

    request_key: UUID
    bank: Bank = "main"
    subject_id: str | None = Field(None, min_length=1, max_length=64)
    count: int | None = Field(None, ge=1)


class Mistake(TheoryReference):
    """История одного стабильного задания и ссылки на закреплённые ответы."""

    question_id: str
    bank: Bank
    subject_id: str
    chapter_id: str
    prompt: str
    correct: int
    incorrect: int
    status: MistakeStatus
    resolved_at: datetime | None
    last_mistake_at: datetime
    last_graded_at: datetime
    last_attempt_id: UUID
    last_position: int
    last_version: int
    last_incorrect_attempt_id: UUID
    last_incorrect_position: int
    available: bool


class Counts(BaseModel):
    """Количество уникальных заданий по текущему состоянию."""

    active: int
    resolved: int
    ever_incorrect: int
    resolution_percent: float | None


class SubjectCounts(Counts):
    """Счётчики в пределах одного предмета."""

    subject_id: str


class Overview(Counts):
    """Сводка банка с короткими подборками."""

    subjects: list[SubjectCounts]
    frequently_missed: list[Mistake]
    recently_resolved: list[Mistake]
