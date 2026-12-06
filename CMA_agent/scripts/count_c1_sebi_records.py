"""Read-only tenant and dataset counts for the development coverage report."""
from sqlalchemy import text
from app.db import local_admin_engine


def main():
    engine = local_admin_engine()
    try:
        with engine.connect() as conn:
            for table in ('documents', 'clauses', 'policies', 'policy_versions',
                          'sections', 'controls', 'cma_coverage', 'chunks'):
                count = conn.scalar(text(f'SELECT count(*) FROM banking.{table} WHERE tenant_id=:t'),
                                    {'t': 'BANK-001'})
                print(table, count)
            for table in ('documents', 'clauses', 'policies', 'policy_versions',
                          'sections', 'controls', 'cma_coverage'):
                count = conn.scalar(text(f'''SELECT count(*) FROM banking.{table}
                    WHERE tenant_id=:t AND dataset_id=:d'''),
                    {'t': 'BANK-001', 'd': 'DEV-CMA-C1-SEBI'})
                print('new_dataset', table, count)
            print('inventory_scopes', conn.scalar(text('''SELECT count(*)
                FROM banking.cma_development_inventory
                WHERE tenant_id=:t AND dataset_id=:d AND reconciliation_status='COMPLETE'
                AND index_status='CURRENT' '''),
                {'t': 'BANK-001', 'd': 'DEV-CMA-C1-SEBI'}))
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
