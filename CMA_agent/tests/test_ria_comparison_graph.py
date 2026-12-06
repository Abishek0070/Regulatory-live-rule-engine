"""Controlled synthetic proof through the real generic LangGraph nodes."""
import pytest
from app.coverage import Coverage
from app.ria_normalization import NormalizedObligation
from app import ria_workflow
from app.provenance import demo_assertion
from app.kb import checksum


class Rows:
    def __init__(self, rows=()):
        self.rows = list(rows)

    def all(self):
        return self.rows

    def scalars(self):
        return self.rows

    def __iter__(self):
        return iter(self.rows)


class Snapshot:
    def __init__(self, coverage):
        self.coverage = coverage

    def scalar(self, statement, params):
        if 'SELECT count(*)' in str(statement):
            return 0  # complete controlled source inventory
        return True  # tenant reader and exact source identity in this fixture

    def execute(self, statement, params):
        sql = str(statement)
        if 'banking.cma_coverage' in sql:
            return Rows([item.model_dump(mode='json') for item in self.coverage])
        return Rows()


def normalized(threshold):
    return NormalizedObligation(requirement_type='POLICY_REQUIREMENT',
        regulatory_domain='INVESTMENT', affected_entities=['RETAIL'],
        affected_operations=['BID'], applicability='PRIMARY_MARKET',
        conditions=[dict(field='bid.amount',operator='LTE',value=threshold,
                         currency='INR',source_excerpt='synthetic bid limit')],
        condition_logic='AND', extraction_confidence='HIGH', normalization_status='COMPLETE')


def coverage(threshold):
    return Coverage(coverage_id='synthetic-policy',tenant_id='BANK-001',source_type='POLICY',
        source_id='policy-a',source_version='1',requirement_type='POLICY_REQUIREMENT',
        regulatory_domain='INVESTMENT',entities=['RETAIL'],operations=['BID'],
        scope='PRIMARY_MARKET',predicates=[dict(concept='bid.amount',operator='LTE',
        value=threshold,currency='INR')],verification_state='DEVELOPMENT_TRUSTED',
        development_fixture=True)


@pytest.mark.parametrize('existing,provenance,expected,gap', [
    (100000,True,'FULL',None),
    (50000,True,'PARTIAL','THRESHOLD_MISMATCH'),
    (None,True,'NEW',None),
    (100000,False,'HUMAN_REVIEW',None),
])
def test_graph_classifies_only_from_trusted_structured_proof(monkeypatch,existing,provenance,expected,gap):
    monkeypatch.setenv('CMA_MODE','local-secure')
    monkeypatch.setenv('CMA_CONSOLE_MODE','loopback-demo')
    monkeypatch.setenv('CMA_DEVELOPMENT_EVIDENCE','1')
    monkeypatch.setattr(ria_workflow,'verify_index',lambda *_: True)
    monkeypatch.setattr(ria_workflow,'search',lambda *_args,**_kwargs: [])
    monkeypatch.setattr(ria_workflow,'normalize',lambda *_: normalized(100000))
    records = [coverage(existing)] if existing is not None else []
    graph = ria_workflow.workflow(Snapshot(records),'BANK-001')
    document={'regulator':'Synthetic Authority','source_url':'https://example.invalid/development'}
    obligation={'obligation_id':'synthetic-obligation','statement':'synthetic bid limit'}
    ria={'job_id':'synthetic-job','document':document,'obligations':[obligation]}
    state = graph.invoke(dict(tenant='BANK-001',document=document,ria_source=ria,
        upstream_provenance=demo_assertion(ria) if provenance else None,
        obligation=obligation,
        all_obligations=[],obligation_index=1))
    assert state['classification'] == expected
    assert state['comparison_completed'] is (expected != 'HUMAN_REVIEW')
    if gap:
        assert state['comparisons'][0]['gaps'][0]['gap_type'] == gap
    if expected == 'HUMAN_REVIEW':
        assert 'UPSTREAM_RIA_PROVENANCE_MISSING' in state['comparison_blockers']


def test_ria_attested_graph_needs_no_local_regulatory_document(monkeypatch):
    monkeypatch.setenv('CMA_MODE','local-secure')
    monkeypatch.delenv('CMA_CONSOLE_MODE',raising=False)
    monkeypatch.setattr(ria_workflow,'verify_index',lambda *_: True)
    monkeypatch.setattr(ria_workflow,'search',lambda *_args,**_kwargs: [])
    monkeypatch.setattr(ria_workflow,'normalize',lambda *_: normalized(100000))
    verified = coverage(100000).model_copy(update={
        'verification_state':'VERIFIED','development_fixture':False})
    document={'regulator':'Synthetic Authority','source_url':'https://example.invalid/reference'}
    obligation={'obligation_id':'synthetic-obligation','statement':'synthetic bid limit'}
    ria={'job_id':'synthetic-job','document':document,'obligations':[obligation]}
    assertion={'mode':'RIA_VERIFIED','source_agent':'RIA','verification_status':'VERIFIED',
               'ria_artifact_sha256':checksum(ria),'ria_job_id':ria['job_id']}
    graph=ria_workflow.workflow(Snapshot([verified]),'BANK-001')
    state=graph.invoke(dict(tenant='BANK-001',document=document,ria_source=ria,
        upstream_provenance=assertion,obligation=obligation,all_obligations=[],obligation_index=1))
    assert state['evidence_trust']=='RIA_VERIFIED'
    assert state['classification']=='FULL'
    assert state['comparison_completed']


