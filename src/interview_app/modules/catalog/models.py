"""Модели каталога, теории и тестовых заданий."""

from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from interview_app.db.base import Base, TimestampMixin


class Subject(TimestampMixin, Base):
    """Пользовательский предмет курса, например Python или PostgreSQL."""

    __tablename__ = "subjects"
    is_listed: Mapped[bool] = mapped_column(server_default=text("true"))

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    course_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)

    sections: Mapped[list["SourceSection"]] = relationship(
        back_populates="subject", cascade="all, delete-orphan"
    )
    chapters: Mapped[list["Chapter"]] = relationship(
        back_populates="subject", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("course_id", "position"),
        CheckConstraint("position >= 0", name="position_non_negative"),
    )


class SourceSection(TimestampMixin, Base):
    """Исходная глава полного банка из 800 вопросов."""

    __tablename__ = "source_sections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    subject_id: Mapped[str] = mapped_column(
        ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)

    subject: Mapped[Subject] = relationship(back_populates="sections")
    questions: Mapped[list["SourceQuestion"]] = relationship(
        back_populates="section", cascade="all, delete-orphan"
    )

    __table_args__ = (CheckConstraint("position >= 0", name="position_non_negative"),)


class SourceQuestion(TimestampMixin, Base):
    """Неизменяемая исходная формулировка вопроса из учебного банка."""

    __tablename__ = "source_questions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    section_id: Mapped[int] = mapped_column(
        ForeignKey("source_sections.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    source_page: Mapped[int | None] = mapped_column(Integer)
    is_priority: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    source_code: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    section: Mapped[SourceSection] = relationship(back_populates="questions")


class Chapter(TimestampMixin, Base):
    """Глава теории, связанная с одной исходной главой банка."""

    __tablename__ = "chapters"
    is_listed: Mapped[bool] = mapped_column(server_default=text("true"))

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    subject_id: Mapped[str] = mapped_column(
        ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    source_section_id: Mapped[int] = mapped_column(
        ForeignKey("source_sections.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)

    subject: Mapped[Subject] = relationship(back_populates="chapters")
    lessons: Mapped[list["Lesson"]] = relationship(
        back_populates="chapter", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("status IN ('planned', 'published')", name="valid_status"),
        CheckConstraint("position >= 0", name="position_non_negative"),
        UniqueConstraint("subject_id", "position"),
    )


class Lesson(TimestampMixin, Base):
    """Опубликованный последовательный урок внутри главы."""

    __tablename__ = "lessons"
    is_listed: Mapped[bool] = mapped_column(server_default=text("true"))

    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    chapter_id: Mapped[str] = mapped_column(
        ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    overview: Mapped[str] = mapped_column(Text, nullable=False)
    practice: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)

    chapter: Mapped[Chapter] = relationship(back_populates="lessons")
    concepts: Mapped[list["TheoryConcept"]] = relationship(
        back_populates="lesson", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("version >= 1", name="positive_version"),
        CheckConstraint("position >= 0", name="position_non_negative"),
        UniqueConstraint("chapter_id", "position"),
    )


class TheoryConcept(TimestampMixin, Base):
    """Точный фрагмент теории, раскрывающий исходные вопросы."""

    __tablename__ = "theory_concepts"
    is_listed: Mapped[bool] = mapped_column(server_default=text("true"))

    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    lesson_id: Mapped[str] = mapped_column(
        ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[str] = mapped_column(Text, nullable=False)
    common_mistake: Mapped[str] = mapped_column(Text, nullable=False)
    example: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    comparison_table: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    interview: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    references: Mapped[list[str]] = mapped_column(JSON, nullable=False)

    lesson: Mapped[Lesson] = relationship(back_populates="concepts")
    source_links: Mapped[list["ConceptSourceQuestion"]] = relationship(
        back_populates="concept", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("position >= 0", name="position_non_negative"),
        UniqueConstraint("lesson_id", "position"),
    )


class ConceptSourceQuestion(Base):
    """Связь конкретного фрагмента теории с исходным вопросом."""

    __tablename__ = "concept_source_questions"

    concept_id: Mapped[str] = mapped_column(
        ForeignKey("theory_concepts.id", ondelete="CASCADE"), primary_key=True
    )
    source_question_id: Mapped[int] = mapped_column(
        ForeignKey("source_questions.id", ondelete="RESTRICT"), primary_key=True
    )

    concept: Mapped[TheoryConcept] = relationship(back_populates="source_links")


class TestQuestion(TimestampMixin, Base):
    """Стабильная идентичность основного или дополнительного задания."""

    __tablename__ = "test_questions"
    position: Mapped[int] = mapped_column(server_default=text("0"))

    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    subject_id: Mapped[str] = mapped_column(
        ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    source_question_id: Mapped[int] = mapped_column(
        ForeignKey("source_questions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    lesson_id: Mapped[str] = mapped_column(
        ForeignKey("lessons.id", ondelete="RESTRICT"), nullable=False
    )
    concept_id: Mapped[str] = mapped_column(
        ForeignKey("theory_concepts.id", ondelete="RESTRICT"), nullable=False
    )
    is_extra_practice: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    current_version: Mapped[int] = mapped_column(Integer, nullable=False)
    is_available: Mapped[bool] = mapped_column(server_default=text("true"))

    versions: Mapped[list["TestQuestionVersion"]] = relationship(
        back_populates="question", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("current_version >= 1", name="positive_current_version"),
        Index(
            "uq_test_questions_main_source",
            "source_question_id",
            unique=True,
            postgresql_where=text("is_extra_practice = false"),
        ),
    )


class TestQuestionVersion(TimestampMixin, Base):
    """Неизменяемая версия задания для воспроизводимости старых попыток."""

    __tablename__ = "test_question_versions"

    question_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    question_type: Mapped[str] = mapped_column(String(32), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    code: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    adaptation_reason: Mapped[str | None] = mapped_column(Text)
    correct_option_id: Mapped[str] = mapped_column(String(32), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    question: Mapped[TestQuestion] = relationship(back_populates="versions")
    options: Mapped[list["TestOption"]] = relationship(
        back_populates="question_version_rel", cascade="all, delete-orphan"
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["question_id"], ["test_questions.id"], ondelete="CASCADE"
        ),
        CheckConstraint("version >= 1", name="positive_version"),
        CheckConstraint("question_type = 'single_choice'", name="supported_type"),
    )


class TestOption(Base):
    """Вариант ответа с серверным объяснением для конкретной версии."""

    __tablename__ = "test_options"

    question_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    question_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)

    question_version_rel: Mapped[TestQuestionVersion] = relationship(
        back_populates="options"
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["question_id", "question_version"],
            ["test_question_versions.question_id", "test_question_versions.version"],
            ondelete="CASCADE",
        ),
        CheckConstraint("position >= 0", name="position_non_negative"),
        UniqueConstraint("question_id", "question_version", "position"),
    )


class CatalogRevision(Base):
    """Маркер транзакции последнего изменения публичного каталога."""

    __tablename__ = "catalog_revision"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    revision: Mapped[str]
