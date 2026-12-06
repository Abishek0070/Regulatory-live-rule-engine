"""Persist observable processing stages for resumable console reads."""
from alembic import op

revision = "005_progress"
down_revision = "004_inbox"


def upgrade():
    op.execute("ALTER TABLE cma.tasks ADD COLUMN progress jsonb")
    op.execute("GRANT UPDATE(progress) ON cma.tasks TO prism_task_writer")


def downgrade():
    raise RuntimeError("Durable task progress requires an explicitly reviewed rollback")
