"""История завершений и стабильные координаты вопросов для аналитики."""

import sqlalchemy as sa
from alembic import op

revision = "ab482b54c001"
down_revision = "e3d5fa6ea977"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Переносит только фактически сохранённые даты и связи."""
    op.create_table(
        "lesson_completions",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column(
            "lesson_id", sa.String(96), sa.ForeignKey("lessons.id"), primary_key=True
        ),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_completions_user_time", "lesson_completions", ["user_id", "completed_at"]
    )
    op.execute("""INSERT INTO lesson_completions(user_id,lesson_id,revision,
    completed_at)
        SELECT user_id,lesson_id,revision,completed_at FROM lesson_progress
        WHERE completed_at IS NOT NULL""")
    op.add_column("quiz_items", sa.Column("source_question_id", sa.Integer()))
    op.add_column("quiz_items", sa.Column("chapter_id", sa.String()))
    op.execute("""UPDATE quiz_items i SET source_question_id=q.source_question_id,
        chapter_id=l.chapter_id FROM test_questions q, lessons l
        WHERE i.question_id=q.id AND i.lesson_id=l.id""")
    for name in ("source_question_id", "chapter_id"):
        op.alter_column("quiz_items", name, nullable=False)


def downgrade() -> None:
    """Удаляет данные, добавленные этой ревизией."""
    op.drop_column("quiz_items", "chapter_id")
    op.drop_column("quiz_items", "source_question_id")
    op.drop_table("lesson_completions")
