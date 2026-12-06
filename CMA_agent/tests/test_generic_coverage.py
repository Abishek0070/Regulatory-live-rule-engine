"""Evidence-based CMA predicate semantics, independent of RAG scores and REA DSL."""
from datetime import date
from app.coverage import Coverage, Requirement, RetrievalCompleteness, canonicalize, classify_results, compare


def _requirement(value=100000):
    return Requirement(requirement_type='POLICY_REQUIREMENT', regulatory_domain='INVESTMENT',
        entities=['RETAIL'], operations=['BID'], scope='PRIMARY_MARKET',
        predicates=[dict(concept='bid.amount', operator='LTE', value=value, currency='INR')])


def _coverage(value=100000):
    return Coverage(**_requirement(value).model_dump(), coverage_id='dev-policy',
        tenant_id='BANK-001', source_type='POLICY', source_id='policy-a', source_version='1',
        verification_state='DEVELOPMENT_TRUSTED', development_fixture=True)


def test_full_and_partial_threshold():
    full = compare(_requirement(), _coverage(), tenant='BANK-001', trust='DEVELOPMENT_TRUSTED')
    assert full.outcome == 'COVERED' and full.coverage_id == 'dev-policy' and not full.gaps
    partial = compare(_requirement(50000), _coverage(), tenant='BANK-001', trust='DEVELOPMENT_TRUSTED')
    assert partial.outcome == 'PARTIALLY_COVERED'
    assert partial.gaps[0].gap_type == 'THRESHOLD_MISMATCH'
    assert partial.gaps[0].required == 50000 and partial.gaps[0].existing == 100000


def test_stricter_threshold_requires_explicit_permission():
    requirement = _requirement(100000).model_copy(update={'threshold_policy':'AT_LEAST_AS_STRICT'})
    assert compare(requirement, _coverage(50000), tenant='BANK-001',
                   trust='DEVELOPMENT_TRUSTED').outcome == 'COVERED'
    assert compare(_requirement(100000), _coverage(50000), tenant='BANK-001',
                   trust='DEVELOPMENT_TRUSTED').outcome == 'PARTIALLY_COVERED'
    assert compare(requirement, _coverage(150000), tenant='BANK-001',
                   trust='DEVELOPMENT_TRUSTED').outcome == 'PARTIALLY_COVERED'


def test_unrelated_same_domain_coverage_is_not_partial():
    requirement = Requirement.model_validate({**_requirement().model_dump(),
        'operations':['SETTLEMENT'],
        'predicates':[{'concept':'settlement.completed','operator':'EQ','value':True}]})
    assert compare(requirement, _coverage(), tenant='BANK-001',
                   trust='DEVELOPMENT_TRUSTED').outcome == 'NOT_COVERED'


def test_effective_period_scope_and_multiple_material_conditions():
    base = _coverage().model_copy(update={'effective_from':date(2026,1,1),
        'effective_to':date(2027,1,1)})
    expired = Requirement.model_validate({**_requirement().model_dump(),
        'effective_on':'2027-01-01'})
    assert compare(expired,base,tenant='BANK-001',trust='DEVELOPMENT_TRUSTED').outcome == 'NOT_COVERED'
    mixed = Requirement.model_validate({**_requirement().model_dump(),
        'predicates':[{'concept':'bid.amount','operator':'LTE','value':100000,'currency':'INR'},
                      {'concept':'bid.approved','operator':'EQ','value':True}]})
    result=compare(mixed,base,tenant='BANK-001',trust='DEVELOPMENT_TRUSTED')
    assert result.outcome == 'PARTIALLY_COVERED'
    assert any(g.gap_type == 'MISSING_CONDITION' and g.concept == 'bid.approved' for g in result.gaps)
    scope = Requirement.model_validate({**_requirement().model_dump(), 'scope':'SECONDARY_MARKET'})
    assert any(g.gap_type == 'SCOPE_MISMATCH' for g in compare(
        scope,base,tenant='BANK-001',trust='DEVELOPMENT_TRUSTED').gaps)
    ambiguous = Requirement.model_validate({**_requirement().model_dump(),
        'regulatory_domain':None, 'operations':[],
        'predicates':[{'concept':'unrelated.condition','operator':'EQ','value':True}]})
    assert compare(ambiguous, _coverage(), tenant='BANK-001',
                   trust='DEVELOPMENT_TRUSTED').outcome == 'NOT_COVERED'


def test_tenant_and_trust_block_comparison():
    for tenant, trust in [('BANK-002','DEVELOPMENT_TRUSTED'),
                          ('BANK-001','AUTHORITATIVE_VERIFIED')]:
        assert compare(_requirement(), _coverage(), tenant=tenant, trust=trust).outcome == 'INDETERMINATE'


