"""Read the existing workflow event store as a safe, ordered audit timeline."""

import json
import re
from contextlib import closing
from datetime import datetime, timedelta

from .logger import safe_id, safe_metadata, safe_service

_STATUSES = {"success", "failed", "pending", "review", "retry"}
_REFERENCE = re.compile(r"^[A-Za-z0-9_:/#.-]{1,120}$")
_ENVELOPE = "prism.trace.v1"


def _safe_duration(value):
    try:
        number = float(value)
        return round(number, 2) if 0 <= number < 1e9 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _safe_reference(ref):
    return (isinstance(ref, str) and _REFERENCE.fullmatch(ref)
            and (safe_id(ref) is not None or ref.startswith(("clause:", "rule:", "obligation:", "#/"))))


def encode(*, correlation_id, status, task_id=None, duration_ms=None,
           error=None, evidence_refs=(), log=None, metadata=None):
    references = [ref for ref in evidence_refs if _safe_reference(ref)] if isinstance(evidence_refs, (list, tuple)) else []
    return json.dumps({
        "format": _ENVELOPE, "correlation_id": safe_id(correlation_id),
        "task_id": safe_id(task_id), "status": status if isinstance(status, str) and status in _STATUSES else "pending",
        "duration_ms": _safe_duration(duration_ms),
        "error": (type(error).__name__ if isinstance(error, BaseException) else error
                  if isinstance(error, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,79}", error)
                  else "[REDACTED]" if error is not None else None),
        "evidence_refs": references[:25],
        "metadata": safe_metadata(metadata),
        "log": log if isinstance(log, dict) else None,
    }, separators=(",", ":"))


def decode(row, workflow_id):
    raw = row.get("detail")
    metadata = {}
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and parsed.get("format") == _ENVELOPE:
                metadata = parsed
        except (TypeError, ValueError):
            pass
    stage = row["stage"] if isinstance(row["stage"], str) and re.fullmatch(r"[a-z][a-z0-9_]{0,79}", row["stage"]) else "unknown_event"
    status = metadata.get("status")
    if not isinstance(status, str) or status not in _STATUSES:
        status = ("failed" if stage in {"failed", "ria_error", "ria_stopped", "rejected"} or stage.endswith(("_failed", "_error", "_stopped", "_rejected"))
                  else "retry" if "retry" in stage
                  else "review" if stage in {"awaiting_approval", "review_requested"}
                  else "success" if stage in {"completed", "approved", "reviewed"} or stage.endswith(("_completed", "_approved", "_reviewed"))
                  else "pending")
    duration = metadata.get("duration_ms")
    references = metadata.get("evidence_refs", [])
    return {
        "id": row["id"], "workflow_id": safe_id(workflow_id),
        "correlation_id": safe_id(metadata.get("correlation_id")) or safe_id(workflow_id),
        "task_id": safe_id(metadata.get("task_id")),
        "agent": safe_service(row.get("agent")), "event": stage, "status": status,
        "at": row["at"],
        "duration_ms": _safe_duration(duration),
        "error": metadata["error"] if isinstance(metadata.get("error"), str)
        and (re.fullmatch(r"[A-Z][A-Z0-9_]{0,79}", metadata["error"])
             or re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,70}(?:Error|Exception)", metadata["error"])) else None,
        "evidence_refs": [ref for ref in references[:25] if _safe_reference(ref)]
        if isinstance(references, list) else [],
        "metadata": safe_metadata(metadata.get("metadata")),
        # Legacy detail may contain arbitrary text. Never return it to the audit view.
        "detail": None,
    }


def timeline(workflow_id, *, agent=None, status=None, after=0):
    from workflow_events import events

    records = []
    cursor = after
    while batch := events(workflow_id, cursor):
        records.extend(decode(row, workflow_id) for row in batch)
        cursor = batch[-1]["id"]
    return [row for row in records if (not agent or row["agent"] == agent)
            and (not status or row["status"] == status)]


def log_entries(workflow_id):
    """Project persisted logger output from the same event rows, including legacy rows."""
    from workflow_events import events

    result = []
    cursor = 0
    while batch := events(workflow_id, cursor):
        for row in batch:
            event = decode(row, workflow_id)
            log = {}
            try:
                stored = json.loads(row.get("detail") or "")
                if isinstance(stored, dict) and stored.get("format") == _ENVELOPE:
                    log = stored.get("log") if isinstance(stored.get("log"), dict) else {}
            except (TypeError, ValueError):
                pass
            fallback_level = "ERROR" if event["status"] == "failed" else "WARNING" if event["status"] == "retry" else "INFO"
            level = log.get("severity") if isinstance(log.get("severity"), str) and log.get("severity") in {"DEBUG", "INFO", "WARNING", "ERROR"} else fallback_level
            timestamp = None
            try:
                candidate = datetime.fromisoformat(log.get("timestamp", ""))
                if candidate.tzinfo and candidate.utcoffset() == timedelta(0):
                    timestamp = candidate.isoformat()
            except (TypeError, ValueError):
                pass
            result.append({
                "id": event["id"], "timestamp": timestamp or event["at"].replace(" ", "T") + "Z",
                "severity": level, "service": event["agent"], "event": event["event"],
                "workflow_id": event["workflow_id"], "correlation_id": event["correlation_id"],
                "task_id": event["task_id"], "status": event["status"],
                "duration_ms": event["duration_ms"], "error": event["error"],
                "evidence_refs": event["evidence_refs"],
                "metadata": event["metadata"],
            })
        cursor = batch[-1]["id"]
    return result


def workflows_for_correlation(correlation_id):
    """Search the same local event table; return identifiers, never stored details."""
    from workflow_events import connect

    key = safe_id(correlation_id)
    if key is None:
        return []
    with closing(connect()) as conn:
        rows = conn.execute("SELECT workflow,detail FROM events WHERE workflow=? OR detail LIKE ? ORDER BY id DESC",
                            (key, "%" + key + "%"))
        found = []
        for workflow, detail in rows:
            if workflow == key:
                found.append(workflow)
            else:
                try:
                    data = json.loads(detail)
                    if data.get("format") == _ENVELOPE and data.get("correlation_id") == key:
                        found.append(workflow)
                except (TypeError, ValueError, AttributeError):
                    continue
        return list(dict.fromkeys(found))
