"""Offline SQL-contract checks; no external database connections."""
import sqlite3

import pytest

from agents.rea_agent.history_source import HistoryMapping, historical_query, historical_parameters
from agents.rea_agent.history_repository import ReadOnlyHistoryRepository, HistorySourceError


def mapping(**overrides):
    return HistoryMapping(**({'schema':'bank','table':'historical_payment_release_inputs',
        'order_column':'sample_no','bank_column':'bank_id','dataset_column':'dataset_id',
        'dataset_id':'HIST-90D-20261130-S20261130',
        'fields':{'payments.amount_inr':'payments.amount_inr','payments.screened':'payments.screened',
                  'customers.segment':'customers.segment'},
        'version':'HIST-90D-20261130-S20261130/generator-1','source_kind':'synthetic_demo'} | overrides))


def test_literal_identifier_and_bound_dataset():
    m=mapping(dataset_id="x' OR 1=1 --")
    query=historical_query(m,['payments.amount_inr']).as_string()
    assert '"payments.amount_inr" AS "payments.amount_inr"' in query
    assert '"payments"."amount_inr"' not in query
    assert 'WHERE "bank_id"=%s AND "dataset_id"=%s ORDER BY "sample_no" LIMIT %s' in query
    assert m.dataset_id not in query
    assert historical_parameters(m,'bank',2)==('bank',m.dataset_id,2)


@pytest.mark.parametrize('column',['a b','a\tb','a\nb','a"b',"a'b",'a;b','f(a)','a--b',
    'a/*b*/','a+b','a=b','a::text','a..b','.a','a.','a.*','a/b'])
def test_expressions_rejected(column):
    with pytest.raises(ValueError): mapping(fields={'field':column})


@pytest.mark.parametrize('key',['schema','table','order_column','bank_column','dataset_column'])
def test_other_identifiers_remain_strict(key):
    with pytest.raises(ValueError): mapping(**{key:'a.b'})


@pytest.mark.parametrize('changes',[{'dataset_column':None},{'dataset_id':None},{'dataset_id':''}])
def test_incomplete_pin_rejected(changes):
    with pytest.raises(ValueError): mapping(**changes)


def test_unpinned_reader_fails_before_connection(monkeypatch):
    monkeypatch.setenv('REA_HISTORY_DATABASE_URL','not-a-connection')
    monkeypatch.setenv('REA_HISTORY_PROJECT_REF','not-a-project')
    m=mapping(dataset_id=None,dataset_column=None)
    with pytest.raises(HistorySourceError,match='requires dataset_column and dataset_id'):
        ReadOnlyHistoryRepository().historical_records(m,'bank',['payments.amount_inr'],1)


def test_bank_dataset_isolation_and_deterministic_limit():
    # Execute the composed standard SELECT locally, translating only placeholders.
    m=mapping(schema='main')
    query=historical_query(m,['payments.amount_inr']).as_string().replace('%s','?')
    with sqlite3.connect(':memory:') as c:
        c.execute('CREATE TABLE historical_payment_release_inputs (bank_id TEXT,dataset_id TEXT,sample_no INTEGER,"payments.amount_inr" INTEGER)')
        c.executemany('INSERT INTO historical_payment_release_inputs VALUES (?,?,?,?)',[
            ('bank',m.dataset_id,2,20),('bank','wrong-dataset',0,999),
            ('other-bank',m.dataset_id,0,888),('bank',m.dataset_id,1,10)])
        assert c.execute(query,historical_parameters(m,'bank',1)).fetchall()==[(10,)]
        assert c.execute(query,historical_parameters(m,'bank',2)).fetchall()==[(10,),(20,)]
        assert c.execute(query,historical_parameters(mapping(dataset_id='absent'),'bank',2)).fetchall()==[]


def test_complete_verified_mapping():
    fields=['payments.amount_inr','payments.origin_channel','payments.transaction_scope',
        'payments.screened','payments.screening_result','payments.currency','payments.rail',
        'payments.new_payee','customers.segment','customers.kyc_status','customers.pan_verified']
    m=mapping(fields={f:f for f in fields})
    assert len(m.fields)==11 and m.source_kind=='synthetic_demo'
