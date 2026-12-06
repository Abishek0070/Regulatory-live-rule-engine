"""Add clearly marked synthetic CMA coverage for local development only."""
import json
from sqlalchemy import text
from app.coverage import Coverage
from app.db import local_admin_engine

TENANT = 'BANK-001'
DATA = [
    Coverage(coverage_id='DEV-PAYMENTS-POLICY-CASH-1', tenant_id=TENANT,
        source_type='POLICY', source_id='POL-CASH-1', source_version='1.0',
        requirement_type='POLICY_REQUIREMENT', regulatory_domain='PAYMENTS',
        operations=['TRANSFER'], scope='CASH', action='BLOCK',
        predicates=[dict(concept='txn.channel',operator='EQ',value='CASH'),
                    dict(concept='txn.amount',operator='GTE',value=50000,currency='INR'),
                    dict(concept='customer.pan_verified',operator='EQ',value=False)],
        verification_state='DEVELOPMENT_TRUSTED', development_fixture=True),
    Coverage(coverage_id='DEV-PAYMENTS-CONTROL-CASH-1', tenant_id=TENANT,
        source_type='CONTROL', source_id='CTRL-CASH-1', source_version='1',
        requirement_type='OPERATIONAL_CONTROL', regulatory_domain='PAYMENTS',
        operations=['TRANSFER'], scope='CASH', action='REVIEW',
        predicates=[dict(concept='txn.channel',operator='EQ',value='CASH')],
        verification_state='DEVELOPMENT_TRUSTED', development_fixture=True),
]


def main():
    db = local_admin_engine()
    try:
        with db.begin() as conn:
            doc = conn.execute(text('''SELECT document_content FROM banking.documents
                WHERE tenant_id=:t AND document_id='SYN-CIRC-1' AND document_version=1
                AND issuing_authority='Fictional Payments Council' '''), {'t':TENANT}).scalar_one()
            if 'Synthetic requirement: block unverified CASH transfers at or above INR 50000.' not in doc:
                raise RuntimeError('Synthetic source text changed; review coverage before provisioning')
            conn.execute(text('''INSERT INTO banking.cma_document_trust
                (tenant_id,document_id,document_version,trust_state,development_fixture,verification_note)
                VALUES(:t,'SYN-CIRC-1',1,'DEVELOPMENT_TRUSTED',true,
                'Fictional development document; never authoritative') ON CONFLICT DO NOTHING'''), {'t':TENANT})
            for record in DATA:
                if record.source_type == 'POLICY':
                    source = conn.execute(text('''SELECT section_content FROM banking.sections
                        WHERE tenant_id=:t AND policy_id=:id AND policy_version=:v AND policy_section_id='1' '''),
                        {'t':TENANT,'id':record.source_id,'v':record.source_version}).scalar_one()
                    if source not in doc:
                        raise RuntimeError('Policy coverage source disagrees with synthetic document')
                else:
                    source = conn.execute(text('''SELECT description FROM banking.controls
                        WHERE tenant_id=:t AND control_id=:id AND version=1'''),
                        {'t':TENANT,'id':record.source_id}).scalar_one()
                    if 'CASH' not in source or 'Review' not in source:
                        raise RuntimeError('Control coverage source changed')
                payload = record.model_dump(mode='json')
                conn.execute(text('''INSERT INTO banking.cma_coverage
                    (tenant_id,coverage_id,source_type,source_id,source_version,requirement_type,
                     regulatory_domain,representation,verification_state,development_fixture,effective_from,effective_to)
                    VALUES(:tenant_id,:coverage_id,:source_type,:source_id,:source_version,:requirement_type,
                     :regulatory_domain,CAST(:representation AS jsonb),:verification_state,:development_fixture,
                     :effective_from,:effective_to) ON CONFLICT DO NOTHING'''),
                    {**payload,'representation':json.dumps(payload)})
            print('Synthetic development coverage rows:',conn.scalar(text('''SELECT count(*) FROM banking.cma_coverage
                WHERE tenant_id=:t AND development_fixture'''),{'t':TENANT}))
    finally:
        db.dispose()


if __name__ == '__main__':
    main()
