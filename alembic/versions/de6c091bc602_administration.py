"""Редакционная панель и видимость материалов."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "de6c091bc602"
down_revision = "c751bd901a05"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Добавляет служебные таблицы, сохраняя исходную публикацию."""
    op.create_table(
        "admin_staff",
        sa.Column("login", sa.String(), primary_key=True),
        sa.Column("password_hash", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "admin_sessions",
        sa.Column("digest", sa.String(), primary_key=True),
        sa.Column(
            "login",
            sa.String(),
            sa.ForeignKey("admin_staff.login"),
            nullable=False,
            index=True,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )
    op.create_table(
        "admin_login_limits",
        sa.Column("key", sa.String(), primary_key=True),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hits", sa.Integer(), nullable=False),
    )
    op.create_table(
        "admin_edits",
        sa.Column("kind", sa.String(), primary_key=True),
        sa.Column("key", sa.String(), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("draft", JSONB()),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
    )
    op.create_table(
        "admin_audit",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor", sa.String(), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("entity", sa.String(), nullable=False),
        sa.Column("summary", sa.String(), nullable=False),
    )
    op.create_index("ix_admin_audit_time", "admin_audit", ["at"])
    for table in ("subjects", "chapters", "lessons", "theory_concepts"):
        op.add_column(
            table,
            sa.Column(
                "is_listed", sa.Boolean(), nullable=False, server_default=sa.true()
            ),
        )
    op.add_column(
        "test_questions",
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
    )
    op.execute("""CREATE VIEW published_lessons AS SELECT l.id FROM lessons l
        JOIN chapters c ON c.id=l.chapter_id JOIN subjects s ON s.id=c.subject_id
        WHERE l.is_listed AND c.is_listed AND s.is_listed AND c.status='published'""")


def downgrade() -> None:
    """Убирает редакционные данные этой версии."""
    op.execute("DROP VIEW published_lessons")
    op.drop_column("test_questions", "position")
    for table in ("subjects", "chapters", "lessons", "theory_concepts"):
        op.drop_column(table, "is_listed")
    for table in (
        "admin_audit",
        "admin_edits",
        "admin_login_limits",
        "admin_sessions",
        "admin_staff",
    ):
        op.drop_table(table)
