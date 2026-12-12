"""Workflow integration and immutable draft publication."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os

import httpx
from psycopg.types.json import Jsonb

from agents.RIA_agent.artifact_storage import read_artifact, storage_config, validate_citations
from .bank_reader import ReadOnlyBankRepository
from workflow_events import emit
from .engineering import Provider, ProviderFailure, canonical, digest
from .intake import read_handoff
from .config import ReaSettings
from .lifecycle import execute, persist, load


def bank_context(mapping):
    repository = ReadOnlyBankRepository()
    evidence_ids = [e["id"] for row in mapping.selected if row.tag != "NEW" for e in row.evidence]
    rules = repository.evidence_rules(mapping.bank_id, evidence_ids) if evidence_ids else []
    return (repository.field_catalogue(), repository.relationships(),
            {f"rule:{r['id']}:v{r['version']}": r for r in rules})


def publish(client, key, name, value, *, settings=None):
    settings = settings or ReaSettings.from_env()
    data = (value if isinstance(value, str) else canonical(value)).encode()
    checksum = sha256(data).hexdigest()
    path = f"{key}/{checksum}/{name}"
    url = "/storage/v1/object/" + settings.output_bucket + "/" + path
    res = client.post(url, content=data, headers={"Content-Type": "text/plain" if name.endswith(".dsl") else "application/json", "x-upsert": "false"})
    if res.status_code in (400, 409):
        existing = client.get("/storage/v1/object/authenticated/" + settings.output_bucket + "/" + path)
        existing.raise_for_status()
        if existing.content != data:
            raise ValueError("Stored artifact differs")
    else:
        res.raise_for_status()
    return {"bucket": settings.output_bucket, "object_path": path, "sha256": checksum}


def run(key, row, database, obligation_id=None):
    settings = ReaSettings.from_env()
    ref = row["cma_result"]["rea_handoff"]
    base, headers = storage_config()
    with database() as registry, httpx.Client(base_url=base, headers=headers, timeout=settings.storage_timeout_seconds, trust_env=False) as blob:
        registry.autocommit = False
        if not registry.execute("SELECT pg_try_advisory_xact_lock(hashtextextended(%s,0)) AS locked", (str(key),)).fetchone()["locked"]:
            raise ValueError("REA execution is already running")
        mapping = read_handoff(blob, key, ref)
        if (str(mapping.artifact_id) != str(row["artifact_id"]) or mapping.sha256 != row["handoff_sha256"]
                or str(mapping.job_id) != str(row["job_id"])):
            raise ValueError("CMA input lineage mismatch")
        gate_rows = registry.execute("SELECT * FROM regulatory.rea_gate_decisions WHERE workflow_id=%s AND cma_sha256=%s",
                                      (key, ref["sha256"])).fetchall()
        gates = {str(g["obligation_id"]): g for g in gate_rows}
        if obligation_id is not None:
            selected = next((item for item in mapping.selected if item.obligation_id == obligation_id), None)
            if selected is None:
                raise ValueError("Obligation is unavailable for rule engineering")
            gate = gates.get(str(selected.obligation_id))
            if selected.tag != "NEW" and (not gate or gate["cma_tag"] != selected.tag):
                raise ValueError("A current per-obligation verification decision is required")
            if gate and gate["reviewer_decision"] == "STOP":
                emit("REA", "OBLIGATION_STOPPED", canonical({"obligation_id": str(selected.obligation_id), "cma_sha256": ref["sha256"]}), key=key)
                result = {"status": "STOPPED", "report": {"obligation_id": str(selected.obligation_id)}}
                persist(registry, key, selected.obligation_id, ref["sha256"], result)
                return result
        approved = registry.execute("SELECT object_path FROM regulatory.cma_ready WHERE artifact_id=%s AND sha256=%s",
                                    (mapping.artifact_id, mapping.sha256)).fetchone()
        if not approved:
            raise ValueError("Missing approved artifact")
        version = int(approved["object_path"].split("/")[1][1:])
        handoff = read_artifact(mapping.job_id, version, mapping.sha256, bucket="cma-handoffs")
        audit = read_artifact(mapping.job_id, version, handoff["extraction_sha256"])
        original = {str(item["obligation_id"]): item for item in audit["obligations"]}
        fields, links, rules = bank_context(mapping)
        settings = ReaSettings.from_env()
        with httpx.Client(timeout=settings.provider.timeout_seconds, trust_env=False) as inference:
            provider = Provider(inference)
            def process(item):
                oid = str(item.obligation_id)
                def event(stage, detail):
                    emit("REA", stage, canonical(detail), key=key)
                try:
                    source = original[oid]
                    if source["statement"] != item.statement:
                        raise ValueError("RIA and CMA statement mismatch")
                    validate_citations(source, audit["sha256"])
                    existing = [rules[e["id"]] for e in item.evidence if e["id"] in rules]
                    gate = gates.get(oid)
                    if item.tag != "NEW" and (not gate or gate["cma_tag"] != item.tag):
                        return {"context": item.model_dump(mode="json"), "status": "GATE_REQUIRED",
                                "report": {"obligation_id": oid, "reason": "Per-obligation review required"}}
                    if gate and gate["reviewer_decision"] == "STOP":
                        return {"context": item.model_dump(mode="json"), "status": "STOPPED",
                                "report": {"obligation_id": oid, "reason": "Reviewer stopped engineering"}}
                    ctx = {**item.model_dump(mode="json"), "workflow_id": str(key), "fields": fields,
                           "document_id": audit["sha256"], "source": source, "relationships": links,
                           "citations": [source["citation"], *source.get("citations", [])], "existing_rules": existing,
                           "parents": [dict(rule_id=r["id"],version=r["version"],checksum=digest(r["definition"])) for r in existing],
                           "strategy": gate["strategy"] if gate else None,
                           "human_instruction": gate["human_instruction"] if gate else None,
                           "existing_rules": existing if item.tag != "NEW" else []}
                    return execute(ctx, provider, event, settings, mapping.bank_id)
                except Exception as exc:
                    detail = {"obligation_id": oid, "error": str(exc) if isinstance(exc, ProviderFailure) else type(exc).__name__}
                    event("TECHNICAL_FAILURE", detail)
                    return {"context": item.model_dump(mode="json"), "status": "TECHNICAL_FAILURE", "report": detail}
            selected_items = [selected] if obligation_id is not None else mapping.selected
            results = []
            for item in selected_items:
                previous = registry.execute("SELECT * FROM regulatory.rea_draft_lifecycle WHERE workflow_id=%s AND obligation_id=%s", (key, item.obligation_id)).fetchone()
                if previous and previous["input_sha256"] == ref["sha256"]:
                    result = previous["package"]
                else:
                    result = process(item)
                    persist(registry, key, item.obligation_id, ref["sha256"], result)
                results.append(result)
            if obligation_id is not None:
                return {**results[0], "checksum": digest(results[0])}
        emit("REA", "REA_COMPLETED", canonical({"statuses": [r["status"] for r in results]}), key=key)
        return {"results": results}
