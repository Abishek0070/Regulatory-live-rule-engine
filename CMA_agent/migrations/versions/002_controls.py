"""Synthetic bank profiles and clause-linked control inventory."""
from alembic import op

revision="002_controls"
down_revision="001_shared"


def upgrade():
    op.execute("""CREATE TABLE banking.bank_profiles (
    tenant_id text PRIMARY KEY, institution_name text NOT NULL, supported_channels text[] NOT NULL)""")
    op.execute("""CREATE TABLE banking.controls (
    tenant_id text NOT NULL, control_id text NOT NULL, version integer NOT NULL,
    policy_id text NOT NULL, policy_version text NOT NULL, policy_section_id text NOT NULL,
    control_type text NOT NULL, description text NOT NULL,
    PRIMARY KEY(tenant_id,control_id,version),
    FOREIGN KEY(tenant_id,policy_id,policy_version,policy_section_id) REFERENCES banking.sections)""")
    for table in ("controls","bank_profiles"):
        op.execute(f"ALTER TABLE banking.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY scoped_read ON banking.{table} FOR SELECT TO prism_shared_reader USING (tenant_id=(SELECT tenant_id FROM banking.reader_scope WHERE login=session_user))")
        op.execute(f"GRANT SELECT ON banking.{table} TO prism_shared_reader")


def downgrade():
    raise RuntimeError("Review any rollback of shared history")
