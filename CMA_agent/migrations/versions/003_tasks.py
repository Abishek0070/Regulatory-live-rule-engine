"""Tenant-scoped CMA artifacts. Runtime keeps read-only rights on banking sources."""
from alembic import op

revision="003_tasks"
down_revision="002_controls"


def upgrade():
    op.execute("CREATE ROLE prism_task_writer NOLOGIN")
    op.execute("CREATE SCHEMA cma")
    op.execute("GRANT USAGE ON SCHEMA cma TO prism_task_writer")
    op.execute("""CREATE TABLE cma.tasks(tenant_id text, task_id text, workflow_id text NOT NULL,
        correlation_id text NOT NULL, request_hash text NOT NULL, status text NOT NULL,
        result jsonb, review_reason text, PRIMARY KEY(tenant_id,task_id))""")
    op.execute("""CREATE TABLE cma.messages(tenant_id text,message_id text, sender text NOT NULL,
        received_at timestamptz DEFAULT now(), PRIMARY KEY(tenant_id,message_id))""")
    op.execute("""CREATE TABLE cma.audit(tenant_id text,seq bigint,event jsonb NOT NULL,
        parent text NOT NULL,digest text NOT NULL,PRIMARY KEY(tenant_id,seq))""")
    for table in ("tasks","messages","audit"):
        op.execute(f"ALTER TABLE cma.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY own ON cma.{table} TO prism_task_writer
            USING(tenant_id=(SELECT tenant_id FROM banking.reader_scope WHERE login=session_user))
            WITH CHECK(tenant_id=(SELECT tenant_id FROM banking.reader_scope WHERE login=session_user))""")
        op.execute(f"GRANT SELECT,INSERT ON cma.{table} TO prism_task_writer")
    op.execute("GRANT UPDATE(status,result,review_reason) ON cma.tasks TO prism_task_writer")


def downgrade():
    raise RuntimeError("Review shared artifact history before rollback")
