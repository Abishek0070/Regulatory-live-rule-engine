from app.rea_compatibility import assess


def test_provisional_t06_compatibility_is_separate_from_classification():
    executable = dict(requirement_type='EXECUTABLE_RULE', condition_logic='AND',
        conditions=[dict(field='txn.amount',operator='GTE',value=50000)],
        required_action='BLOCK')
    result = assess(executable)
    assert result['rule_needed'] == 'YES'
    assert result['dsl_status'] == 'SUPPORTED'
    assert result['proposal_status'] == 'NOT_GENERATED'
    assert result['human_approval_required'] is True
    assert assess({**executable, 'conditions':[dict(field='bid.price',operator='LTE',value=10)]})['dsl_status'] == 'UNSUPPORTED'
    assert assess({**executable, 'required_action':'REJECT'})['dsl_status'] == 'UNSUPPORTED'
    assert assess({'requirement_type':'OPERATIONAL_CONTROL'})['rule_needed'] == 'NOT_ESTABLISHED'
    assert assess({'requirement_type':'APPLICATION_VALIDATION'})['rule_needed'] == 'UNDETERMINED'
