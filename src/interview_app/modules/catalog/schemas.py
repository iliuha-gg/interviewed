"""Публичные DTO каталога и теории без ключей тестовых заданий."""

from typing import Any
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict, computed_field

from interview_app.core.config import get_settings


class ChapterSummary(BaseModel):
    """Краткие сведения о главе и доступности материала."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    status: str
    position: int
    lesson_count: int


class SubjectSummary(BaseModel):
    """Предмет каталога с фактическим покрытием банка."""

    id: str
    title: str
    position: int
    source_question_count: int
    published_question_count: int
    chapters: list[ChapterSummary]


class TheoryConceptResponse(BaseModel):
    """Фрагмент теории, связанный с конкретными исходными вопросами."""

    id: str
    title: str
    explanation: str
    details: str
    common_mistake: str
    example: dict[str, Any]
    table: dict[str, Any] | None
    interview: dict[str, Any]
    references: list[str]
    source_question_ids: list[int]


class LessonResponse(BaseModel):
    """Полное содержимое опубликованного урока."""

    id: str
    version: int
    title: str
    overview: str
    practice: str
    position: int
    concepts: list[TheoryConceptResponse]


class ChapterTheoryResponse(BaseModel):
    """Опубликованная глава с последовательными уроками."""

    id: str
    title: str
    position: int
    lessons: list[LessonResponse]


class SubjectTheoryResponse(BaseModel):
    """Доступная теория одного предмета."""

    id: str
    title: str
    chapters: list[ChapterTheoryResponse]


class LessonSummary(BaseModel):
    """Короткая строка оглавления для загрузки урока по требованию."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    position: int
    version: int


class TheoryReference(BaseModel):
    """Адрес опубликованного урока с идентификатором целевого концепта."""

    lesson_id: str
    concept_id: str

    @computed_field
    @property
    def theory_url(self) -> str:
        """Формирует относительный URL с учётом настроенного префикса API."""
        path = get_settings().api_prefix + "/catalog/lessons/"
        return (
            path
            + quote(self.lesson_id, safe="")
            + "#"
            + quote(self.concept_id, safe="")
        )
