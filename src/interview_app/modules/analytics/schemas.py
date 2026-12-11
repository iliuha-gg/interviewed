"""Публичные типы статистики и дневных рядов."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel

from interview_app.modules.learning.schemas import Metrics, Scope
from interview_app.modules.quiz.schemas import Bank, Mode, Status


class Scores(BaseModel):
    """Оценки внутри конфигурации последнего сданного теста."""

    mode: Mode
    included_subjects: list[str]
    configured_subject: str | None
    total: int
    requested_count: int | None
    positions: int
    samples: int
    latest: float
    best: float
    average: float


class Report(BaseModel):
    """Итоги выбранного банка в пределах предмета, главы или курса."""

    bank: Bank
    theory: Scope | Metrics
    submitted_answers: int
    graded_answers: int
    correct: int
    incorrect: int
    unique_attempted: int
    unique_graded: int
    graded_coverage_percent: float | None
    unique_correct: int
    completed_tests: int
    unanswered_completed: int
    recent_graded: int
    recent_correct: int
    available_quiz_questions: int
    accuracy_percent: float | None
    coverage_percent: float | None
    recent_accuracy_percent: float | None
    comparable_scores: Scores | None
    last_activity_at: datetime | None


class AttemptCounts(BaseModel):
    """Счётчики попыток основного и дополнительного банка вместе."""

    total_attempts: int
    completed_tests: int
    active_attempts: int
    abandoned_attempts: int


class Overview(Report):
    """Сводка по курсу с длительностями и статусами попыток."""

    total_attempts: int
    active_attempts: int
    abandoned_attempts: int
    all_banks: AttemptCounts
    elapsed_seconds: float
    avg_completed_seconds: float | None


class HistoryItem(BaseModel):
    """Попытка пользователя с разрешёнными для выдачи оценками."""

    id: UUID
    subject_id: str | None
    subject_label: str
    included_subjects: list[str]
    mode: Mode
    bank: Bank
    attempt_type: str
    total: int
    answered: int
    unanswered: int
    status: Status
    correct: int | None
    incorrect: int | None
    completion_percent: float | None
    accuracy_percent: float | None
    final_score: float | None
    duration_seconds: float
    started_at: datetime
    finished_at: datetime | None


class Performance(BaseModel):
    """История результатов одного исходного номера."""

    source_question_id: int
    question: str
    subject_id: str
    chapter_id: str | None
    concept_id: str | None
    last_question_id: str | None
    last_version: int | None
    last_attempted_at: datetime | None
    latest_result: bool | None
    times_attempted: int
    correct: int
    incorrect: int
    accuracy_percent: float | None
    consecutive_correct: int


class Point(BaseModel):
    """Данные локального календарного интервала."""

    start: date
    from_date: date
    through_date: date
    answered: int
    correct: int
    incorrect: int
    completed_tests: int
    lesson_completions: int
    new_questions: int
    unique_covered: int
    coverage_percent: float | None
    accuracy_percent: float | None


class Streak(BaseModel):
    """Продолжительность непрерывного обучения в локальных днях."""

    current: int
    longest: int
    active_days: int
    last_activity_date: date | None


class Topic(BaseModel):
    """Измерения, на основании которых тема вошла в рекомендации."""

    scope: str
    title: str
    graded_answers: int
    unique_attempted: int
    coverage_percent: float
    graded_coverage_percent: float
    unique_graded: int
    accuracy_percent: float
    recent_graded: int
    recent_accuracy_percent: float


class Recommendations(BaseModel):
    """Темы, удовлетворяющие критериям достаточности данных."""

    weak: list[Topic]
    strong: list[Topic]
