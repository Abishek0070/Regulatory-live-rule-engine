import json
from types import SimpleNamespace
from uuid import uuid4
import httpx
import pytest
from agents.rea_agent.config import ReaSettings, ProviderSettings
from agents.rea_agent.providers import create_provider, ProviderFailure
from agents.rea_agent.engineering import Provider, Assessment, Suite, Case, engineer
from agents.rea_agent.prism.generation import PrismDsl
from test_rea_execution_policy import candidate


@pytest.mark.parametrize('adapter', ['openai-compatible','OpenAI','azure-openai','azure-openai-compatible','anthropic','gemini','ollama','local'])
def test_adapters_use_provider_envelopes(adapter):
    output=json.dumps({'executable':False,'reason':'test','dependencies':[]})
    def handle(request):
        body=json.loads(request.content)
        if adapter.startswith('azure'):
            assert request.headers['api-key']=='fixture'
            assert request.url.params['api-version']=='2024-10-21'
        if adapter in ('ollama','local'):
            assert 'authorization' not in request.headers
        if adapter=='anthropic':
            assert 'system' in body and request.headers['x-api-key']=='fixture'
            return httpx.Response(200,json={'content':[{'type':'text','text':output}]})
        if adapter=='gemini':
            assert 'system_instruction' in body and request.headers['x-goog-api-key']=='fixture'
            return httpx.Response(200,json={'candidates':[{'content':{'parts':[{'text':output}]}}]})
        assert body['messages'][0]['role']=='system'
        return httpx.Response(200,json={'choices':[{'message':{'content':output}}]})
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        settings=ProviderSettings(adapter=adapter,endpoint='https://fixture.invalid/generate',model='fixture',api_key=None if adapter in ('ollama','local') else 'fixture')
        assert create_provider(client,settings).generate('trusted',{'statement':'data'},Assessment)==output


@pytest.mark.parametrize('invalid',['not JSON','{"executable":true}', '{}'])
@pytest.mark.parametrize('succeed',[True,False])
def test_structured_retry_budget(monkeypatch,invalid,succeed):
    monkeypatch.setenv('REA_SETTINGS_JSON',json.dumps({'provider':{'adapter':'local','model':'fixture','endpoint':'https://fixture.invalid'},'structured_output_retries':2}))
    calls=[]
    def handle(request):
        calls.append(json.loads(request.content))
        output=json.dumps({'executable':False,'reason':'valid','dependencies':[]}) if succeed and len(calls)==3 else invalid
        return httpx.Response(200,json={'choices':[{'message':{'content':output}}]})
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        provider=Provider(client)
        if succeed:
            assert provider('trusted',{'statement':'evidence'},Assessment).reason=='valid'
        else:
            with pytest.raises(ProviderFailure,match='budget exhausted'):
                provider('trusted',{'statement':'evidence'},Assessment)
    assert len(calls)==3


@pytest.mark.parametrize('repairs',[0,1,5])
def test_missing_history_never_consumes_repair_calls(repairs):
    calls=[]
    def generate(instruction,data,schema):
        calls.append(schema)
        if schema is Assessment:
            return Assessment(executable=True,reason='supported',dependencies=['amount'])
        if schema is Suite:
            return Suite(cases=[Case(id=str(n),scenario='boundary',justification='r',fixture={'amount':n},expected='MATCH' if n>=4 else 'NO_MATCH',actions=[{'action_type':'BLOCK','parameters':{}}] if n>=4 else []) for n in (3,4,5)])
        return candidate()
    result=engineer({'workflow_id':str(uuid4()),'obligation_id':'one','tag':'NEW','fields':{'amount':'integer'},'citations':[{'ref':'r'}],'document_id':'doc'},generate,lambda *args:None,settings=ReaSettings(max_internal_repairs=repairs))
    assert result['status']=='REVIEW_REQUIRED'
    assert calls.count(PrismDsl)==1
    assert calls.count(Suite)==1
    assert ReaSettings().max_internal_repairs==5
    assert ReaSettings().human_rejection_limit==3


