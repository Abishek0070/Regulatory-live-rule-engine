"""Additive fictional banking knowledge; never provisions authoritative rules.

Run with --dry-run before --apply. Existing rows are immutable: a changed row is
reported as a conflict and aborts the transaction rather than being overwritten.
"""
import argparse
import hashlib
import json
from datetime import date, datetime, timezone

from sqlalchemy import MetaData, Table, select, text
from sqlalchemy.dialects.postgresql import insert

from app.coverage import Coverage
from app.db import local_admin_engine

DATASET_ID = 'DEV-CMA-MULTIDOMAIN'
VERSION = '1.0'
START = date(2026, 1, 1)
DOMAINS = {
    'KYC': ('identity verification', 'customer onboarding', 'due diligence', 'identity refresh', 'beneficial ownership'),
    'AML': ('transaction monitoring', 'alert triage', 'suspicious activity escalation', 'case review', 'watchlist screening'),
    'PAYMENTS': ('payment validation', 'transfer authorization', 'payment limits', 'beneficiary review', 'payment exceptions'),
    'CARDS': ('card authorization', 'merchant restrictions', 'card limits', 'card dispute review', 'cardholder verification'),
    'DEPOSITS': ('account restrictions', 'deposit handling', 'withdrawal review', 'account closure', 'deposit exceptions'),
    'LENDING': ('loan eligibility', 'collateral review', 'repayment monitoring', 'loan disclosures', 'delinquency escalation'),
    'SECURITIES': ('investor eligibility', 'bid validation', 'allotment review', 'settlement checks', 'investor disclosures'),
    'CUSTOMER_PROTECTION': ('complaint intake', 'complaint escalation', 'customer disclosures', 'consent handling', 'resolution tracking'),
    'DATA_PRIVACY': ('data access', 'data retention', 'consent records', 'data transfer review', 'deletion requests'),
    'OPERATIONAL_RISK': ('incident reporting', 'control escalation', 'risk assessment', 'recovery testing', 'issue remediation'),
}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def planned_rows(tenant):
    """Every source is linked to one fictional provenance document and policy section."""
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    meta = dict(synthetic=True, environment='DEVELOPMENT', dataset_id=DATASET_ID,
                dataset_version=VERSION)
    for domain, topics in DOMAINS.items():
        doc_id = f'DEV-CMA-{domain}-SOURCE'
        content = f'FICTIONAL DEVELOPMENT DATASET {DATASET_ID} {VERSION}. ' + '; '.join(topics)
        yield 'documents', dict(**meta, tenant_id=tenant, document_id=doc_id, document_version=1,
            document_title=f'Fictional {domain} development source', document_reference=doc_id,
            issuing_authority='Fictional Bank Development Team', document_type='SYNTHETIC',
            publication_date=START, effective_date=START, document_content=content,
            document_status='ACTIVE', document_checksum=digest(content),
            document_uri=f'synthetic://{tenant}/{DATASET_ID}/{domain}')
        for number, topic in enumerate(topics, 1):
            stem = f'DEV-CMA-{domain}-{number:02d}'
            clause = f'Fictional bank {domain} requirement to maintain {topic}; development example only.'
            policy_id, control_id = stem + '-POL', stem + '-CTRL'
            yield 'clauses', dict(**meta, tenant_id=tenant, document_id=doc_id, document_version=1,
                clause_id=str(number), clause_title=topic.title(), clause_content=clause)
            yield 'policies', dict(**meta, tenant_id=tenant, policy_id=policy_id,
                policy_name=f'Fictional {domain} {topic} policy')
            yield 'policy_versions', dict(**meta, tenant_id=tenant, policy_id=policy_id,
                policy_version=VERSION, policy_description=clause, policy_status='ACTIVE',
                document_id=doc_id, document_version=1, effective_from=START,
                updated_at=now)
            yield 'sections', dict(**meta, tenant_id=tenant, policy_id=policy_id,
                policy_version=VERSION, policy_section_id='1', section_title=topic.title(),
                section_content=clause)
            yield 'controls', dict(**meta, tenant_id=tenant, control_id=control_id, version=1,
                policy_id=policy_id, policy_version=VERSION, policy_section_id='1',
                control_type='MANUAL', description=f'Fictional operational control: review {topic}.')
            for kind, source_id, source_version in (
                    ('POLICY', policy_id, VERSION), ('CONTROL', control_id, '1')):
                coverage = Coverage(coverage_id=f'{stem}-{kind}-COV', tenant_id=tenant,
                    source_type=kind, source_id=source_id, source_version=source_version,
                    requirement_type='POLICY_REQUIREMENT' if kind == 'POLICY' else 'OPERATIONAL_CONTROL',
                    regulatory_domain=domain, entities=['BANK'], operations=[topic.upper().replace(' ', '_')],
                    predicates=[dict(concept=f'dev.{domain.lower()}.{number:02d}.implemented',
                                     operator='EQ', value=True)],
                    action='MAINTAIN', scope='FICTIONAL_BANK_DEVELOPMENT',
                    effective_from=START, verification_state='DEVELOPMENT_TRUSTED',
                    development_fixture=True, **meta)
                payload = coverage.model_dump(mode='json')
                yield 'cma_coverage', dict(**meta, tenant_id=tenant, coverage_id=coverage.coverage_id,
                    source_type=kind, source_id=source_id, source_version=source_version,
                    requirement_type=coverage.requirement_type, regulatory_domain=domain,
                    representation=payload, verification_state='DEVELOPMENT_TRUSTED',
                    development_fixture=True, effective_from=START)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--tenant', default='BANK-001')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--dry-run', action='store_true')
    mode.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if not args.tenant.startswith('BANK-'):
        parser.error('Development tenant must be an explicit BANK-* tenant')
    counts = {'inserted': 0, 'skipped': 0, 'conflicts': 0}
    engine = local_admin_engine()
    try:
        with engine.begin() as conn:
            if not conn.scalar(text('SELECT 1 FROM banking.bank_profiles WHERE tenant_id=:t'), {'t': args.tenant}):
                raise ValueError('Tenant must already exist')
            metadata = MetaData()
            for name, row in planned_rows(args.tenant):
                table = Table(name, metadata, schema='banking', autoload_with=conn, extend_existing=True)
                identity = {column.name: row[column.name] for column in table.primary_key}
                existing = conn.execute(select(table).filter_by(**identity)).mappings().first()
                if existing:
                    def equivalent(key, value):
                        if key == 'representation' and name == 'cma_coverage':
                            return (Coverage.model_validate(existing[key]).model_dump(mode='json') ==
                                    Coverage.model_validate(value).model_dump(mode='json'))
                        return existing[key] == value
                    if any(not equivalent(key, value) for key, value in row.items()):
                        counts['conflicts'] += 1
                        raise RuntimeError(f'Existing {name} source differs: {identity}')
                    counts['skipped'] += 1
                else:
                    counts['inserted'] += 1
                    if args.apply:
                        conn.execute(insert(table).values(**row))
            if args.dry_run:
                print('DRY RUN; no records written', counts)
            else:
                print('APPLIED', counts)
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
