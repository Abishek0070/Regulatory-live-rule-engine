"""Server-configured mapping from demo-bank history to detached PRISM fixtures."""
from decimal import Decimal
from typing import Literal
from psycopg import sql
from typing import Annotated
from pydantic import BaseModel, Field, ConfigDict, model_validator
from .backtesting import BacktestDataSource


Identifier = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")]
SourceColumn = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$")]


class HistoryMapping(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    schema_name: Identifier = Field(default="bank", alias="schema")
    table: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    order_column: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    bank_column: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    fields: dict[str, SourceColumn]
    dataset_column: Identifier | None = None
    dataset_id: str | None = Field(default=None, min_length=1, max_length=256)
    expected_column: SourceColumn | None = None
    expected_actions_column: SourceColumn | None = None
    labels_trusted: bool = False
    label_reference: str | None = Field(default=None, min_length=1, max_length=256)
    version: str = "unspecified"
    source_kind: Literal["synthetic_demo", "real_historical"] = "synthetic_demo"

    @model_validator(mode="after")
    def paired_dataset(self):
        if any(key.startswith('__rea_') for key in self.fields):
            raise ValueError("Reserved historical field alias")
        if self.expected_actions_column and not self.expected_column:
            raise ValueError("Action labels require decision labels")
        if self.labels_trusted and (not self.expected_column or not self.label_reference or not self.label_reference.strip()):
            raise ValueError("Trusted labels require an explicit column and review reference")
        if (self.dataset_column is None) != (self.dataset_id is None):
            raise ValueError("dataset_column and dataset_id must be configured together")
        if self.dataset_id is not None and (not self.dataset_id.strip() or '\x00' in self.dataset_id):
            raise ValueError("Invalid dataset_id")
        return self


class RepositoryBacktestSource(BacktestDataSource):
    def __init__(self, repository, mapping, bank_id):
        self.repository, self.mapping, self.bank_id = repository, mapping, bank_id

    def snapshot(self, fields, limit):
        mapping = self.mapping
        if not set(fields) <= mapping.fields.keys():
            raise ValueError("Historical field mapping is incomplete")
        rows = self.repository.historical_records(mapping, self.bank_id, fields, limit)
        records = []
        for row in rows:
            record = {"fixture": {name: float(row[name]) if isinstance(row[name], Decimal) else row[name] for name in fields}}
            if mapping.expected_column:
                record["expected"] = row.get('__rea_expected')
            if mapping.expected_actions_column:
                record["expected_actions"] = row.get('__rea_expected_actions')
            records.append(record)
        return {"identifier": mapping.table, "type": mapping.source_kind, "version": mapping.version,
                "bank_id": self.bank_id, "dataset_id": mapping.dataset_id,
                "labels_available": mapping.expected_column is not None,
                "labels_trusted": mapping.labels_trusted, "label_reference": mapping.label_reference}, records


def historical_query(mapping, fields):
    columns = [sql.SQL("{} AS {}").format(sql.Identifier(mapping.fields[f]), sql.Identifier(f)) for f in fields]
    for column, alias in ((mapping.expected_column, '__rea_expected'), (mapping.expected_actions_column, '__rea_expected_actions')):
        if column:
            columns.append(sql.SQL("{} AS {}").format(sql.Identifier(column), sql.Identifier(alias)))
    dataset_filter = (sql.SQL(" AND {}=%s").format(sql.Identifier(mapping.dataset_column))
                      if mapping.dataset_column is not None else sql.SQL(""))
    return sql.SQL("SELECT {} FROM {}.{} WHERE {}=%s{} ORDER BY {} LIMIT %s").format(
        sql.SQL(",").join(columns),
        sql.Identifier(mapping.schema_name), sql.Identifier(mapping.table), sql.Identifier(mapping.bank_column),
        dataset_filter, sql.Identifier(mapping.order_column))


def historical_parameters(mapping, bank_id, limit):
    return ((bank_id, mapping.dataset_id, limit) if mapping.dataset_column is not None else (bank_id, limit))
