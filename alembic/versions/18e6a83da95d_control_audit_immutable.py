"""Журнал аудита Mini App нельзя изменить; удаление — только политикой хранения.

Revision ID: 18e6a83da95d
Revises: f6bf18d7c160
Create Date: 2026-12-10 22:32:06.844336
"""

from collections.abc import Sequence

from alembic import op

revision: str = "18e6a83da95d"
down_revision: str | None = "f6bf18d7c160"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """UPDATE запрещён всегда; DELETE — только в транзакции хранения."""
    op.execute("""
CREATE FUNCTION control_audit_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE'
     AND current_setting('interview.audit_retention', true) = 'on' THEN
    RETURN OLD;
  END IF;
  RAISE EXCEPTION 'control_audit is append-only';
END $$
""")
    op.execute("""
CREATE TRIGGER control_audit_guard BEFORE UPDATE OR DELETE ON control_audit
FOR EACH ROW EXECUTE FUNCTION control_audit_guard()
""")


def downgrade() -> None:
    """Снимает защиту журнала."""
    op.execute("DROP TRIGGER control_audit_guard ON control_audit")
    op.execute("DROP FUNCTION control_audit_guard()")
