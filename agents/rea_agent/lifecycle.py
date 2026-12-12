"""REA-only durable draft review. This module has no bank mutation capability."""
import json
import os
from datetime import datetime, timezone
import httpx
from psycopg.types.json import Jsonb
from .config import ReaSettings
from .context_security import build_model_context
from .engineering import Provider, canonical, digest, engineer
from .bank_reader import ReadOnlyBankRepository
from .history_source import HistoryMapping, RepositoryBacktestSource
from .history_repository import ReadOnlyHistoryRepository, HistorySourceError
from .backtesting import approval_eligible
from .retrieval import configured_retrieve


def source_for(bank_id):
    raw = os.environ.get("REA_HISTORY_MAPPING")
    if not raw:
        return None
    try:
        mapping = HistoryMapping.model_validate_json(raw)
    except ValueError:
        # Defer a sanitized failure to backtesting rather than exposing validation input.
        class InvalidHistorySource:
            def snapshot(self, fields, limit):
                raise HistorySourceError("REA_HISTORY_MAPPING is invalid")
        return InvalidHistorySource()
    return RepositoryBacktestSource(ReadOnlyHistoryRepository(), mapping, bank_id)


def redact(value):
    # Preserve report structure while removing deterministic secrets from every string.
    if isinstance(value, dict):
        return {k: redact(v) for k,v in value.items() if k.lower() not in {"password", "api_key", "token", "secret", "credentials"}}
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return build_model_context({"statement": value})[0]["untrusted_evidence_data"]["statement"]
    return value


def execute(context, provider, event, settings, bank_id, previous=None):
    context = dict(context)
    context["existing_rules"], references = configured_retrieve(context, settings.retrieval)
    if context["tag"] != "NEW" and not context["existing_rules"]:
        return {"status": "REVIEW_REQUIRED", "context": context, "report": {"reason": "Verified existing implementation is unavailable"}}
    if previous:
        context["rejection_feedback"] = previous["reviews"][-1]["feedback"]
    result = engineer(context, provider, lambda stage, detail: event(stage, redact(detail)), settings=settings,
                      backtest_source=source_for(bank_id), frozen_suite=previous.get("suite") if previous else None)
    _, security = build_model_context(context)
    rule = result.get("rule", {}).get("rule", {})
    return redact({**result, "schema_version": "rea-report-v1", "workflow_id": context["workflow_id"],
        "obligation_id": context["obligation_id"], "context": context, "bank_id": str(bank_id),
        "retrieved_references": references, "security": security, "provider": settings.provider.adapter,
        "model": provider.model, "prompt_version": settings.prompt_version,
        "english_explanation": rule.get("metadata", {}).get("description", result.get("report", {}).get("reason", "")),
        "refinement_rationale": "Separate disabled candidate; source implementation preserved" if context["tag"] != "NEW" else None,
        "reviews": previous.get("reviews", []) if previous else [],
        "rejected_drafts": previous.get("rejected_drafts", []) if previous else [],
        "prior_attempts": (previous.get("prior_attempts", []) + previous.get("history", [])) if previous else []})


def persist(registry, key, oid, checksum, package):
    registry.execute("""INSERT INTO regulatory.rea_draft_lifecycle
        (workflow_id,obligation_id,input_sha256,status,package) VALUES (%s,%s,%s,%s,%s)
        ON CONFLICT(workflow_id,obligation_id) DO UPDATE SET
        input_sha256=EXCLUDED.input_sha256,status=EXCLUDED.status,package=EXCLUDED.package,
        revision=regulatory.rea_draft_lifecycle.revision+1""", (key, oid, checksum, package["status"], Jsonb(package)))


def load(database, key, oid):
    with database() as conn:
        row = conn.execute("SELECT * FROM regulatory.rea_draft_lifecycle WHERE workflow_id=%s AND obligation_id=%s", (key, oid)).fetchone()
    if not row:
        raise ValueError("No REA draft exists")
    return {**row["package"], "revision": row["revision"], "checksum": digest(row["package"])}


def review(database, key, oid, current_input, checksum, approve, feedback, event):
    from .runtime import publish
    from agents.RIA_agent.artifact_storage import storage_config
    settings = ReaSettings.from_env()
    with database() as conn:
        row = conn.execute("SELECT * FROM regulatory.rea_draft_lifecycle WHERE workflow_id=%s AND obligation_id=%s FOR UPDATE", (key, oid)).fetchone()
        if not row or row["input_sha256"] != current_input or digest(row["package"]) != checksum:
            raise ValueError("Stale draft or CMA checksum")
        package = row["package"]
        if package["status"] != "AWAITING_HUMAN_REVIEW":
            raise ValueError("Draft is not ready for human review")
        if not approve and not feedback.strip():
            raise ValueError("Rejection requires feedback")
        package.setdefault("reviews", []).append({"decision": "APPROVE_DRAFT" if approve else "REJECT",
            "feedback": redact(feedback), "at": datetime.now(timezone.utc).isoformat(), "candidate_hash": digest(package.get("rule"))})
        if approve:
            if (package["rule"]["rule"]["configuration"]["enabled"] is not False
                    or not package["report"].get("metrics", {}).get("accepted")
                    or not approval_eligible(package["report"].get("backtesting", {}))):
                raise ValueError("Candidate must be disabled and pass tests and backtesting")
            package["status"] = "HUMAN_APPROVED_DRAFT"
            base, headers = storage_config()
            with httpx.Client(base_url=base, headers=headers, timeout=settings.storage_timeout_seconds, trust_env=False) as blob:
                names = {f"{oid}.dsl": package["report"]["dsl"], f"{oid}.json": package}
                artifacts = {name: publish(blob, key, name, content, settings=settings) for name,content in names.items()}
            package["artifacts"] = artifacts
        else:
            package.setdefault("rejected_drafts", []).append({"rule": package.get("rule"), "report": package.get("report")})
            rejected = sum(r["decision"] == "REJECT" for r in package["reviews"])
            if rejected >= settings.human_rejection_limit:
                package["status"] = "REVIEW_REQUIRED"
                package["report"]["reason"] = "Human rejection limit exhausted"
            else:
                with httpx.Client(timeout=settings.provider.timeout_seconds, trust_env=False) as client:
                    package = execute(package["context"], Provider(client), event, settings, package["bank_id"], package)
        persist(conn, key, oid, current_input, package)
    event(package["status"], {"obligation_id": str(oid)})
    return {**package, "checksum": digest(package)}
