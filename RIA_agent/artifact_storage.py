import hashlib
import json
import logging
import os
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field, StringConstraints


BUCKET = "ria-artifacts"
CMA_BUCKET = "cma-handoffs"


class ArtifactStorageError(Exception):
    pass


def storage_config():
    base_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_STORAGE_KEY")
    origin = urlsplit(base_url)
    if not key or origin.scheme != "https" or not origin.hostname or origin.username or origin.path or origin.query or origin.fragment:
        raise ArtifactStorageError("Supabase Storage is not configured")

    return base_url, {"Authorization": f"Bearer {key}", "apikey": key}


def read_artifact(job, version, digest, *, bucket=BUCKET):
    base_url, headers = storage_config()
    path = f"{job}/v{version}/{digest}.json"
    with httpx.Client(timeout=30, trust_env=False) as client:
        response = client.get(f"{base_url}/storage/v1/object/authenticated/{bucket}/{path}", headers=headers)
    if response.is_success and hashlib.sha256(response.content).hexdigest() == digest:
        return response.json()
    return None


def upload_artifact(job_id, version, data, *, transport=None, bucket=BUCKET):
    base_url, headers = storage_config()
    digest = hashlib.sha256(data).hexdigest()
    path = f"{job_id}/v{version}/{digest}.json"
    url = f"{base_url}/storage/v1/object/{bucket}/{path}"
    try:
        with httpx.Client(timeout=30, trust_env=False, transport=transport) as client:
            response = client.post(url, content=data, headers={
                **headers, "Content-Type": "application/json", "x-upsert": "false",
            })
            if response.status_code in (400, 409):
                existing = client.get(f"{base_url}/storage/v1/object/authenticated/{bucket}/{path}",
                                      headers=headers)
                if existing.is_success and existing.content == data:
                    return bucket, path, digest
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise ArtifactStorageError("Could not store the extraction artifact") from exc
    return bucket, path, digest


Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
TextValue = str | list[str] | None


class Projection(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")


class Metadata(Projection):
    regulator: str
    source_url: str


class Citation(Projection):
    ref: str = Field(min_length=1)
    page: int = Field(ge=1)
    quote: str = Field(min_length=1)
    clause: str | None = None
    heading: str | None = None


class SourceCitation(Citation):
    text: str
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    document_sha256: Digest


def mapping_citations(item, digest):
    citations = []
    for raw in [item["citation"], *item.get("citations", [])]:
        source = SourceCitation.model_validate(raw)
        if (source.document_sha256 != digest or source.end > len(source.text)
                or source.text[source.start:source.end] != source.quote):
            raise ValueError("Invalid citation binding")
        citation = Citation.model_validate(source.model_dump(exclude_none=True))
        if citation not in citations:
            citations.append(citation)
    return citations


class Obligation(Projection):
    obligation_id: str
    statement: str = Field(min_length=1)
    requirement_type: TextValue = None
    responsible_entities: TextValue = None
    conditions: TextValue = None
    exceptions: TextValue = None
    deadline: TextValue = None
    semantic_classifications: TextValue = None
    regulatory_dependencies: TextValue = None
    citations: list[Citation] = Field(min_length=1)


class Handoff(Projection):
    schema_version: Literal["2.0"] = "2.0"
    job_id: str
    artifact_version: int = Field(ge=1)
    extraction_sha256: Digest
    document_sha256: Digest
    document: Metadata
    obligations: list[Obligation] = Field(min_length=1)
    validation_status: Literal["validated"] = "validated"


def project(data, job, version, audit_digest):
    if hashlib.sha256(data).hexdigest() != audit_digest:
        raise ValueError("Extraction checksum mismatch")
    source = json.loads(data)
    if source["job_id"] != str(job):
        raise ValueError("Extraction job mismatch")
    seen = set()
    obligations = []
    for item in source["obligations"]:
        fields = dict(item, citations=mapping_citations(item, source["sha256"]))
        fields.setdefault("semantic_classifications", item.get("potential_change", {}).get("area"))
        obligation = Obligation.model_validate(fields)
        identifier = UUID(obligation.obligation_id)
        if identifier in seen or not obligation.statement.strip():
            raise ValueError("Invalid obligation identity or statement")
        seen.add(identifier)
        obligations.append(obligation)
    output = Handoff(job_id=str(job), artifact_version=version, extraction_sha256=audit_digest,
                     document_sha256=source["sha256"], document=source["document"], obligations=obligations)
    payload = output.model_dump()
    for entry, obligation in zip(payload["obligations"], obligations):
        entry["citations"] = [citation.model_dump(exclude_none=True) for citation in obligation.citations]
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def publish(job, connect):
    with connect() as conn:
        row = conn.execute("""
            SELECT a.id,a.version,o.sha256,convert_to(a.payload::text,'UTF8')
            FROM regulatory.artifact_versions a JOIN regulatory.artifact_objects o ON o.artifact_id=a.id
            WHERE a.job_id=%s AND NOT EXISTS (
                SELECT 1 FROM regulatory.cma_ready e WHERE e.artifact_id=a.id)
        """, (job,)).fetchone()
        if row is None:
            return
        artifact, version, checksum, data = row
        body = project(bytes(data), job, version, checksum)
        bucket, path, digest = upload_artifact(job, version, body, bucket=CMA_BUCKET)
        conn.execute("""
            INSERT INTO regulatory.cma_ready(artifact_id,job_id,bucket,object_path,sha256,schema_version)
            VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (artifact_id) DO NOTHING
        """, (artifact, job, bucket, path, digest, Handoff.model_fields["schema_version"].default))


def try_publish(job, connect):
    try:
        publish(job, connect)
        return True
    except Exception as exc:
        logging.getLogger(__name__).error("CMA handoff pending for job %s (%s)", job, type(exc).__name__)
        return False


if __name__ == "__main__":
    from dotenv import load_dotenv
    from .service import db

    load_dotenv()
    with db() as conn:
        jobs = conn.execute("""
            SELECT a.job_id FROM regulatory.artifact_versions a
            JOIN regulatory.artifact_objects o ON o.artifact_id=a.id
            LEFT JOIN regulatory.cma_ready e ON e.artifact_id=a.id WHERE e.artifact_id IS NULL
            ORDER BY a.created_at
        """).fetchall()
    outcomes = [try_publish(job, db) for (job,) in jobs]
    raise SystemExit(0 if all(outcomes) else 1)
