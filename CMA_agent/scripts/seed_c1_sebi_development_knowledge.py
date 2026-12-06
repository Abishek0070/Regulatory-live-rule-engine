"""Additive fictional bank knowledge for reusable C1 and SEBI-like concepts.

This creates bank policy/control evidence, never a regulatory assertion or REA rule.
"""
import argparse
import hashlib
import json
from collections import Counter
from datetime import date, datetime, timezone

from sqlalchemy import MetaData, Table, select, text
from sqlalchemy.dialects.postgresql import insert

from app.coverage import Coverage
from app.db import local_admin_engine

DATASET_ID = 'DEV-CMA-C1-SEBI'
VERSION = '1.0'
START = date(2026, 1, 1)
# Domain, stable slug, reusable concept, semantic predicate, operation, action, type.
CONCEPTS = (
    ('SECURITIES','ASBA-ONLINE','ASBA form publication','asba.form.available','PUBLISH_ASBA_FORM','PUBLISH',None),
    ('SECURITIES','ASBA-NUMBER','ASBA application numbering','asba.application_number.unique','ISSUE_ASBA_FORM','GENERATE',None),
    ('SECURITIES','PROSPECTUS','Prospectus access','issue.prospectus.online','DISCLOSE_PROSPECTUS','PUBLISH',None),
    ('SECURITIES','PAN-MATCH','Investor PAN and depository matching','investor.pan.matched','VALIDATE_INVESTOR','VERIFY',None),
    ('SECURITIES','BID-LOT','Bid lot checks','bid.lot.valid','VALIDATE_BID','VALIDATE',None),
    ('SECURITIES','FUND-BLOCK','Authorized ASBA fund blocking','asba.funds.block_authorized','BLOCK_BID_FUNDS','BLOCK',None),
    ('SECURITIES','BID-REVISION','Bid revision receipt','bid.revision.receipt_issued','REVISE_BID','RECORD',None),
    ('SECURITIES','ALLOTMENT','Registered-bid allotment check','allotment.registered_bid','ALLOT_SHARES','CHECK',None),
    ('SECURITIES','ISSUE-REPORT','Issue information reporting','issue.details.reported','REPORT_ISSUE','REPORT','REPORTING_REQUIREMENT'),
    ('SECURITISATION','DEMAT','Dematerialised note handling','note.dematerialised','ISSUE_NOTE','REQUIRE',None),
    ('SECURITISATION','TICKET','Minimum note ticket check','note.ticket_size.valid','TRANSFER_NOTE','CHECK',None),
    ('SECURITISATION','SPE','SPE operational arrangements','spe.arrangements.documented','DOCUMENT_SPE','MAINTAIN',None),
    ('SECURITISATION','AMORTISED','Amortised-value transfer exception','note.amortised_value.allowed','TRANSFER_NOTE','ALLOW',None),
    ('SECURITISATION','POOL','Asset pool eligibility','pool.asset_eligible','VALIDATE_POOL','VERIFY',None),
    ('SECURITISATION','RETENTION','Originator risk retention','originator.risk_retained','MANAGE_RISK_RETENTION','MAINTAIN',None),
    ('SECURITISATION','REPORT','Securitisation reporting','securitisation.report_submitted','REPORT_SECURITISATION','REPORT','REPORTING_REQUIREMENT'),
    ('KYC','INVESTOR-ID','Investor identification','investor.identity_verified','ONBOARD_INVESTOR','VERIFY',None),
    ('AML','SEC-MONITOR','Securities subscription monitoring','securities.subscription_monitored','MONITOR_SECURITIES','MONITOR',None),
)