def _complete(index='CURRENT'):
    return RetrievalCompleteness(repositories_required=['banking'], repositories_checked=['banking'],
        source_types_required=['POLICY','CONTROL'], source_types_checked=['POLICY','CONTROL'],
        index_status=index, semantic_search_status='COMPLETE', structured_search_status='COMPLETE',
        structured_inventory_status='COMPLETE',
        candidate_count=0, structured_candidate_count=0, search_errors=[],
        completeness_status='SUFFICIENT' if index == 'CURRENT' else 'PARTIAL',
        reason='Controlled synthetic inventory')


def test_four_outcomes_require_evidence_and_search_proof():
    full = compare(_requirement(), _coverage(), tenant='BANK-001', trust='DEVELOPMENT_TRUSTED')
    partial = compare(_requirement(50000), _coverage(), tenant='BANK-001', trust='DEVELOPMENT_TRUSTED')
    assert classify_results([full], _complete(), eligible=True) == 'FULL'
    assert classify_results([partial], _complete(), eligible=True) == 'PARTIAL'
    assert classify_results([], _complete(), eligible=True) == 'NEW'
    assert classify_results([], _complete('UNVERIFIED'), eligible=True) == 'HUMAN_REVIEW'
    assert classify_results([full], _complete(), eligible=False) == 'HUMAN_REVIEW'


def test_single_grounded_symbolic_predicate_is_canonicalized():
    normalized = dict(normalization_status='COMPLETE', requirement_type='REPORTING_REQUIREMENT',
        conditions=[dict(field='time_before_opening',operator='>=',value=2,unit='days')],
        condition_logic=None)
    result = canonicalize(normalized)
    assert result.predicates[0].operator == 'GTE'
    assert result.condition_logic == 'AND'


def test_grounded_procedural_duty_can_reach_comparison_without_invented_predicate():
    statement='The bank shall maintain a documented complaint escalation procedure.'
    normalized=dict(normalization_status='COMPLETE',requirement_type='OPERATIONAL_CONTROL',
        original_statement=statement,conditions=[],condition_logic=None,
        duty_categories=['PROCEDURE'],
        required_action='maintain a documented complaint escalation procedure',
        action_excerpt='maintain a documented complaint escalation procedure',
        affected_operations=['COMPLAINT_ESCALATION'])
    requirement=canonicalize(normalized)
    assert requirement.predicates == []
    assert compare(requirement,_coverage(),tenant='BANK-001',
                   trust='DEVELOPMENT_TRUSTED').outcome == 'NOT_COVERED'
    normalized['action_excerpt']='invented action'
    import pytest
    with pytest.raises(ValueError,match='UNSUPPORTED_NORMALIZATION'):
        canonicalize(normalized)
    normalized['action_excerpt']='maintain a documented complaint escalation procedure'
    normalized['duty_categories']=['PROCEDURE','THRESHOLD']
    with pytest.raises(ValueError,match='UNSUPPORTED_NORMALIZATION'):
        canonicalize(normalized)


def test_supported_operator_names_are_canonicalized_but_ambiguous_multiples_are_rejected():
    value=dict(normalization_status='COMPLETE',requirement_type='REPORTING_REQUIREMENT',
        conditions=[dict(field='days_before_opening',operator='GREATER_THAN_OR_EQUAL',value=2,
                         unit='days',source_excerpt='at least two days before opening')],
        condition_logic=None)
    assert canonicalize(value).predicates[0].operator=='GTE'
    value['conditions'][0]=dict(field='price_multiple',operator='EQUALS',value=1,
                                source_excerpt='multiples of Re. 1')
    import pytest
    with pytest.raises(ValueError,match='UNSUPPORTED_NORMALIZATION'):
        canonicalize(value)


def test_mixed_generic_result_preserves_pending_approval():
    from app.ria_result import CMAGenericResult, GenericProcessing
    base = dict(obligation_description='Synthetic requirement', regulatory_source={},
                source_evidence={}, requirement_type='POLICY_REQUIREMENT',
                normalized_requirement={}, retrieved_evidence=[], retrieval_status='PARTIAL',
                registry_supported=False)
    result = CMAGenericResult(tenant_id='BANK-001',workflow_id='WF',task_id='TASK',
        correlation_id='CORR',status='REVIEW',processing=GenericProcessing(status='REVIEW_REQUIRED'),
        obligations=[dict(base,obligation_id='a',classification='FULL',human_review_required=False),
                     dict(base,obligation_id='b',classification='HUMAN_REVIEW',
                          human_review_required=True,human_review_reason='Evidence unavailable')])
    assert result.approval.status == 'PENDING'
    assert [item.classification for item in result.obligations] == ['FULL','HUMAN_REVIEW']


def test_new_rejects_incomplete_structured_inventory():
    import pytest
    with pytest.raises(ValueError, match='sufficient proof'):
        RetrievalCompleteness.model_validate({**_complete().model_dump(),
            'structured_inventory_status':'INCOMPLETE'})
