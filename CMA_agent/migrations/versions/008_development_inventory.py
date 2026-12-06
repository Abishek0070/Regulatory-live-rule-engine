"""Versioned, scoped inventory of fictional development knowledge."""
from alembic import op

revision = '008_development_inventory'
down_revision = '007_document_trust'


def upgrade():
    op.execute('''CREATE TABLE banking.cma_development_inventory (
        tenant_id text NOT NULL REFERENCES banking.bank_profiles(tenant_id),
        dataset_id text NOT NULL,
        dataset_version text NOT NULL,
        regulatory_domain text NOT NULL,
        source_type text NOT NULL CHECK (source_type IN ('POLICY','CONTROL','RULE')),
        source_count integer NOT NULL CHECK (source_count >= 0),
        coverage_count integer NOT NULL CHECK (coverage_count >= 0),
        missing_source_ids jsonb NOT NULL,
        reconciliation_status text NOT NULL CHECK (reconciliation_status IN ('COMPLETE','INCOMPLETE')),
        index_status text NOT NULL CHECK (index_status IN ('CURRENT','UNVERIFIED')),
        provenance text NOT NULL,
        reconciled_at timestamptz NOT NULL,
        PRIMARY KEY (tenant_id,dataset_id,dataset_version,regulatory_domain,source_type)
    )''')
    op.execute('ALTER TABLE banking.cma_development_inventory ENABLE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE banking.cma_development_inventory FORCE ROW LEVEL SECURITY')
    op.execute('''CREATE POLICY cma_inventory_reader ON banking.cma_development_inventory FOR SELECT
        USING (EXISTS (SELECT 1 FROM banking.reader_scope
                      WHERE login=session_user AND tenant_id=cma_development_inventory.tenant_id))''')
    op.execute('GRANT SELECT ON banking.cma_development_inventory TO prism_shared_reader')


def downgrade():
    raise RuntimeError('Development inventory rollback requires an explicit data review')
