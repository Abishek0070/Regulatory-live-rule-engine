from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Named(Model):
    id: str
    name: str


class System(Named):
    department_id: str


class Profile(Named):
    profile: dict


class ClauseKey(Model):
    document_id: str
    version: int = Field(gt=0)
    id: str


class Clause(Model):
    id: str
    heading: str
    body: str = Field(min_length=1)
    parent_id: str | None = None
    conditions: list[str] = Field(default_factory=list)
    exceptions: list[str] = Field(default_factory=list)
    references: list[ClauseKey] = Field(default_factory=list)


class Window(Model):
    version: int = Field(gt=0)
    effective_from: date
    effective_to: date | None = None

    @model_validator(mode="after")
    def valid_dates(self):
        if self.effective_to is not None and self.effective_to <= self.effective_from:
            raise ValueError("Invalid effective date range")
        return self


class Document(Window):
    id: str
    kind: Literal["policy", "sop"]
    title: str
    clauses: list[Clause] = Field(min_length=1)

    @model_validator(mode="after")
    def hierarchy(self):
        seen = set()
        for clause in self.clauses:
            if clause.id in seen or (clause.parent_id is not None and clause.parent_id not in seen):
                raise ValueError("Duplicate clause or parent must precede child")
            seen.add(clause.id)
        return self


class Predicate(Model):
    field: str
    op: Literal["eq", "lte", "gte"]
    value: int | float | str | bool

    @model_validator(mode="after")
    def validate_operand(self):
        if self.op != "eq" and type(self.value) not in (int, float):
            raise ValueError("Ordered comparisons require a number")
        return self

    def evaluate(self, facts: dict) -> bool | None:
        actual = facts.get(self.field)
        if self.op == "eq":
            return None if actual is None else type(actual) is type(self.value) and actual == self.value
        if type(actual) not in (int, float):
            return None
        return actual <= self.value if self.op == "lte" else actual >= self.value


class Rule(Window):
    id: str
    system_id: str
    definition: Predicate
    clauses: list[ClauseKey] = Field(min_length=1)


class Scenario(Model):
    id: str
    expected: Literal["compliant", "non-compliant", "partially-compliant", "outdated", "conflicting", "missing-control"]
    obligation: str
    explanation: str
    facts: dict = Field(default_factory=dict)


class Dataset(Model):
    bank: Profile
    departments: list[Named]
    systems: list[System]
    documents: list[Document]
    rules: list[Rule]
    scenarios: list[Scenario]

    @model_validator(mode="after")
    def relationships(self):
        departments = {d.id for d in self.departments}
        systems = {s.id for s in self.systems}
        docs = {(d.id, d.version) for d in self.documents}
        rules = {(r.id, r.version) for r in self.rules}
        if any(len(items) != len(keys) for items, keys in (
            (self.departments, departments), (self.systems, systems), (self.documents, docs),
            (self.rules, rules), (self.scenarios, {s.id for s in self.scenarios}),
        )):
            raise ValueError("Duplicate dataset identifier")
        if any(s.department_id not in departments for s in self.systems):
            raise ValueError("Unknown department")
        if any(r.system_id not in systems for r in self.rules):
            raise ValueError("Unknown system")
        clauses = {(d.id, d.version, c.id) for d in self.documents for c in d.clauses}
        refs = [ref for d in self.documents for c in d.clauses for ref in c.references]
        refs.extend(ref for rule in self.rules for ref in rule.clauses)
        if any((ref.document_id, ref.version, ref.id) not in clauses for ref in refs):
            raise ValueError("Unknown clause reference")
        return self
