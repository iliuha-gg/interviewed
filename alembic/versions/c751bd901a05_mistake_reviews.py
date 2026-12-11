"""Конфигурация повторения и межпроцессная инвалидация публичных материалов."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c751bd901a05"
down_revision = "ab482b54c001"
branch_labels = None
depends_on = None

PUBLIC_TABLES = (
    "subjects",
    "source_sections",
    "source_questions",
    "chapters",
    "lessons",
    "theory_concepts",
    "concept_source_questions",
)


def upgrade() -> None:
    """Добавляет метаданные тренировки и общий маркер публичных данных."""
    op.add_column("quiz_attempts", sa.Column("review_config", postgresql.JSONB()))
    op.create_table(
        "catalog_revision",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("revision", sa.String(), nullable=False),
    )
    op.execute("INSERT INTO catalog_revision VALUES (1,pg_current_xact_id()::text)")
    op.execute("""
        CREATE FUNCTION touch_catalog_revision() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE catalog_revision SET revision=pg_current_xact_id()::text
            WHERE id=1 AND revision <> pg_current_xact_id()::text;
            RETURN NULL;
        END $$""")
    for table in PUBLIC_TABLES:
        op.execute(f"""CREATE TRIGGER catalog_changed AFTER INSERT OR UPDATE OR DELETE
            OR TRUNCATE ON {table} FOR EACH STATEMENT
            EXECUTE FUNCTION touch_catalog_revision()""")


def downgrade() -> None:
    """Удаляет конфигурацию повторения и механизмы инвалидации."""
    for table in PUBLIC_TABLES:
        op.execute(f"DROP TRIGGER catalog_changed ON {table}")
    op.execute("DROP FUNCTION touch_catalog_revision()")
    op.drop_table("catalog_revision")
    op.drop_column("quiz_attempts", "review_config")
