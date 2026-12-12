from contextlib import contextmanager
from datetime import date

from agents.rea_agent import bank_reader


def test_repository_has_only_query_operations():
    public = {name for name in vars(bank_reader.ReadOnlyBankRepository) if not name.startswith('_')}
    assert public == {'field_catalogue', 'relationships', 'evidence_rules', 'historical_records'}


def test_rule_context_is_detached_and_transaction_is_read_only(monkeypatch):
    source = {'id': 'r1', 'version': 1, 'definition': {'field': 'amount', 'op': 'gte', 'value': 5},
              'system_id': 's1', 'effective_from': date(2025, 1, 1), 'effective_to': None}
    calls = []

    class Connection:
        def rollback(self):
            calls.append('rollback')

        @contextmanager
        def transaction(self):
            calls.append('transaction')
            yield

        def execute(self, query, args=None):
            calls.append(query.strip())
            if query.strip().startswith('SELECT'):
                assert calls[2] == 'SET TRANSACTION READ ONLY'
                assert args == ('bank-1', ['rule:r1:v1'])
            return self

        def fetchall(self):
            return [source]

    @contextmanager
    def connection():
        yield Connection()

    monkeypatch.setattr(bank_reader, 'connect', connection)
    rules = bank_reader.ReadOnlyBankRepository().evidence_rules('bank-1', ['rule:r1:v1'])
    rules[0]['definition']['value'] = 99
    assert source['definition']['value'] == 5
    assert all(not command.startswith(('INSERT', 'UPDATE', 'DELETE')) for command in calls)
