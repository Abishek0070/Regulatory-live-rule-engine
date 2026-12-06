"""Validate and preserve the teammate's versioned RIA extraction payload."""
from datetime import date
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Box(StrictRecord):
    b: float
    l: float
    r: float
    t: float
    coord_origin: str


class Citation(StrictRecord):
    end: int = Field(ge=0)
    start: int = Field(ge=0)
    ref: str = Field(min_length=1)
    bbox: Box
    kind: str = Field(min_length=1)
    page: int = Field(ge=1)
    text: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    heading: str | None = None
    document_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def consistent(self):
        if self.end <= self.start or self.quote != self.text:
            raise ValueError("Citation text or offsets are inconsistent")
        return self


class Change(StrictRecord):
    area: str = Field(min_length=1)
    action: str = Field(min_length=1)
    system: str = Field(min_length=1)


class Obligation(StrictRecord):
    obligation_id: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    deadline: date | None = None
    citation: Citation
    potential_change: Change


class Document(StrictRecord):
    regulator: str = Field(min_length=1)
    source_url: str = Field(pattern=r"^https://")
    expected_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class RiaOutput(StrictRecord):
    schema_version: str = Field(pattern=r"^1\.0$")
    model: str = Field(min_length=1)
    job_id: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    scanner: str = Field(min_length=1)
    document: Document
    obligations: list[Obligation] = Field(min_length=1)

    @model_validator(mode="after")
    def integrity(self):
        if self.document.expected_sha256 and self.document.expected_sha256 != self.sha256:
            raise ValueError("Document hashes disagree")
        if len({o.obligation_id for o in self.obligations}) != len(self.obligations):
            raise ValueError("Duplicate obligation ID")
        if any(o.citation.document_sha256 != self.sha256 for o in self.obligations):
            raise ValueError("Citation document hash disagrees")
        return self


class V3Record(BaseModel):
    # The observed 3.0 artifact has no published closed extension list. Preserve
    # producer metadata while validating all fields CMA relies on.
    model_config = ConfigDict(extra="allow")


class V3Document(V3Record):
    regulator: str = Field(min_length=1)
    source_url: str = Field(pattern=r"^https://")


class V3Obligation(V3Record):
    obligation_id: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    conditions: str | list[str] | list[dict[str, Any]] | None = None
    deadline: str | list[str] | None = None
    exceptions: str | list[str] | None = None
    regulatory_dependencies: str | list[str] | None = None
    requirement_type: str | list[str] | None = None
    responsible_entities: str | list[str] | None = None
    semantic_classifications: str | list[str] | None = None


class RiaOutputV3(V3Record):
    schema_version: Literal["3.0"]
    artifact_version: int = Field(ge=1)
    document: V3Document
    job_id: str = Field(min_length=1)
    obligations: list[V3Obligation] = Field(min_length=1)
    validation_status: Literal["validated"]

    @model_validator(mode="after")
    def unique_obligations(self):
        identities = [item.obligation_id for item in self.obligations]
        if len(identities) != len(set(identities)):
            raise ValueError("Duplicate obligation ID")
        return self


RIA_MODELS = {"1.0": RiaOutput, "3.0": RiaOutputV3}


def parse_ria(raw: dict[str, Any]) -> RiaOutput | RiaOutputV3:
    version = raw.get("schema_version")
    if version not in RIA_MODELS:
        raise ValueError(f"Unsupported RIA schema version: {version}")
    return RIA_MODELS[version].model_validate(raw)


def adapt(raw: dict[str, Any], *, tenant: str, workflow: str, task_id: str) -> dict:
    """Create a reviewable CMA intake, retaining the full original RIA payload."""
    ria = parse_ria(raw)
    source = ria.model_dump(mode="json")
    version = source["schema_version"]
    source_hash = source.get("sha256") or source.get("document_sha256")
    return {
        "schema_version": "1.0", "tenant_id": tenant, "workflow_id": workflow,
        "task_id": task_id, "source_agent": "RIA", "target_agent": "CMA",
        "task_type": "COMPLIANCE_MAPPING", "ria_input": source,
        "payload": {
            "circular_id": source_hash or ria.job_id, "regulator": ria.document.regulator,
            "effective_date": None,
            "obligations": [{"obligation_id": o.obligation_id, "description": o.statement,
                             "citation": o.citation.model_dump(mode="json") if version == "1.0" else None,
                             "deadline": (o.deadline.isoformat() if o.deadline else None) if version == "1.0" else (o.deadline if isinstance(o.deadline, str) else None)}
                            for o in ria.obligations],
        },
    }
