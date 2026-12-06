"""Additive fictional bank evidence for concepts present in original RIA inputs.

No original input, regulatory obligation, live rule, or approval state is changed.
"""
import argparse
from collections import Counter
from datetime import date, datetime, timezone

from sqlalchemy import MetaData, Table, select, text
from sqlalchemy.dialects.postgresql import insert

from app.coverage import Coverage
from app.db import local_admin_engine
from scripts.seed_c1_sebi_development_knowledge import checksum

DATASET_ID = 'DEV-CMA-ORIGINAL-RIA'
VERSION = '1.0'
START = date(2020, 1, 1)
# Stable, reusable bank capabilities. These are bank-side fictional facts only.
CONCEPTS = (
    ('ASBA-FORM', 'ASBA form website publication', 'PUBLISH_ASBA_FORM', 'PUBLISH',
     [('asba.form.lead_days', 'GTE', 0, 'days')]),
    ('PROSPECTUS', 'Online prospectus access', 'PROVIDE_PROSPECTUS_ACCESS', 'PROVIDE_ACCESS', []),
    ('ASBA-NUMBER', 'Unique ASBA form numbering', 'NUMBER_ASBA_FORM', 'GENERATE', []),
    ('BID-AMOUNT', 'Bid amount validation', 'VALIDATE_BID_AMOUNT', 'VALIDATE', []),
    ('ISSUE-REPORT', 'Public issue information reporting', 'REPORT_ISSUE', 'REPORT', []),
    ('PAN-CHECK', 'Investor PAN matching', 'VERIFY_INVESTOR_PAN', 'VERIFY', []),
)


