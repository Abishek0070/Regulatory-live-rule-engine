"""Provisional, signed-Orchestrator assertion of RIA responsibility.

This validates message provenance, not the regulatory PDF. The agreed team
attestation contract may supersede these fields.
"""
import os
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from app.kb import checksum


class UpstreamProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["RIA_VERIFIED", "LOCAL_DEMO"]
    source_agent: Literal["RIA", "LOCAL_UPLOAD"]
    ria_artifact_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    verification_status: Literal["VERIFIED", "NOT_ASSERTED"]
    ria_job_id: str = Field(min_length=1)


def local_demo_enabled():
    return os.getenv("CMA_MODE") == "local-secure" and os.getenv("CMA_CONSOLE_MODE") == "loopback-demo"


def demo_assertion(ria: dict) -> dict:
    """Called only after loopback console authorization, never from browser JSON."""
    return UpstreamProvenance(mode="LOCAL_DEMO", source_agent="LOCAL_UPLOAD",
        ria_artifact_sha256=checksum(ria), verification_status="NOT_ASSERTED",
        ria_job_id=ria["job_id"]).model_dump()


def assess_provenance(assertion: dict | None, ria: dict) -> tuple[str, list[str]]:
    """Only a verified signed envelope may supply `assertion` to this function."""
    if assertion is None:
        return "UNAVAILABLE", ["UPSTREAM_RIA_PROVENANCE_MISSING"]
    try:
        claim = UpstreamProvenance.model_validate(assertion)
    except Exception:
        return "UNAVAILABLE", ["UPSTREAM_RIA_PROVENANCE_INVALID"]
    if claim.ria_artifact_sha256 != checksum(ria) or claim.ria_job_id != ria["job_id"]:
        return "UNAVAILABLE", ["UPSTREAM_RIA_PROVENANCE_MISMATCH"]
    if claim.mode == "RIA_VERIFIED":
        if claim.source_agent == "RIA" and claim.verification_status == "VERIFIED":
            return "RIA_VERIFIED", []
        return "UNAVAILABLE", ["UPSTREAM_RIA_PROVENANCE_INVALID"]
    if claim.source_agent == "LOCAL_UPLOAD" and claim.verification_status == "NOT_ASSERTED" and local_demo_enabled():
        return "LOCAL_DEMO", []
    return "UNAVAILABLE", ["LOCAL_DEMO_PROVENANCE_DENIED"]
