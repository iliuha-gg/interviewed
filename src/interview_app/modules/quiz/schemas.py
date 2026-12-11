"""Контракты конфигурации, прохождения и проверки."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from interview_app.modules.catalog.schemas import TheoryReference

Mode = Literal["practice", "exam"]
Bank = Literal["main", "extra"]
Status = Literal["active", "completed", "abandoned"]


class Command(BaseModel):
    """Строго ограничивает поля входной команды."""

    model_config = ConfigDict(extra="forbid")


class Start(Command):
    """Без count берётся весь доступный пул; без subject_id — весь курс."""

    request_key: UUID
    mode: Mode
    bank: Bank = "main"
    subject_id: str | None = None
    count: int | None = Field(None, ge=1)


class Retake(Command):
    """Новый ключ для новой попытки с прежней конфигурацией."""

    request_key: UUID


class Change(Command):
    """Версия состояния, прочитанная устройством."""

    revision: int = Field(ge=0)


class Navigate(Change):
    """Переход к позиции с нумерацией от единицы."""

    position: int = Field(ge=1)


class Answer(Change):
    """Явное подтверждение выбора для назначенного задания."""

    question_id: str
    option_id: UUID


class Finish(Change):
    """Досрочная сдача требует явного подтверждения."""

    early: bool = False


class State(BaseModel):
    """Безопасная сводка для списка, dashboard и восстановления."""

    id: UUID
    subject_id: str | None
    included_subjects: list[str]
    mode: Mode
    bank: Bank
    requested_count: int | None
    status: Status
    total: int
    answered: int
    unanswered: int
    completion_percent: float
    position: int
    revision: int
    started_at: datetime
    finished_at: datetime | None
    is_review: bool
    elapsed_seconds: int


class Option(BaseModel):
    """Вариант с устойчивым внутри попытки публичным идентификатором."""

    id: UUID
    text: str


class Feedback(TheoryReference):
    """Разбор после разрешённого момента раскрытия."""

    correct_option_id: UUID
    is_correct: bool | None
    explanations: dict[UUID, str]
    subject_id: str


class Question(BaseModel):
    """Одна позиция попытки в сохранённом порядке."""

    position: int
    question_id: str
    prompt: str
    code: JsonValue = None
    options: list[Option]
    selected_option_id: UUID | None
    feedback: Feedback | None = None


class Confirmation(BaseModel):
    """Состояние и вопрос после подтверждения."""

    attempt: State
    question: Question


class Results(BaseModel):
    """Проверенные сервером показатели сданной попытки."""

    attempt: State
    correct: int
    incorrect: int
    accuracy_percent: float | None
    final_score_percent: float


class Availability(BaseModel):
    """Размеры независимых пулов и допустимые стандартные длины."""

    subject_id: str | None
    bank: Bank
    available: int
    presets: list[int]
