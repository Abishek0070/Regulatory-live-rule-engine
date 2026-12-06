"""Read-only BANK-001 development evidence counts."""
from sqlalchemy import text
from app.db import local_admin_engine

DATASET_ID = 'DEV-CMA-ORIGINAL-RIA'


def main():
    engine = local_admin_engine()
    try:
        with engine.connect() as conn:
            for table in ('documents', 'clauses', 'policies', 'policy_versions',
                          'sections', 'controls', 'cma_coverage'):
                scoped = conn.scalar(text(f'''SELECT count(*) FROM banking.{table}
                    WHERE tenant_id=:t AND dataset_id=:d'''),
                    {'t': 'BANK-001', 'd': DATASET_ID})
                total = conn.scalar(text(f'''SELECT count(*) FROM banking.{table}
                    WHERE tenant_id=:t'''), {'t': 'BANK-001'})
                print(table, 'dataset', scoped, 'tenant_total', total)
            for table in ('rules', 'obligations', 'chunks'):
                print(table, 'tenant_total', conn.scalar(text(
                    f'SELECT count(*) FROM banking.{table} WHERE tenant_id=:t'),
                    {'t': 'BANK-001'}))
            print('complete_manifests', conn.scalar(text('''SELECT count(*) FROM
                banking.cma_development_inventory WHERE tenant_id=:t AND dataset_id=:d
                AND reconciliation_status='COMPLETE' AND index_status='CURRENT' '''),
                {'t': 'BANK-001', 'd': DATASET_ID}))
            print('database_sessions', list(conn.execute(text('''SELECT coalesce(state,'unknown'),
                count(*) FROM pg_stat_activity WHERE datname=current_database()
                GROUP BY 1 ORDER BY 1'''))))
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
