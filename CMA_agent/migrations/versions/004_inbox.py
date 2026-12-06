"""Persist authorized inbound obligations without altering earlier task history."""
from alembic import op

revision = "004_inbox"
down_revision = "003_tasks"


def upgrade():
    op.execute("ALTER TABLE cma.tasks ADD COLUMN received_at timestamptz, ADD COLUMN incoming jsonb")


def downgrade():
    raise RuntimeError("Inbox records require an explicitly reviewed rollback")
