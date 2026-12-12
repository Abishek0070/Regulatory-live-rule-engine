from decimal import Decimal

import pytest

from agents.rea_agent.prism.evaluator import _compare
from agents.rea_agent.prism.registries import DefaultFieldRegistry, DefaultOperatorRegistry, DefaultActionRegistry
from agents.rea_agent.prism.validator import DslValidator
from agents.rea_agent.prism.serializer import PrismDslSerializer
from agents.rea_agent.sandbox import PrismSandbox
from test_rea_execution_policy import candidate


@pytest.mark.parametrize('left,right,equal',[
    ('a','a',True),('a','b',False),(True,True,True),(False,True,False),
    (1,1,True),(1,2,False),(1,1.0,True),(1.5,2.5,False),
    (Decimal('1.5'),1.5,True),(Decimal('1.5'),2,False)])
def test_scalar_equality_and_inequality(left,right,equal):
    assert _compare('EQ',left,right) is equal
    assert _compare('NEQ',left,right) is not equal


@pytest.mark.parametrize('left,right',[(None,True),(True,None),('1',1),(True,1),
    ([1],[2]),({'a':1},{'a':2}),(float('nan'),1.0),(float('inf'),1.0),
    (Decimal('NaN'),1)])
def test_invalid_runtime_inputs_do_not_match(left,right):
    assert _compare('NEQ',left,right) is False


def validator():
    return DslValidator(DefaultFieldRegistry({'amount':(bool,)}),DefaultOperatorRegistry(),DefaultActionRegistry())


@pytest.mark.parametrize('value',['true',1,None,[],{},[True]])
def test_invalid_literal_rejected(value):
    raw=candidate().model_dump(mode='json')
    raw['rule']['conditions']['children'][0].update(operator='NEQ',value=value)
    _,report=validator().validate(raw)
    assert report.validation_status=='FAILED'


def test_missing_null_and_boolean_in_sandbox():
    raw=candidate().model_dump(mode='json')
    raw['rule']['conditions']['children'][0].update(operator='NEQ',value=True)
    dsl,report=validator().validate(raw)
    assert report.validation_status=='PASSED'
    sandbox=PrismSandbox()
    for fixture in ({},{'amount':None},{'amount':True},{'amount':'false'}):
        result=sandbox.evaluate(dsl,fixture)
        assert result.decision.value=='NO_MATCH' and result.actions==[]
    assert sandbox.evaluate(dsl,{'amount':False}).actions==['BLOCK']
    assert 'amount NEQ true' in PrismDslSerializer(fields=DefaultFieldRegistry({'amount':(bool,)})).serialize_rule(dsl)


def test_code_is_only_a_string(tmp_path):
    marker=tmp_path/'never_created'
    payload=f"__import__('pathlib').Path({str(marker)!r}).touch()"
    raw=candidate().model_dump(mode='json')
    raw['rule']['conditions']['children'][0].update(operator='NEQ',value='ordinary')
    fields=DefaultFieldRegistry({'amount':(str,)})
    dsl,report=DslValidator(fields,DefaultOperatorRegistry(),DefaultActionRegistry()).validate(raw)
    assert report.validation_status=='PASSED'
    assert PrismSandbox().evaluate(dsl,{'amount':payload}).decision.value=='MATCH'
    assert not marker.exists()


@pytest.mark.parametrize('op,left,right,result',[
    ('EQ',1,1,True),('GTE',2,1,True),('LTE',2,1,False),('GT',2,2,False),
    ('LT',1,2,True),('IN','a',['a','b'],True)])
def test_existing_operators(op,left,right,result):
    assert _compare(op,left,right) is result