def test_lifecycle_wires_hybrid_and_reranker(monkeypatch):
    from agents.rea_agent import lifecycle, retrieval
    calls=[]
    monkeypatch.setattr(retrieval,'local_rank',lambda query,rows: calls.append(query) or rows)
    monkeypatch.setattr(lifecycle,'source_for',lambda bank:None)
    monkeypatch.setattr(lifecycle,'engineer',lambda context,*args,**kwargs:{'status':'REVIEW_REQUIRED','report':{}})
    ctx={'tag':'PARTIAL','strategy':'GAP_ONLY','statement':'threshold','workflow_id':'w','obligation_id':'o','evidence':[{'id':'rule:r:v1'}],'existing_rules':[{'id':'r','version':1,'effective_from':'2025-01-01'},{'id':'unrelated','version':2}]}
    settings=ReaSettings(retrieval={'semantic':'bank-local','reranker':'local-cosine'})
    result=lifecycle.execute(ctx,SimpleNamespace(model='fixture'),lambda *args:None,settings,'bank')
    assert len(calls)==2
    assert result['retrieved_references']['mode']=='hybrid'
    assert result['retrieved_references']['reranking']=='applied'
    assert [row['id'] for row in result['context']['existing_rules']]==['r']
    calls.clear()
    ctx['tag']='NEW'
    lifecycle.execute(ctx,SimpleNamespace(model='fixture'),lambda *args:None,settings,'bank')
    assert calls==[]


def test_configured_retrieval_fallback(monkeypatch):
    from agents.rea_agent import retrieval
    monkeypatch.setattr(retrieval,'local_rank',lambda *args: (_ for _ in ()).throw(ImportError()))
    ctx={'tag':'PARTIAL','statement':'a','evidence':[{'id':'rule:r:v1'}],'existing_rules':[{'id':'r','version':1}]}
    rows,meta=retrieval.configured_retrieve(ctx,retrieval.RetrievalSettings(semantic='bank-local',reranker='local-cosine'))
    assert rows==ctx['existing_rules'] and meta['mode']=='lexical_fallback' and meta['reranking']=='unavailable'


def test_version_resolution_and_traversal(tmp_path,monkeypatch):
    from agents.rea_agent import prompt_registry
    assert 'disabled' in prompt_registry.prompt('NEW','v1')
    monkeypatch.setattr(prompt_registry,'__file__',str(tmp_path/'prompt_registry.py'))
    (tmp_path/'prompts').mkdir()
    (tmp_path/'prompts'/'v2.json').write_text(json.dumps({'security':'trusted','NEW':'version two'}))
    assert prompt_registry.prompt('NEW','v2')=='trusted\nversion two'
    for version in ['../v2','/v2','v2.json','missing']:
        with pytest.raises(ValueError):prompt_registry.prompt('NEW',version)


def test_storage_bucket_is_configured():
    from agents.rea_agent.runtime import publish
    paths=[]
    def handle(request):
        paths.append(request.url.path)
        return httpx.Response(200)
    with httpx.Client(base_url='https://storage.invalid',transport=httpx.MockTransport(handle)) as client:
        result=publish(client,'w','o.dsl','disabled',settings=ReaSettings(output_bucket='rea-drafts'))
    assert result['bucket']=='rea-drafts' and paths[0].startswith('/storage/v1/object/rea-drafts/')
    with pytest.raises(ValueError):ReaSettings(output_bucket='../bad')


@pytest.mark.parametrize('kind',['synthetic_demo','real_historical'])
def test_history_source_label(kind):
    from agents.rea_agent.history_source import HistoryMapping,RepositoryBacktestSource
    mapping=HistoryMapping(table='demo',bank_column='bank',order_column='id',fields={'amount':'amount'},source_kind=kind)
    repo=SimpleNamespace(historical_records=lambda *args:[{'amount':4}])
    meta,records=RepositoryBacktestSource(repo,mapping,'b').snapshot(['amount'],10)
    assert meta['type']==kind and not meta['labels_available'] and 'expected' not in records[0]
    assert HistoryMapping(table='demo',bank_column='bank',order_column='id',fields={}).source_kind=='synthetic_demo'


def test_readiness_lists_all_migrations_and_accepts_keyless_local(monkeypatch):
    from contextlib import contextmanager
    import orchestrator
    from fastapi import BackgroundTasks, HTTPException
    result={'status':{'state':'completed'},'rea_handoff':{'sha256':'a'*64}}
    monkeypatch.setattr(orchestrator,'get_workflow',lambda key:{'cma_result':result})
    monkeypatch.setattr(orchestrator,'emit',lambda *args,**kwargs:None)
    monkeypatch.setenv('REA_SETTINGS_JSON',json.dumps({'provider':{'adapter':'local','endpoint':'http://localhost:11434/v1/chat/completions','model':'fixture'}}))
    class Connection:
        def execute(self,query):return self
        def fetchone(self):return {'ready':False}
    @contextmanager
    def database():yield Connection()
    monkeypatch.setattr(orchestrator,'db',database)
    with pytest.raises(HTTPException) as caught:
        orchestrator.console_engineer(uuid4(),orchestrator.Decision(approved=True,sha256=orchestrator.result_checksum(result)),BackgroundTasks())
    assert caught.value.status_code==503
    for migration in ['009_rea_registry.sql','010_rea_verification_gate.sql','011_rea_draft_lifecycle.sql']:
        assert migration in caught.value.detail
