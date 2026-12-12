"""REA's query-only bank boundary. Connections never escape this module."""
from contextlib import contextmanager
from copy import deepcopy

from bank_repository.connection import connect


class ReadOnlyBankRepository:
    def historical_records(self, mapping, bank_id, fields, limit):
        from .history_source import historical_query, historical_parameters
        if not fields or not 1 <= limit <= 100000:
            raise ValueError("Invalid historical query bounds")
        with self._read() as connection:
            return deepcopy(connection.execute(historical_query(mapping, fields), historical_parameters(mapping, bank_id, limit)).fetchall())

    @contextmanager
    def _read(self):
        with connect() as connection:
            # Connection identity checks may already have started a transaction.
            connection.rollback()
            with connection.transaction():
                connection.execute("SET TRANSACTION READ ONLY")
                yield connection

    def field_catalogue(self):
        with self._read() as connection:
            rows = connection.execute("""SELECT table_name,column_name,data_type
                FROM information_schema.columns WHERE table_schema='bank'
                ORDER BY table_name,ordinal_position""").fetchall()
        return {f"{r['table_name']}.{r['column_name']}": r['data_type'] for r in rows}

    def relationships(self):
        with self._read() as connection:
            return deepcopy(connection.execute("""SELECT c.conrelid::regclass::text AS origin,
                pg_get_constraintdef(c.oid) AS relationship FROM pg_constraint c
                WHERE c.contype='f' AND c.connamespace='bank'::regnamespace
                ORDER BY origin,relationship""").fetchall())

    def evidence_rules(self, bank_id, evidence_ids):
        with self._read() as connection:
            rows = connection.execute("""SELECT id,version,definition,system_id,
                effective_from,effective_to FROM bank.rules WHERE bank_id=%s
                AND ('rule:' || id || ':v' || version::text) = ANY(%s)""",
                (bank_id, list(evidence_ids))).fetchall()
        return [{**deepcopy(r), "effective_from": r["effective_from"].isoformat(),
                 "effective_to": r["effective_to"].isoformat() if r["effective_to"] else None} for r in rows]
