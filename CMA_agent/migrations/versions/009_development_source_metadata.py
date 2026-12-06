"""Mark the fictional development source rows explicitly, without changing bank history."""
from alembic import op

revision = '009_development_source_metadata'
down_revision = '008_development_inventory'


def upgrade():
    identities = {
        'documents': 'document_id',
        'clauses': 'document_id',
        'policies': 'policy_id',
        'policy_versions': 'policy_id',
        'sections': 'policy_id',
        'controls': 'control_id',
        'cma_coverage': 'coverage_id',
    }
    for table, identity in identities.items():
        op.execute(f'''ALTER TABLE banking.{table}
            ADD COLUMN synthetic boolean,
            ADD COLUMN environment text,
            ADD COLUMN dataset_id text,
            ADD COLUMN dataset_version text''')
        op.execute(f'''ALTER TABLE banking.{table} ADD CONSTRAINT {table}_development_metadata
            CHECK (synthetic IS NULL OR
                (synthetic AND environment='DEVELOPMENT' AND
                 dataset_id IS NOT NULL AND dataset_version IS NOT NULL))''')
        op.execute(f'''UPDATE banking.{table} SET synthetic=true,environment='DEVELOPMENT',
            dataset_id='DEV-CMA-MULTIDOMAIN',dataset_version='1.0'
            WHERE {identity} LIKE 'DEV-CMA-%' AND tenant_id='BANK-001' ''')
    op.execute('''UPDATE banking.cma_coverage
        SET representation=representation || jsonb_build_object(
            'synthetic',true,'environment','DEVELOPMENT',
            'dataset_id','DEV-CMA-MULTIDOMAIN','dataset_version','1.0')
        WHERE tenant_id='BANK-001' AND coverage_id LIKE 'DEV-CMA-%' ''')


def downgrade():
    raise RuntimeError('Development source metadata rollback requires explicit data review')
