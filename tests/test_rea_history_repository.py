from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from agents.rea_agent import history_repository as module
from agents.rea_agent.history_repository import ReadOnlyHistoryRepository, HistorySourceError
from agents.rea_agent.history_source import HistoryMapping, historical_query
from agents.rea_agent.lifecycle import source_for
from agents.rea_agent.backtesting import backtest, BacktestPolicy
from agents.rea_agent.sandbox import SandboxLimits
from test_rea_execution_policy import candidate


def mapping(**changes):
    return HistoryMapping(**({'table': 'history', 'bank_column': 'bank_id',
                             'order_column': 'id', 'fields': {'amount': 'amount'}} | changes))


@pytest.mark.parametrize('key,value', [('table','x;DROP TABLE x'), ('schema','a.b'),
    ('order_column','id DESC'), ('bank_column','x--'), ('fields',{'amount':'a + b'})])
def test_mapping_rejects_sql(key, value):
    with pytest.raises(ValueError):
        mapping(**{key:value})


def test_query_is_bounded_and_identifier_only():
    query = historical_query(mapping(schema='approved'), ['amount']).as_string()
    assert query == 'SELECT "amount" AS "amount" FROM "approved"."history" WHERE "bank_id"=%s ORDER BY "id" LIMIT %s'


def test_dedicated_read_only_connection(monkeypatch, tmp_path):
    cert = tmp_path / 'ca.crt'
    cert.write_text('mock certificate')
    project = 'eyvdemzaiaqxlanjmmas'
    dsn = f'host=db.{project}.supabase.co port=5432 user=history_reader password=mock dbname=postgres sslmode=verify-full sslrootcert={cert.as_posix()}'
    monkeypatch.setenv('REA_HISTORY_DATABASE_URL', dsn)
    monkeypatch.setenv('REA_HISTORY_PROJECT_REF', project)
    monkeypatch.setenv('BANK_DATABASE_URL', 'must-not-be-used')
    for name in ('PGSERVICE', 'PGHOSTADDR', 'PGOPTIONS'):
        monkeypatch.delenv(name, raising=False)
    calls=[]
    class Connection:
        read_only=False
        def __enter__(self): return self
        def __exit__(self,*args): pass
        @contextmanager
        def transaction(self):
            assert self.read_only
            yield
        def execute(self, query, params=None):
            assert self.read_only
            calls.append((query,params))
            return SimpleNamespace(fetchall=lambda:[{'amount':4}])
    def connect(value, **kwargs):
        assert value == dsn
        return Connection()
    monkeypatch.setattr(module.psycopg,'connect',connect)
    monkeypatch.setattr(module,'validate_identity',lambda c,p: calls.append(('identity',p)))
    pinned = mapping(dataset_column='dataset_id',dataset_id='selected-dataset')
    assert ReadOnlyHistoryRepository().historical_records(pinned,'verified-bank',['amount'],10)==[{'amount':4}]
    assert calls[-1][1] == ('verified-bank','selected-dataset',10)
    assert ('identity',project) in calls
    def failed_identity(*args):
        raise ValueError('secret identity details')
    monkeypatch.setattr(module,'validate_identity',failed_identity)
    with pytest.raises(HistorySourceError, match='identity verification'):
        ReadOnlyHistoryRepository().historical_records(pinned,'bank',['amount'],1)
    monkeypatch.setattr(module,'validate_identity',lambda *args: None)
    def failed_query(*args):
        raise RuntimeError('secret SQL details')
    monkeypatch.setattr(Connection,'execute',failed_query)
    with pytest.raises(HistorySourceError) as error:
        ReadOnlyHistoryRepository().historical_records(pinned,'bank',['amount'],1)
    assert 'secret' not in str(error.value)
    monkeypatch.setattr(module.psycopg,'connect',lambda *a,**k: (_ for _ in ()).throw(RuntimeError('secret DSN')))
    with pytest.raises(HistorySourceError) as error:
        ReadOnlyHistoryRepository().historical_records(pinned,'bank',['amount'],1)
    assert 'secret' not in str(error.value)


def test_lifecycle_no_fallback_and_missing_configuration(monkeypatch):
    monkeypatch.setenv('REA_HISTORY_MAPPING',mapping().model_dump_json(by_alias=True))
    monkeypatch.setenv('BANK_DATABASE_URL','never-use')
    monkeypatch.delenv('REA_HISTORY_DATABASE_URL',raising=False)
    source=source_for('verified-bank')
    assert isinstance(source.repository,ReadOnlyHistoryRepository)
    assert source.bank_id=='verified-bank'
    report=backtest(candidate(),source,['amount'],BacktestPolicy(),SandboxLimits())
    assert not report['accepted'] and 'REA_HISTORY_DATABASE_URL' in report['reason']
    monkeypatch.delenv('REA_HISTORY_MAPPING')
    assert source_for('bank') is None


def test_invalid_mapping_and_missing_fields_fail_closed(monkeypatch):
    monkeypatch.setenv('REA_HISTORY_MAPPING','{"table":"secret;sql"}')
    report=backtest(candidate(),source_for('bank'),['amount'],BacktestPolicy(),SandboxLimits())
    assert not report['accepted'] and 'secret' not in report['reason']
    monkeypatch.setenv('REA_HISTORY_MAPPING',mapping(fields={}).model_dump_json())
    report=backtest(candidate(),source_for('bank'),['amount'],BacktestPolicy(),SandboxLimits())
    assert not report['accepted']


def test_zero_rows_and_enabled_candidate_fail():
    source=SimpleNamespace(snapshot=lambda *args: ({'type':'real_historical'},[]))
    assert not backtest(candidate(),source,['amount'],BacktestPolicy(),SandboxLimits())['accepted']
    rule=candidate()
    rule.rule.configuration.enabled=True
    assert not backtest(rule,source,['amount'],BacktestPolicy(),SandboxLimits())['accepted']


def test_kb_connection_still_selects_bank_setting(monkeypatch):
    from bank_repository import connection
    from agents.rea_agent.bank_reader import ReadOnlyBankRepository
    selected=[]
    def settings(name):
        selected.append(name)
        raise RuntimeError('stop before connection')
    monkeypatch.setattr(connection,'_runtime_pool',None)
    monkeypatch.setattr(connection,'connection_settings',settings)
    with pytest.raises(RuntimeError):
        ReadOnlyBankRepository().field_catalogue()
    assert selected==['BANK_DATABASE_URL']


def test_dsl_and_fixture_strings_are_not_executed(tmp_path):
    marker=tmp_path/'must_not_exist'
    payload=f"__import__('pathlib').Path({str(marker)!r}).touch(); DROP TABLE bank.rules"
    rule=candidate()
    rule.rule.conditions.children[0].operator='EQ'
    rule.rule.conditions.children[0].value=payload
    source=SimpleNamespace(snapshot=lambda *args: ({'type':'synthetic_demo'},[{'fixture':{'amount':payload}}]))
    report=backtest(rule,source,['amount'],BacktestPolicy(),SandboxLimits())
    assert report['execution_status']=='PASS' and report['applicable_matched']==1
    assert not report['accepted']
    assert not marker.exists()