def test_conflicting_applicable_coverage_requires_review(monkeypatch):
    monkeypatch.setenv('CMA_MODE','local-secure')
    monkeypatch.setenv('CMA_CONSOLE_MODE','loopback-demo')
    monkeypatch.setenv('CMA_DEVELOPMENT_EVIDENCE','1')
    monkeypatch.setattr(ria_workflow,'verify_index',lambda *_: True)
    monkeypatch.setattr(ria_workflow,'search',lambda *_args,**_kwargs: [])
    monkeypatch.setattr(ria_workflow,'normalize',lambda *_: normalized(100000))
    other = coverage(50000).model_copy(update={'coverage_id':'conflicting-policy'})
    document={'regulator':'Synthetic Authority','source_url':'https://example.invalid/development'}
    obligation={'obligation_id':'synthetic-obligation','statement':'synthetic bid limit'}
    ria={'job_id':'synthetic-job','document':document,'obligations':[obligation]}
    state=ria_workflow.workflow(Snapshot([coverage(100000),other]),'BANK-001').invoke(
        dict(tenant='BANK-001',document=document,ria_source=ria,
             upstream_provenance=demo_assertion(ria),obligation=obligation,
             all_obligations=[],obligation_index=1))
    assert state['classification']=='HUMAN_REVIEW'
    assert 'CONFLICTING_COVERAGE' in state['comparison_blockers']


def test_grounding_failure_is_distinct_from_provider_outage(monkeypatch):
    monkeypatch.setenv('CMA_MODE','local-secure')
    monkeypatch.setenv('CMA_CONSOLE_MODE','loopback-demo')
    monkeypatch.setattr(ria_workflow,'verify_index',lambda *_: True)
    monkeypatch.setattr(ria_workflow,'search',lambda *_args,**_kwargs: [])
    def invalid(*_):
        raise ValueError('Ungrounded source excerpt')
    monkeypatch.setattr(ria_workflow,'normalize',invalid)
    document={'regulator':'Synthetic Authority','source_url':'https://example.invalid/development'}
    obligation={'obligation_id':'synthetic-obligation','statement':'synthetic bid limit'}
    ria={'job_id':'synthetic-job','document':document,'obligations':[obligation]}
    state=ria_workflow.workflow(Snapshot([]),'BANK-001').invoke(
        dict(tenant='BANK-001',document=document,ria_source=ria,
             upstream_provenance=demo_assertion(ria),obligation=obligation,
             all_obligations=[],obligation_index=1))
    assert state['classification']=='HUMAN_REVIEW'
    assert 'NORMALIZATION_GROUNDING_INVALID' in state['comparison_blockers']


def test_reporting_full_requires_both_policy_and_control_proof(monkeypatch):
    monkeypatch.setenv('CMA_MODE','local-secure')
    monkeypatch.setenv('CMA_CONSOLE_MODE','loopback-demo')
    monkeypatch.setenv('CMA_DEVELOPMENT_EVIDENCE','1')
    monkeypatch.setattr(ria_workflow,'verify_index',lambda *_: True)
    monkeypatch.setattr(ria_workflow,'search',lambda *_args,**_kwargs: [])
    monkeypatch.setattr(ria_workflow,'normalize',lambda *_: normalized(100000).model_copy(
        update={'requirement_type':'REPORTING_REQUIREMENT'}))
    policy=coverage(100000).model_copy(update={'requirement_type':'REPORTING_REQUIREMENT'})
    document={'regulator':'Synthetic Authority','source_url':'https://example.invalid/development'}
    obligation={'obligation_id':'synthetic-obligation','statement':'synthetic bid limit'}
    ria={'job_id':'synthetic-job','document':document,'obligations':[obligation]}
    state=ria_workflow.workflow(Snapshot([policy]),'BANK-001').invoke(
        dict(tenant='BANK-001',document=document,ria_source=ria,
             upstream_provenance=demo_assertion(ria),obligation=obligation,
             all_obligations=[],obligation_index=1))
    assert state['classification']=='HUMAN_REVIEW'
    assert 'REQUIRED_REPOSITORY_COVERAGE_MISSING' in state['comparison_blockers']
