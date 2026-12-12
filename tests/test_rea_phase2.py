from copy import deepcopy
from uuid import uuid4
import pytest
from agents.rea_agent.config import ReaSettings
from agents.rea_agent.engineering import Assessment, Case, Suite, engineer
from agents.rea_agent.prism.generation import PrismDsl
from test_rea_execution_policy import candidate


@pytest.mark.parametrize('tag,strategy', [('NEW',None),('COVERED','REFINE_EXISTING'),('PARTIAL','GAP_ONLY'),('PARTIAL','COMPLETE_RULE')])
def test_strategies_complete_automated_acceptance_without_mutating_sources(tag,strategy):
    original_rule=candidate().model_dump(mode='json')
    original_records=[{'fixture':{'amount':3},'expected':'NO_MATCH'},{'fixture':{'amount':4},'expected':'MATCH'}]
    saved_rule,saved_records=deepcopy(original_rule),deepcopy(original_records)
    context={'workflow_id':str(uuid4()),'obligation_id':'one','tag':tag,'strategy':strategy,
             'fields':{'amount':'integer'},'citations':[{'ref':'r'}],'document_id':'doc',
             'existing_rules':[] if tag=='NEW' else [original_rule]}
    calls=[]
    def provider(instruction,data,schema):
        calls.append(schema)
        if schema is Assessment:
            return Assessment(executable=True,reason='Threshold',dependencies=['amount'])
        if schema is Suite:
            return Suite(cases=[Case(id=str(n),scenario='Threshold boundary',justification='r',fixture={'amount':n},
                expected='MATCH' if n>=4 else 'NO_MATCH',actions=[{'action_type':'BLOCK','parameters':{}}] if n>=4 else []) for n in (3,4,5)])
        return PrismDsl.model_validate(deepcopy(original_rule))
    class Source:
        def snapshot(self,fields,limit):
            return {'identifier':'bank_history','labels_trusted':True,'label_reference':'reviewed-test-oracle'}, original_records
    result=engineer(context,provider,lambda *args:None,settings=ReaSettings(),backtest_source=Source())
    assert result['status']=='AWAITING_HUMAN_REVIEW', result
    assert result['report']['backtesting']['accepted']
    assert result['rule']['rule']['configuration']['enabled'] is False
    assert calls.index(Suite)<calls.index(PrismDsl)
    assert original_rule==saved_rule and original_records==saved_records


def test_unconfigured_history_stops_without_repair_or_approval():
    calls=[]
    def provider(instruction,data,schema):
        calls.append(schema)
        if schema is Assessment:
            return Assessment(executable=True,reason='Threshold',dependencies=['amount'])
        if schema is Suite:
            return Suite(cases=[Case(id=str(n),scenario='boundary',justification='r',fixture={'amount':n},
                expected='MATCH' if n>=4 else 'NO_MATCH',actions=[{'action_type':'BLOCK','parameters':{}}] if n>=4 else []) for n in (3,4,5)])
        return candidate()
    result=engineer({'workflow_id':str(uuid4()),'obligation_id':'one','tag':'NEW','fields':{'amount':'integer'},
                     'citations':[{'ref':'r'}],'document_id':'doc'},provider,lambda *args:None,retries=1,settings=ReaSettings())
    assert result['status']=='REVIEW_REQUIRED'
    assert calls.count(Suite)==1 and calls.count(PrismDsl)==1
    assert len({entry['report']['suite_hash'] for entry in result['history']})==1
