"""Tenant-scoped CMA structured coverage separate from authoritative source text."""
from alembic import op

revision = '006_coverage'
down_revision = '005_progress'


def upgrade():
    op.execute('''CREATE TABLE banking.cma_coverage (
        tenant_id text NOT NULL REFERENCES banking.bank_profiles(tenant_id),
        coverage_id text NOT NULL,
        source_type text NOT NULL CHECK (source_type IN ('POLICY','CONTROL','RULE')),
        source_id text NOT NULL,
        source_version text NOT NULL,
        requirement_type text NOT NULL,
        regulatory_domain text,
        representation jsonb NOT NULL,
        verification_state text NOT NULL CHECK (verification_state IN ('VERIFIED','DEVELOPMENT_TRUSTED')),
        development_fixture boolean NOT NULL DEFAULT false,
        effective_from date,
        effective_to date,
        PRIMARY KEY (tenant_id,coverage_id),
        CHECK ((verification_state='DEVELOPMENT_TRUSTED')=development_fixture)
    )''')
    op.execute('ALTER TABLE banking.cma_coverage ENABLE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE banking.cma_coverage FORCE ROW LEVEL SECURITY')
    op.execute('''CREATE POLICY cma_coverage_reader ON banking.cma_coverage FOR SELECT
        USING (EXISTS (SELECT 1 FROM banking.reader_scope
                      WHERE login=session_user AND tenant_id=cma_coverage.tenant_id))''')
    op.execute('GRANT SELECT ON banking.cma_coverage TO prism_shared_reader')


def downgrade():
    raise RuntimeError('Structured coverage rollback requires an explicit data review')
