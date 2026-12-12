"""Read a workflow-bound CMA mapping using REA's authenticated storage client."""
import hashlib
from typing import Literal
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator


class MappedObligation(BaseModel):
    model_config = ConfigDict(extra="allow")
    obligation_id: UUID
    statement: str = Field(min_length=1)
    tag: Literal["NEW", "PARTIAL", "COVERED"]
    rationale: str
    gaps: list[str]
    evidence: list[dict]


class MappingInput(BaseModel):
    workflow_id: UUID
    job_id: UUID
    artifact_id: UUID
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    bank_id: str = Field(min_length=1)
    obligations: list[MappedObligation] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_obligations(self):
        if len({item.obligation_id for item in self.obligations}) != len(self.obligations):
            raise ValueError("Duplicate obligation identifier in CMA mapping")
        return self

    @property
    def selected(self):
        # Routing and per-obligation verification belong to REA, not intake.
        return tuple(self.obligations)


class GateDecision(BaseModel):
    """Reviewer choice bound to the immutable CMA handoff checksum."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    workflow_id: UUID
    obligation_id: UUID
    tag: Literal["COVERED", "PARTIAL", "NEW"]
    strategy: Literal["REFINE_EXISTING", "STOP", "GAP_ONLY", "COMPLETE_RULE"] | None = None
    human_instruction: str | None = Field(default=None, max_length=4000)
    reviewer_decision: Literal["CONTINUE", "STOP"]
    cma_checksum: str = Field(pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def strategy_matches_tag(self):
        allowed = {"COVERED": {"REFINE_EXISTING", "STOP"},
                   "PARTIAL": {"GAP_ONLY", "COMPLETE_RULE"}, "NEW": {None}}
        if self.strategy not in allowed[self.tag]:
            raise ValueError("Strategy is not valid for the CMA tag")
        if self.tag == "NEW" and self.reviewer_decision != "CONTINUE":
            raise ValueError("NEW obligations proceed without an additional gate")
        if self.strategy == "STOP" and self.reviewer_decision != "STOP":
            raise ValueError("STOP strategy requires a STOP reviewer decision")
        if self.strategy not in (None, "STOP") and self.reviewer_decision != "CONTINUE":
            raise ValueError("Engineering strategies require CONTINUE")
        return self


class Envelope(BaseModel):
    source_agent: Literal["CMA"]
    schema_version: Literal["1.0"]
    mapping: MappingInput


def read_handoff(client: httpx.Client, workflow_id: UUID, reference: dict) -> MappingInput:
    """Client must have the trusted storage base URL and REA read credentials."""
    digest = reference.get("sha256")
    if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("Invalid handoff checksum")
    path = f"{workflow_id}/v1/{digest}.json"
    if reference.get("bucket") != "rea-handoff" or reference.get("object_path") != path:
        raise ValueError("Invalid CMA handoff reference")
    response = client.get(f"/storage/v1/object/authenticated/rea-handoff/{path}", follow_redirects=False)
    response.raise_for_status()
    if hashlib.sha256(response.content).hexdigest() != digest:
        raise ValueError("CMA handoff checksum mismatch")
    mapping = Envelope.model_validate_json(response.content).mapping
    if mapping.workflow_id != workflow_id:
        raise ValueError("CMA workflow mismatch")
    return mapping
