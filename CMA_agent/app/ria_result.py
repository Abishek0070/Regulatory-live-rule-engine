"""Provisional review-capable CMA_RESULT extension; external team contract pending."""
from typing import Literal, Any
from uuid import uuid4
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class REACompatibility(StrictRecord):
    rule_needed: Literal['YES','NOT_ESTABLISHED','UNDETERMINED']
    dsl_status: Literal['SUPPORTED','UNSUPPORTED','NOT_ASSESSED','NOT_APPLICABLE']
    proposal_status: Literal['NOT_GENERATED']
    human_approval_required: Literal[True]
    reason: str


class ReviewOutcome(StrictRecord):
    obligation_id: str = Field(min_length=1)
    obligation_description: str = Field(min_length=1)
    regulatory_source: dict[str, Any]
    source_evidence: dict[str, Any]
    requirement_type: str | None
    classification: Literal["HUMAN_REVIEW"]
    normalized_requirement: dict[str, Any] | None
    retrieved_evidence: list[dict[str, Any]]
    retrieval_status: Literal["COMPLETE", "PARTIAL", "UNAVAILABLE", "NO_MATCH"]
    registry_supported: bool | None
    registry: dict[str, Any] | None = None
    matched_policies: list[dict[str, Any]] = Field(default_factory=list)
    matched_controls: list[dict[str, Any]] = Field(default_factory=list)
    matched_rules: list[dict[str, Any]] = Field(default_factory=list)
    identified_gaps: list[dict[str, Any]] = Field(default_factory=list)
    executable_rule_applicability: Literal["NOT_ASSESSED"] = "NOT_ASSESSED"
    comparison_status: Literal["NOT_VERIFIED"] = "NOT_VERIFIED"
    comparison_eligible: bool = False
    comparison_blockers: list[str] = Field(default_factory=list)
    evidence_trust: str = "UNVERIFIED"
    retrieval_completeness: dict[str, Any] = Field(default_factory=dict)
    comparison_attempted: bool = False
    comparison_completed: bool = False
    comparison_evidence: list[dict[str, Any]] = Field(default_factory=list)
    existing_rule: dict[str, Any] | None = None
    routing_recommendation: Literal["OWNER_REVIEW", "OWNER_APPROVAL"] = "OWNER_REVIEW"
    human_review_required: Literal[True]
    human_review_reason: str = Field(min_length=1)
    rea_compatibility: REACompatibility | None = None


class Approval(StrictRecord):
    status: Literal["PENDING"] = "PENDING"
    approved_by: None = None
    approved_at: None = None


class Processing(StrictRecord):
    status: Literal["REVIEW_REQUIRED"] = "REVIEW_REQUIRED"
    error: None = None


class CMAReviewResult(StrictRecord):
    schema_version: Literal["2.0-provisional"] = "2.0-provisional"
    message_id: str = Field(default_factory=lambda: str(uuid4()))
    workflow_id: str
    task_id: str
    correlation_id: str
    tenant_id: str
    source_agent: Literal["CMA"] = "CMA"
    target_agent: Literal["ORCHESTRATOR"] = "ORCHESTRATOR"
    message_type: Literal["CMA_RESULT"] = "CMA_RESULT"
    status: Literal["REVIEW"] = "REVIEW"
    reason: str = "One or more obligations require human review"
    processing: Processing = Field(default_factory=Processing)
    obligations: list[ReviewOutcome] = Field(min_length=1)
    approval: Approval = Field(default_factory=Approval)

    @model_validator(mode="after")
    def unique(self):
        identities = [obligation.obligation_id for obligation in self.obligations]
        if len(identities) != len(set(identities)):
            raise ValueError("Duplicate CMA review obligation")
        return self


class GenericOutcome(ReviewOutcome):
    classification: Literal["FULL", "PARTIAL", "NEW", "HUMAN_REVIEW"]
    comparison_status: Literal["COVERED", "PARTIALLY_COVERED", "NOT_COVERED", "NOT_VERIFIED"] = "NOT_VERIFIED"
    human_review_required: bool
    human_review_reason: str = ""


class CMAGenericResult(CMAReviewResult):
    status: Literal["COMPLETED", "REVIEW"]
    obligations: list[GenericOutcome] = Field(min_length=1)
    processing: "GenericProcessing"

    @model_validator(mode="after")
    def status_matches(self):
        review = any(item.classification == "HUMAN_REVIEW" for item in self.obligations)
        if (self.status == "REVIEW") != review:
            raise ValueError("Task status disagrees with per-obligation review outcomes")
        return self


class GenericProcessing(StrictRecord):
    status: Literal["COMPLETE", "REVIEW_REQUIRED"]
    error: None = None


CMAGenericResult.model_rebuild()
