"""Database-independent T06 draft rule generation models."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ParentRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule_id: str = Field(min_length=1)
    version: int
    checksum: str = Field(min_length=1)


class Condition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["condition"] = "condition"
    field: str = Field(min_length=1)
    operator: str = Field(min_length=1)
    value: Any


class ConditionGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["group"] = "group"
    logical_operator: str
    children: list["ConditionNode"] = Field(min_length=1)


ConditionNode = Condition | ConditionGroup
ConditionGroup.model_rebuild()


class RuleMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    effective_date: str = Field(min_length=1)
    severity: str = Field(min_length=1)
    priority: int


class RuleAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action_type: str = Field(min_length=1)
    parameters: dict[str, Any] = Field(default_factory=dict)


class RuleConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = True


class RegulatorySourceReference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: str
    clause_id: str


class Traceability(BaseModel):
    model_config = ConfigDict(extra="forbid")
    obligation_id: str
    regulatory_source: RegulatorySourceReference
    evidence_references: list[str] = Field(min_length=1)


class PrismRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule_id: str
    version: int = Field(ge=1)
    status: Literal["DRAFT"] = "DRAFT"
    classification: Literal["FULL", "PARTIAL", "NEW"]
    parent_rule: ParentRule | None = None
    metadata: RuleMetadata
    conditions: ConditionGroup
    actions: list[RuleAction] = Field(min_length=1)
    configuration: RuleConfiguration
    traceability: Traceability


class PrismDsl(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dsl_schema_version: Literal["1.0"] = "1.0"
    rule: PrismRule


class ValidationIssue(BaseModel):
    error_code: str
    json_path: str
    message: str
    correction_required: bool = True


class ValidationReport(BaseModel):
    validation_status: Literal["PASSED", "FAILED", "BLOCKED"]
    errors: list[ValidationIssue] = Field(default_factory=list)
    schema_version: str = "1.0"
    registry_versions: dict[str, str] = Field(default_factory=dict)
    validation_history: list[str] = Field(default_factory=list)


class ChangeDiff(BaseModel):
    added_elements: list[str] = Field(default_factory=list)
    modified_elements: list[str] = Field(default_factory=list)
    removed_elements: list[str] = Field(default_factory=list)
    unchanged_elements: list[str] = Field(default_factory=list)
    justifications: list[dict[str, str]] = Field(default_factory=list)


class GenerationMetadata(BaseModel):
    execution_id: str
    obligation_id: str
    classification: str
    generation_attempt_count: int
    dsl_schema_version: str
    provider: str
    model: str
    started_at: datetime
    completed_at: datetime
    sanitized_generation_history: list[str] = Field(default_factory=list)


class DraftRulePackage(BaseModel):
    package_version: str = "1.0"
    generation_status: Literal["DRAFT_GENERATED", "GENERATION_FAILED", "BLOCKED"]
    execution_id: str
    correlation_id: str
    obligation_id: str
    rule_dsl: PrismDsl | None = None
    source_context: dict[str, Any] = Field(default_factory=dict)
    change_diff: ChangeDiff
    validation_report: ValidationReport
    generation_metadata: GenerationMetadata
    artifact_checksums: dict[str, str] = Field(default_factory=dict)
    raw_rule_dsl: dict[str, Any] | None = None
