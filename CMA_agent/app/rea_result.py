"""External, proposed v1 projection for the Orchestrator."""
from datetime import date
from typing import Literal, Annotated, Self
from uuid import uuid4
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

ID = Annotated[str, StringConstraints(min_length=1)]
Scalar = str | int | bool


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Source(Record):
    document_id: ID
    clause_id: ID


class Policy(Record):
    policy_id: ID
    version: ID
    section: ID


class Rule(Record):
    rule_id: ID
    version: int = Field(gt=0)


class Condition(Record):
    field: Literal["txn.amount", "txn.channel", "txn.currency", "customer.pan_verified"]
    operator: Literal["EQ","GTE"]
    value: Scalar

    @model_validator(mode="after")
    def registry_types(self) -> Self:
        expected = {"txn.amount": int, "txn.channel": str, "txn.currency": str,
                    "customer.pan_verified": bool}[self.field]
        if type(self.value) is not expected:
            raise ValueError("Condition value does not match the provisional field registry")
        if self.operator == "GTE" and self.field != "txn.amount":
            raise ValueError("GTE requires a numeric field")
        return self


class Gap(Record):
    field: ID
    operator: ID
    existing_value: Scalar
    required_value: Scalar
    gap_type: ID


class Requirements(Record):
    conditions: list[Condition] = Field(min_length=1)
    condition_logic: Literal["AND","OR"]
    required_action: Literal["BLOCK"]
    severity: ID
    effective_date: date


class Evidence(Record):
    regulatory_clause: ID
    comparison_method: Literal["DETERMINISTIC"]


class Outcome(Record):
    obligation_id: ID
    classification: Literal["FULL","PARTIAL","NEW"]
    regulatory_source: Source
    obligation_description: ID
    matched_policies: list[Policy]
    existing_rule: Rule | None
    identified_gaps: list[Gap]
    rule_requirements: Requirements
    evidence: Evidence

    @model_validator(mode="after")
    def consistent(self):
        if (self.existing_rule is None) != (self.classification=="NEW"):
            raise ValueError("Existing rule inconsistent with classification")
        if self.classification=="FULL" and self.identified_gaps:
            raise ValueError("FULL contains a gap")
        if self.classification=="PARTIAL" and not self.identified_gaps:
            raise ValueError("PARTIAL requires a verified gap")
        if self.evidence.regulatory_clause != self.regulatory_source.clause_id:
            raise ValueError("Clause evidence mismatch")
        return self


class Approval(Record):
    status: Literal["PENDING"]
    approved_by: None
    approved_at: None


class Processing(Record):
    status: Literal["COMPLETED"]
    error: None


class CMAResult(Record):
    schema_version: Literal["1.0"]
    message_id: ID
    workflow_id: ID
    task_id: ID
    correlation_id: ID
    tenant_id: ID
    source_agent: Literal["CMA"]
    target_agent: Literal["ORCHESTRATOR"]
    message_type: Literal["CMA_RESULT"]
    processing: Processing
    obligations: list[Outcome] = Field(min_length=1)
    approval: Approval

    @model_validator(mode="after")
    def unique_obligations(self):
        ids=[item.obligation_id for item in self.obligations]
        if len(ids)!=len(set(ids)):
            raise ValueError("Duplicate obligation ID")
        return self


def pending_result(**fields):
    """Create a new draft. Wire validation requires all emitted properties."""
    return CMAResult(**fields, schema_version="1.0", message_id=str(uuid4()),
                     source_agent="CMA", target_agent="ORCHESTRATOR", message_type="CMA_RESULT",
                     processing=Processing(status="COMPLETED",error=None),
                     approval=Approval(status="PENDING",approved_by=None,approved_at=None))
