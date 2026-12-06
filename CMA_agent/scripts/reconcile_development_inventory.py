"""Persist reconciliation of the explicitly fictional CMA dataset scope."""
import argparse
import json
from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import text

from app.db import local_admin_engine
from app.kb import verify_index
from scripts import (seed_multidomain_knowledge, seed_c1_sebi_development_knowledge,
                     seed_original_ria_coverage)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--tenant', default='BANK-001')
    parser.add_argument('--dataset', choices=('multidomain', 'c1-sebi', 'original-ria'),
                        default='multidomain')
    args = parser.parse_args()
    seed = {'multidomain': seed_multidomain_knowledge,
            'c1-sebi': seed_c1_sebi_development_knowledge,
            'original-ria': seed_original_ria_coverage}[args.dataset]
    DATASET_ID, VERSION = seed.DATASET_ID, seed.VERSION
    expected = defaultdict(list)
    for table, row in seed.planned_rows(args.tenant):
        if table == 'cma_coverage':
            expected[(row['regulatory_domain'], row['source_type'])].append(row)
    engine = local_admin_engine()
    try:
        with engine.begin() as conn:
            indexed = verify_index(conn, args.tenant)
            for (domain, kind), rows in expected.items():
                missing = []
                for row in rows:
                    source_table, identity, version = {
                        'POLICY': ('policy_versions', 'policy_id', 'policy_version'),
                        'CONTROL': ('controls', 'control_id', 'version'),
                    }[kind]
                    source = conn.scalar(text(f'''SELECT 1 FROM banking.{source_table}
                        WHERE tenant_id=:t AND {identity}=:id AND {version}=:v
                        AND synthetic AND environment='DEVELOPMENT'
                        AND dataset_id=:d AND dataset_version=:dv'''),
                        {'t': args.tenant, 'id': row['source_id'],
                         'v': row['source_version'] if kind == 'POLICY' else int(row['source_version']),
                         'd': DATASET_ID, 'dv': VERSION})
                    if source and kind == 'POLICY':
                        source = conn.scalar(text('''SELECT 1 FROM banking.policy_versions
                            WHERE tenant_id=:t AND policy_id=:id AND policy_version=:v
                            AND policy_status='ACTIVE' AND effective_from<=CURRENT_DATE
                            AND (effective_to IS NULL OR CURRENT_DATE<effective_to)'''),
                            {'t': args.tenant, 'id': row['source_id'],
                             'v': row['source_version']})
                    elif source and kind == 'CONTROL':
                        source = conn.scalar(text('''SELECT 1 FROM banking.controls c
                            JOIN banking.policy_versions p ON p.tenant_id=c.tenant_id
                            AND p.policy_id=c.policy_id AND p.policy_version=c.policy_version
                            WHERE c.tenant_id=:t AND c.control_id=:id AND c.version=:v
                            AND p.policy_status='ACTIVE' AND p.effective_from<=CURRENT_DATE
                            AND (p.effective_to IS NULL OR CURRENT_DATE<p.effective_to)'''),
                            {'t': args.tenant, 'id': row['source_id'],
                             'v': int(row['source_version'])})
                    coverage = conn.scalar(text('''SELECT 1 FROM banking.cma_coverage
                        WHERE tenant_id=:t AND coverage_id=:c AND source_type=:k
                        AND source_id=:id AND source_version=:v AND development_fixture
                        AND synthetic AND environment='DEVELOPMENT'
                        AND dataset_id=:d AND dataset_version=:dv'''),
                        {'t': args.tenant, 'c': row['coverage_id'], 'k': kind,
                         'id': row['source_id'], 'v': row['source_version'],
                         'd': DATASET_ID, 'dv': VERSION})
                    if not source or not coverage:
                        missing.append(row['source_id'])
                if args.dataset in ('c1-sebi', 'original-ria'):
                    document_id = (f'DEV-C1SEBI-{domain}-SOURCE' if args.dataset == 'c1-sebi'
                                   else f'DEV-ORIG-{domain}-SOURCE')
                    if kind == 'POLICY':
                        actual_sources = set(conn.execute(text('''SELECT policy_id
                            FROM banking.policy_versions WHERE tenant_id=:t
                            AND dataset_id=:d AND dataset_version=:dv
                            AND document_id=:doc'''),
                            {'t': args.tenant, 'd': DATASET_ID, 'dv': VERSION,
                             'doc': document_id}).scalars())
                    else:
                        actual_sources = set(conn.execute(text('''SELECT c.control_id
                            FROM banking.controls c JOIN banking.policy_versions p
                            ON p.tenant_id=c.tenant_id AND p.policy_id=c.policy_id
                            AND p.policy_version=c.policy_version
                            WHERE c.tenant_id=:t AND c.dataset_id=:d
                            AND c.dataset_version=:dv AND p.document_id=:doc'''),
                            {'t': args.tenant, 'd': DATASET_ID, 'dv': VERSION,
                             'doc': document_id}).scalars())
                    actual_coverage = set(conn.execute(text('''SELECT source_id
                        FROM banking.cma_coverage WHERE tenant_id=:t AND dataset_id=:d
                        AND dataset_version=:dv AND regulatory_domain=:domain
                        AND source_type=:kind'''),
                        {'t': args.tenant, 'd': DATASET_ID, 'dv': VERSION,
                         'domain': domain, 'kind': kind}).scalars())
                    expected_ids = {row['source_id'] for row in rows}
                    missing.extend(sorted((actual_sources ^ expected_ids) |
                                          (actual_coverage ^ expected_ids)))
                status = 'COMPLETE' if not missing and indexed else 'INCOMPLETE'
                conn.execute(text('''INSERT INTO banking.cma_development_inventory
                    (tenant_id,dataset_id,dataset_version,regulatory_domain,source_type,
                     source_count,coverage_count,missing_source_ids,reconciliation_status,
                     index_status,provenance,reconciled_at)
                    VALUES (:t,:d,:v,:domain,:kind,:n,:covered,CAST(:missing AS jsonb),
                            :status,:index,:provenance,:at)
                    ON CONFLICT (tenant_id,dataset_id,dataset_version,regulatory_domain,source_type)
                    DO UPDATE SET source_count=excluded.source_count,
                      coverage_count=excluded.coverage_count,
                      missing_source_ids=excluded.missing_source_ids,
                      reconciliation_status=excluded.reconciliation_status,
                      index_status=excluded.index_status,reconciled_at=excluded.reconciled_at'''),
                    {'t': args.tenant, 'd': DATASET_ID, 'v': VERSION, 'domain': domain,
                     'kind': kind, 'n': len(rows),
                     'covered': len({row['source_id'] for row in rows} - set(missing)),
                     'missing': json.dumps(missing), 'status': status,
                     'index': 'CURRENT' if indexed else 'UNVERIFIED',
                     'provenance': 'FICTIONAL DEVELOPMENT DATASET; synthetic scope only',
                     'at': datetime.now(timezone.utc)})
                print(domain, kind, status,
                      f"{len({row['source_id'] for row in rows} - set(missing))}/{len(rows)}")
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