def checksum(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def planned_rows(tenant):
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    meta = dict(synthetic=True, environment='DEVELOPMENT', dataset_id=DATASET_ID,
                dataset_version=VERSION)
    domains = dict.fromkeys(item[0] for item in CONCEPTS)
    for domain in domains:
        doc_id = f'DEV-C1SEBI-{domain}-SOURCE'
        topics = [item[2] for item in CONCEPTS if item[0] == domain]
        content = (f'FICTIONAL BANK DEVELOPMENT SOURCE {DATASET_ID} {VERSION}; '
                   + '; '.join(topics) + '. These are not regulatory mandates.')
        yield 'documents', dict(**meta, tenant_id=tenant, document_id=doc_id,
            document_version=1, document_title=f'Fictional {domain} policy collection',
            document_reference=doc_id, issuing_authority='Fictional Bank Development Team',
            document_type='SYNTHETIC', publication_date=START, effective_date=START,
            document_content=content, document_status='ACTIVE', document_checksum=checksum(content),
            document_uri=f'synthetic://{tenant}/{DATASET_ID}/{domain}')
    for domain, slug, topic, concept, operation, action, shared_type in CONCEPTS:
        doc_id = f'DEV-C1SEBI-{domain}-SOURCE'
        stem = f'DEV-C1SEBI-{domain}-{slug}'
        policy_id, control_id = stem + '-POL', stem + '-CTRL'
        text_value = (f'Fictional bank development procedure for {topic.lower()}. '
                      f'The bank records {concept} for operation {operation}; this is not a regulator mandate.')
        yield 'clauses', dict(**meta, tenant_id=tenant, document_id=doc_id,
            document_version=1, clause_id=slug, clause_title=topic, clause_content=text_value)
        yield 'policies', dict(**meta, tenant_id=tenant, policy_id=policy_id,
            policy_name=f'Fictional {topic} policy')
        yield 'policy_versions', dict(**meta, tenant_id=tenant, policy_id=policy_id,
            policy_version=VERSION, policy_description=text_value, policy_status='ACTIVE',
            document_id=doc_id, document_version=1, effective_from=START, updated_at=now)
        yield 'sections', dict(**meta, tenant_id=tenant, policy_id=policy_id,
            policy_version=VERSION, policy_section_id='1', section_title=topic,
            section_content=text_value)
        yield 'controls', dict(**meta, tenant_id=tenant, control_id=control_id,
            version=1, policy_id=policy_id, policy_version=VERSION, policy_section_id='1',
            control_type='MANUAL', description=f'Fictional operational control for {topic.lower()}.')
        for source_type, source_id, source_version in (
                ('POLICY', policy_id, VERSION), ('CONTROL', control_id, '1')):
            coverage = Coverage(coverage_id=f'{stem}-{source_type}-COV',tenant_id=tenant,
                source_type=source_type,source_id=source_id,source_version=source_version,
                requirement_type=shared_type or ('POLICY_REQUIREMENT' if source_type == 'POLICY'
                                                 else 'OPERATIONAL_CONTROL'),
                regulatory_domain=domain,entities=['BANK'],operations=[operation],
                predicates=[dict(concept=concept,operator='EQ',value=True)],
                action=action,scope='FICTIONAL_BANK_DEVELOPMENT',effective_from=START,
                verification_state='DEVELOPMENT_TRUSTED',development_fixture=True,**meta)
            payload=coverage.model_dump(mode='json')
            yield 'cma_coverage', dict(**meta,tenant_id=tenant,coverage_id=coverage.coverage_id,
                source_type=source_type,source_id=source_id,source_version=source_version,
                requirement_type=coverage.requirement_type,regulatory_domain=domain,
                representation=payload,verification_state='DEVELOPMENT_TRUSTED',
                development_fixture=True,effective_from=START)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--tenant',default='BANK-001')
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--dry-run',action='store_true')
    mode.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    if not args.tenant.startswith('BANK-'):
        parser.error('Explicit development BANK-* tenant required')
    counts=Counter()
    db=local_admin_engine()
    try:
        with db.begin() as conn:
            if not conn.scalar(text('SELECT 1 FROM banking.bank_profiles WHERE tenant_id=:t'),
                               {'t':args.tenant}):
                raise ValueError('Tenant does not exist')
            metadata=MetaData()
            for name,row in planned_rows(args.tenant):
                table=Table(name,metadata,schema='banking',autoload_with=conn,extend_existing=True)
                identity={column.name:row[column.name] for column in table.primary_key}
                old=conn.execute(select(table).filter_by(**identity)).mappings().first()
                if old:
                    def equivalent(key,value):
                        if key=='representation' and name=='cma_coverage':
                            return Coverage.model_validate(old[key])==Coverage.model_validate(value)
                        return old[key]==value
                    if any(not equivalent(key,value) for key,value in row.items()):
                        counts['conflicts']+=1
                        raise RuntimeError(f'Existing source differs: {name} {identity}')
                    counts['skipped']+=1
                else:
                    counts['inserted']+=1
                    if args.apply:
                        conn.execute(insert(table).values(**row))
            print(('APPLIED' if args.apply else 'DRY RUN'),dict(counts))
    finally:
        db.dispose()


if __name__=='__main__':
    main()
