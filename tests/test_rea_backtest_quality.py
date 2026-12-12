from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4
import pytest
from agents.rea_agent.backtesting import backtest, BacktestPolicy, FrozenBacktestSource, approval_eligible
from agents.rea_agent.sandbox import SandboxLimits
from agents.rea_agent.history_source import HistoryMapping, RepositoryBacktestSource, historical_query
from agents.rea_agent.engineering import engineer, Assessment, Suite, Case
from agents.rea_agent.config import ReaSettings
from agents.rea_agent.prism.generation import PrismDsl
from test_rea_execution_policy import candidate


def replay(records, trusted=True, policy=None, metadata=None):
    meta={'type':'synthetic_demo','labels_trusted':trusted,'label_reference':'reviewed-oracle',**(metadata or {})}
    source=SimpleNamespace(snapshot=lambda *args:(meta,deepcopy(records)))
    return backtest(candidate(),source,['amount'],policy or BacktestPolicy(),SandboxLimits())


@pytest.mark.parametrize('matched',[0,1,9,100])
def test_clean_unlabelled_extremes(matched):
    records=[{'fixture':{'amount':4 if i<matched else 3}} for i in range(100)]
    r=replay(records)
    assert r['execution_status']=='PASS' and r['quality_status']=='INSUFFICIENT_EVIDENCE'
    assert not r['accepted'] and not r['repair_eligible']
    assert r['match_ratio']==matched/100


def test_technical_only_is_never_eligible():
    r=replay([{'fixture':{'amount':4},'expected':'MATCH'}],policy=BacktestPolicy(mode='technical_only'))
    assert r['execution_status']=='PASS' and r['quality_status']=='NOT_EVALUATED'
    assert not approval_eligible(r) and not r['repair_eligible']


@pytest.mark.parametrize('correct',[True,False])
def test_labelled_quality(correct):
    r=replay([{'fixture':{'amount':4},'expected':'MATCH' if correct else 'NO_MATCH'},
              {'fixture':{'amount':3},'expected':'NO_MATCH' if correct else 'MATCH'}])
    assert r['execution_status']=='PASS'
    assert r['quality_status']==('PASS' if correct else 'FAIL')
    assert r['accepted'] is correct
    assert r['quality_metrics']['accuracy']==int(correct)
    assert not r['repair_eligible']  # standalone expectations are not frozen


def test_confusion_matrix():
    r=replay([{'fixture':{'amount':n},'expected':label} for n,label in
              [(4,'MATCH'),(4,'MATCH'),(4,'NO_MATCH'),(3,'MATCH'),(3,'NO_MATCH')]])
    q=r['quality_metrics']
    assert (q['true_positives'],q['true_negatives'],q['false_positives'],q['false_negatives'])==(2,1,1,1)
    assert q['accuracy']==.6 and q['precision']==2/3 and q['recall']==2/3


@pytest.mark.parametrize('records,trusted',[
    ([{'fixture':{'amount':4},'expected':'MATCH'},{'fixture':{'amount':3}}],True),
    ([{'fixture':{'amount':4},'expected':'INVALID'}],True),
    ([{'fixture':{'amount':4},'expected':[]}],True),
    ([{'fixture':{'amount':4}}],True),
    ([{'fixture':{'amount':4},'expected':'MATCH'}],False)])
def test_insufficient_labels(records,trusted):
    r=replay(records,trusted)
    assert r['execution_status']=='PASS' and r['quality_status']=='INSUFFICIENT_EVIDENCE'
    assert not r['accepted']


def test_partial_coverage_explicit_policy():
    r=replay([{'fixture':{'amount':4},'expected':'MATCH'},{'fixture':{'amount':3}}],
             policy=BacktestPolicy(quality={'minimum_label_coverage':.5}))
    assert r['accepted'] and r['quality_metrics']['label_coverage']==.5


def test_zero_denominators():
    records=[{'fixture':{'amount':3},'expected':'NO_MATCH'}]
    r=replay(records)
    assert r['quality_metrics']['precision'] is None and r['quality_metrics']['recall'] is None
    assert r['accepted']
    r=replay(records,policy=BacktestPolicy(quality={'minimum_recall':.8}))
    assert r['quality_status']=='INSUFFICIENT_EVIDENCE'


@pytest.mark.parametrize('fixture',[{}, {'amount':None},{'amount':'4'}])
def test_execution_errors_prevent_quality(fixture):
    r=replay([{'fixture':fixture,'expected':'MATCH'}])
    assert r['execution_status']=='FAIL' and r['quality_status']=='NOT_EVALUATED'
    assert r['data_validation_errors']==1 and not r['repair_eligible']


def test_source_failure_is_sanitized():
    def broken(*args): raise RuntimeError('secret connection')
    r=backtest(candidate(),SimpleNamespace(snapshot=broken),['amount'],BacktestPolicy(),SandboxLimits())
    assert r['execution_status']=='FAIL' and 'secret' not in str(r)
    assert not r['repair_eligible']


