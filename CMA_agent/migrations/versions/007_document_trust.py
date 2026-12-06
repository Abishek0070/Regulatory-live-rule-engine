"""Explicit provenance decisions for CMA source evidence."""
from alembic import op

revision = '007_document_trust'
down_revision = '006_coverage'


def upgrade():
    op.execute('''CREATE TABLE banking.cma_document_trust (
        tenant_id text NOT NULL,
        document_id text NOT NULL,
        document_version integer NOT NULL,
        trust_state text NOT NULL CHECK (trust_state IN ('AUTHORITATIVE_VERIFIED','DEVELOPMENT_TRUSTED')),
        development_fixture boolean NOT NULL DEFAULT false,
        verification_note text NOT NULL,
        PRIMARY KEY (tenant_id,document_id,document_version),
        FOREIGN KEY (tenant_id,document_id,document_version)
            REFERENCES banking.documents(tenant_id,document_id,document_version),
        CHECK ((trust_state='DEVELOPMENT_TRUSTED')=development_fixture)
    )''')
    op.execute('ALTER TABLE banking.cma_document_trust ENABLE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE banking.cma_document_trust FORCE ROW LEVEL SECURITY')
    op.execute('''CREATE POLICY cma_document_trust_reader ON banking.cma_document_trust FOR SELECT
        USING (EXISTS (SELECT 1 FROM banking.reader_scope
                      WHERE login=session_user AND tenant_id=cma_document_trust.tenant_id))''')
    op.execute('GRANT SELECT ON banking.cma_document_trust TO prism_shared_reader')


def downgrade():
    raise RuntimeError('Evidence trust rollback requires an explicit data review')
