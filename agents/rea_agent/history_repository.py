"""Dedicated bounded history reads; never shares the knowledge-base connection."""
import os
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from bank_repository.connection import verify_dsn, validate_identity


class HistorySourceError(ValueError):
    """Safe to report: never includes driver messages or connection values."""


class HistoryConnectionLimits(BaseModel):
    connect_timeout_seconds: int = Field(default=8, ge=1, le=60)
    statement_timeout_ms: int = Field(default=15000, ge=1, le=120000)
    maximum_records: int = Field(default=100000, ge=1, le=100000)


class ReadOnlyHistoryRepository:
    def historical_records(self, mapping, bank_id, fields, limit):
        from .history_source import historical_query, historical_parameters
        limits = HistoryConnectionLimits()
        if not fields or not 1 <= limit <= limits.maximum_records:
            raise HistorySourceError("Invalid historical query bounds")
        dsn = os.environ.get("REA_HISTORY_DATABASE_URL")
        project = os.environ.get("REA_HISTORY_PROJECT_REF")
        if not dsn or not project:
            raise HistorySourceError("REA_HISTORY_DATABASE_URL and REA_HISTORY_PROJECT_REF are required")
        if mapping.dataset_column is None:
            raise HistorySourceError("Historical replay requires dataset_column and dataset_id in REA_HISTORY_MAPPING")
        try:
            if any(os.getenv(k) for k in ("PGSERVICE", "PGHOSTADDR", "PGOPTIONS")):
                raise ValueError()
            verify_dsn(dsn, project, allow_pooler=True)
            if not Path(conninfo_to_dict(dsn)["sslrootcert"]).is_file():
                raise ValueError()
        except Exception:
            raise HistorySourceError("Historical connection configuration is invalid") from None
        try:
            with psycopg.connect(dsn, connect_timeout=limits.connect_timeout_seconds,
                                 row_factory=dict_row) as connection:
                connection.read_only = True
                with connection.transaction():
                    connection.execute("SELECT set_config('statement_timeout', %s, true)",
                                       (str(limits.statement_timeout_ms),))
                    validate_identity(connection, project)
                    return connection.execute(historical_query(mapping, fields),
                                              historical_parameters(mapping, bank_id, limit)).fetchall()
        except Exception:
            raise HistorySourceError("Historical database connection, identity verification or SELECT failed") from None