def planned_rows(tenant, version=VERSION):
    if version != VERSION:
        raise ValueError('Unknown dataset version; create a new reviewed seed for changes')
    meta = dict(synthetic=True, environment='DEVELOPMENT', dataset_id=DATASET_ID,
                dataset_version=version)
    document_id = 'DEV-ORIG-SECURITIES-SOURCE'
    content = ('FICTIONAL BANK DEVELOPMENT POLICY COLLECTION. Operational capabilities: '
               + '; '.join(item[1] for item in CONCEPTS)
               + '. These are not SEBI requirements or real bank assertions.')
    yield 'documents', dict(**meta, tenant_id=tenant, document_id=document_id,
        document_version=1, document_title='Fictional securities procedures',
        document_reference=document_id, issuing_authority='Fictional Bank Development Team',
        document_type='SYNTHETIC', publication_date=START, effective_date=START,
        document_content=content, document_status='ACTIVE', document_checksum=checksum(content),
        document_uri=f'synthetic://{tenant}/{DATASET_ID}/SECURITIES')
    for slug, topic, operation, action, terms in CONCEPTS:
        stem = f'DEV-ORIG-SEC-{slug}'
        policy_id, control_id = stem + '-POL', stem + '-CTRL'
        description = (f'Fictional BANK-001 securities procedure for {topic.lower()}. '
                       f'The operational control performs {operation} with action {action}. '
                       + (f'Current publication lead time is {terms[0][2]} days. '
                          if terms else '')
                       + 'This is development data, not a regulator mandate.')
        yield 'clauses', dict(**meta, tenant_id=tenant, document_id=document_id,
            document_version=1, clause_id=slug, clause_title=topic,
            clause_content=description)
        yield 'policies', dict(**meta, tenant_id=tenant, policy_id=policy_id,
            policy_name=f'Fictional {topic} policy')
        yield 'policy_versions', dict(**meta, tenant_id=tenant, policy_id=policy_id,
            policy_version=version, policy_description=description, policy_status='ACTIVE',
            document_id=document_id, document_version=1, effective_from=START,
            effective_to=None, updated_at=datetime(2020, 1, 1, tzinfo=timezone.utc))
        yield 'sections', dict(**meta, tenant_id=tenant, policy_id=policy_id,
            policy_version=version, policy_section_id='1', section_title=topic,
            section_content=description)
        yield 'controls', dict(**meta, tenant_id=tenant, control_id=control_id,
            version=1, policy_id=policy_id, policy_version=version, policy_section_id='1',
            control_type='MANUAL', description=description)
        predicates = [dict(concept=concept, operator=operator, value=value, unit=unit)
                      for concept, operator, value, unit in terms]
        for kind, source_id, source_version, requirement_type in (
                ('POLICY', policy_id, version, 'POLICY_REQUIREMENT'),
                ('CONTROL', control_id, '1', 'OPERATIONAL_CONTROL')):
            coverage = Coverage(coverage_id=f'{stem}-{kind}-COV', tenant_id=tenant,
                source_type=kind, source_id=source_id, source_version=source_version,
                requirement_type=requirement_type, regulatory_domain='SECURITIES',
                entities=['Stock exchanges'], operations=[operation], predicates=predicates,
                action=action, scope=None, exceptions=[], effective_from=START,
                effective_to=None, verification_state='DEVELOPMENT_TRUSTED',
                development_fixture=True, **meta)
            yield 'cma_coverage', dict(**meta, tenant_id=tenant,
                coverage_id=coverage.coverage_id, source_type=kind, source_id=source_id,
                source_version=source_version, requirement_type=requirement_type,
                regulatory_domain='SECURITIES', representation=coverage.model_dump(mode='json'),
                verification_state='DEVELOPMENT_TRUSTED', development_fixture=True,
                effective_from=START, effective_to=None)
    spe_doc = 'DEV-ORIG-SECURITISATION-SOURCE'
    spe_description = ('FICTIONAL BANK DEVELOPMENT SPE agreement procedure. The originator '
        'requires the SPE to arrange registrar and depository servicing. The agreement does '
        'not establish a minimum-ticket validation term. This is not a regulator mandate.')
    yield 'documents', dict(**meta, tenant_id=tenant, document_id=spe_doc,
        document_version=1, document_title='Fictional SPE contract procedures',
        document_reference=spe_doc, issuing_authority='Fictional Bank Development Team',
        document_type='SYNTHETIC', publication_date=START, effective_date=START,
        document_content=spe_description, document_status='ACTIVE',
        document_checksum=checksum(spe_description),
        document_uri=f'synthetic://{tenant}/{DATASET_ID}/SECURITISATION')
    policy_id, control_id = 'DEV-ORIG-SPE-ARRANGEMENTS-POL', 'DEV-ORIG-SPE-ARRANGEMENTS-CTRL'
    yield 'clauses', dict(**meta, tenant_id=tenant, document_id=spe_doc,
        document_version=1, clause_id='ARRANGEMENTS', clause_title='SPE agreement arrangements',
        clause_content=spe_description)
    yield 'policies', dict(**meta, tenant_id=tenant, policy_id=policy_id,
        policy_name='Fictional SPE agreement policy')
    yield 'policy_versions', dict(**meta, tenant_id=tenant, policy_id=policy_id,
        policy_version=version, policy_description=spe_description, policy_status='ACTIVE',
        document_id=spe_doc, document_version=1, effective_from=START,
        effective_to=None, updated_at=datetime(2020, 1, 1, tzinfo=timezone.utc))
    yield 'sections', dict(**meta, tenant_id=tenant, policy_id=policy_id,
        policy_version=version, policy_section_id='1', section_title='SPE arrangements',
        section_content=spe_description)
    yield 'controls', dict(**meta, tenant_id=tenant, control_id=control_id,
        version=1, policy_id=policy_id, policy_version=version, policy_section_id='1',
        control_type='MANUAL', description=spe_description)
    for kind, source_id, source_version, requirement_type in (
            ('POLICY', policy_id, version, 'POLICY_REQUIREMENT'),
            ('CONTROL', control_id, '1', 'CONTRACTUAL_CONTROL')):
        coverage = Coverage(coverage_id=f'DEV-ORIG-SPE-ARRANGEMENTS-{kind}-COV',
            tenant_id=tenant, source_type=kind, source_id=source_id,
            source_version=source_version, requirement_type=requirement_type,
            regulatory_domain='SECURITISATION', entities=['originator'],
            operations=['MAINTAIN_SPE_AGREEMENT'],
            predicates=[dict(concept='spe.agreement.requires_arrangements',
                             operator='EQ', value=True)],
            action='REQUIRE_ARRANGEMENTS', scope=None, exceptions=[],
            effective_from=START, effective_to=None,
            verification_state='DEVELOPMENT_TRUSTED', development_fixture=True, **meta)
        yield 'cma_coverage', dict(**meta, tenant_id=tenant,
            coverage_id=coverage.coverage_id, source_type=kind, source_id=source_id,
            source_version=source_version, requirement_type=requirement_type,
            regulatory_domain='SECURITISATION', representation=coverage.model_dump(mode='json'),
            verification_state='DEVELOPMENT_TRUSTED', development_fixture=True,
            effective_from=START, effective_to=None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--tenant', default='BANK-001')
    parser.add_argument('--dataset-version', default=VERSION)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--dry-run', action='store_true')
    mode.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if not args.tenant.startswith('BANK-'):
        parser.error('Explicit BANK-* development tenant required')
    counts = Counter()
    engine = local_admin_engine()
    try:
        with engine.begin() as conn:
            if not conn.scalar(text('SELECT 1 FROM banking.bank_profiles WHERE tenant_id=:t'),
                               {'t': args.tenant}):
                raise ValueError('Tenant does not exist')
            metadata = MetaData()
            for name, row in planned_rows(args.tenant, args.dataset_version):
                table = Table(name, metadata, schema='banking', autoload_with=conn,
                              extend_existing=True)
                identity = {column.name: row[column.name] for column in table.primary_key}
                old = conn.execute(select(table).filter_by(**identity)).mappings().first()
                if old:
                    def equivalent(key, value):
                        if key == 'representation' and name == 'cma_coverage':
                            return Coverage.model_validate(old[key]) == Coverage.model_validate(value)
                        return old[key] == value
                    if any(not equivalent(key, value) for key, value in row.items()):
                        raise RuntimeError(f'Existing development record conflicts: {name} {identity}')
                    counts['skipped'] += 1
                else:
                    counts['inserted'] += 1
                    if args.apply:
                        conn.execute(insert(table).values(**row))
        print('APPLIED' if args.apply else 'DRY RUN', dict(counts))
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