def test_expected_actions():
    records=[{'fixture':{'amount':4},'expected':'MATCH','expected_actions':[{'action_type':'BLOCK','parameters':{}}]}]
    policy=BacktestPolicy(quality={'require_action_labels':True})
    assert replay(records,policy=policy)['accepted']
    records[0]['expected_actions']=[]
    assert replay(records,policy=policy)['quality_status']=='FAIL'
    records[0]['expected_actions']=[{'action_type':'EXEC_SQL','parameters':{}}]
    assert replay(records,policy=policy)['quality_status']=='INSUFFICIENT_EVIDENCE'


def test_label_mapping_is_explicit_and_quoted():
    args=dict(table='history',bank_column='bank_id',order_column='id',dataset_column='dataset_id',dataset_id='pinned',fields={'amount':'amount'})
    m=HistoryMapping(**args,expected_column='labels.decision',expected_actions_column='labels.actions',labels_trusted=True,label_reference='owner-review-1')
    query=historical_query(m,['amount']).as_string()
    assert '"labels.decision" AS "__rea_expected"' in query and '"dataset_id"=%s' in query
    repo=SimpleNamespace(historical_records=lambda *args:[{'amount':4,'__rea_expected':'MATCH','__rea_expected_actions':[]}])
    meta,records=RepositoryBacktestSource(repo,m,'bank').snapshot(['amount'],1)
    assert meta['labels_trusted'] and records[0]['expected']=='MATCH'
    assert '__rea_expected' not in records[0]['fixture']
    for changes in ({'expected_column':'x;drop'},{'labels_trusted':True},{'expected_actions_column':'a'}):
        with pytest.raises(ValueError): HistoryMapping(**args,**changes)


def run_engine(source,mode='quality_required',bad_independent=False):
    calls=[]
    def provider(instruction,data,schema):
        calls.append(schema)
        if schema is Assessment: return Assessment(executable=True,reason='supported',dependencies=['amount'])
        if schema is Suite:
            return Suite(cases=[Case(id=str(n),scenario='boundary',justification='r',fixture={'amount':n},
                expected='MATCH' if n>=4 else 'NO_MATCH',actions=[{'action_type':'BLOCK','parameters':{}}] if n>=4 else []) for n in (3,4,5)])
        dsl=candidate()
        if bad_independent: dsl.rule.conditions.children[0].value=99
        return dsl
    ctx={'workflow_id':str(uuid4()),'obligation_id':'one','tag':'NEW','fields':{'amount':'integer'},'citations':[{'ref':'r'}],'document_id':'doc'}
    result=engineer(ctx,provider,lambda *a:None,settings=ReaSettings(max_internal_repairs=2,backtest_policy={'mode':mode}),backtest_source=source)
    return result,calls


@pytest.mark.parametrize('kind',['unlabelled','technical','failure','wrong','right','independent'])
def test_routing_and_frozen_expectations(kind):
    fetches=[]
    def snapshot(*args):
        fetches.append(True)
        if kind=='failure': raise RuntimeError('secret')
        records=[{'fixture':{'amount':4}}]
        if kind!='unlabelled': records[0]['expected']='NO_MATCH' if kind=='wrong' else 'MATCH'
        return {'labels_trusted':True,'label_reference':'review-1'},records
    result,calls=run_engine(SimpleNamespace(snapshot=snapshot),mode='technical_only' if kind=='technical' else 'quality_required',bad_independent=kind=='independent')
    assert calls.count(PrismDsl)==(3 if kind in ('wrong','independent') else 1)
    assert len(fetches)==(0 if kind=='independent' else 1)
    assert result['status']==('AWAITING_HUMAN_REVIEW' if kind=='right' else 'REVIEW_REQUIRED')
    if kind=='wrong':
        reports=[x['report']['backtesting'] for x in result['history']]
        assert len({r['dataset_hash'] for r in reports})==1
        assert all(r['repair_eligible'] for r in reports)


@pytest.mark.parametrize('report',[{'accepted':True},
    {'accepted':True,'execution_status':'PASS','quality_status':'INSUFFICIENT_EVIDENCE','mode':'quality_required'},
    {'accepted':True,'execution_status':'PASS','quality_status':'NOT_EVALUATED','mode':'technical_only'}])
def test_final_approval_rechecks_statuses(report):
    from test_rea_lifecycle import package,fixture_db
    from agents.rea_agent import lifecycle
    from agents.rea_agent.engineering import digest
    p=package(); p['report']['backtesting']=report
    db,_=fixture_db(p)
    with pytest.raises(ValueError,match='disabled and pass'):
        lifecycle.review(db,'w','o','input',digest(p),True,'',lambda *args:None)
