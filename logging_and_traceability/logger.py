"""Allowlisted JSON logging. Never serialize requests, documents, or bank records."""

import json
import logging
import os
import re
from datetime import datetime, timezone
from uuid import UUID

_logger = logging.getLogger("prism.trace")
if not _logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    _logger.addHandler(handler)
_logger.propagate = False

_SECRET = re.compile(
    r"(?i)(authorization\s*[:=]\s*bearer\s+\S+|bearer\s+\S+|(?:api[_-]?key|password|token|authorization|secret)\s*[:=]\s*\S+"
    r"|(?:postgres(?:ql)?|https?)://[^\s]+|\b(?:sk|pk)[-_][A-Za-z0-9_-]{12,})"
)
_LEVELS = {"DEBUG": logging.DEBUG, "INFO": logging.INFO,
           "WARNING": logging.WARNING, "ERROR": logging.ERROR}
_SERVICE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}\Z")


def safe_service(value):
    """Keep valid future agent identifiers without admitting arbitrary log text."""
    return value if isinstance(value, str) and _SERVICE.fullmatch(value) and not _SECRET.search(value) else "PRISM"


def safe_metadata(value):
    """Small operational allowlist; never serialize document or request payloads."""
    if not isinstance(value, dict):
        return {}
    result = {}
    for name in ("retry_attempt", "retry_after_ms"):
        item = value.get(name)
        if isinstance(item, int) and not isinstance(item, bool) and 0 <= item <= 1000000:
            result[name] = item
    for name in ("reason_code", "operation"):
        item = value.get(name)
        if isinstance(item, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", item) and not _SECRET.search(item):
            result[name] = item
    return result


def safe_text(value):
    """Only for short operational messages; unknown data is never logged."""
    if not isinstance(value, str):
        return None
    return _SECRET.sub("[REDACTED]", value[:300])


def safe_id(value):
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError):
        return None


def write(level, service, event, *, workflow_id=None, correlation_id=None,
          task_id=None, status=None, duration_ms=None, error=None, metadata=None):
    """Logging is best effort and accepts only known operational fields."""
    try:
        level = str(level).upper()
        if level not in _LEVELS:
            level = "INFO"
        configured = os.getenv("TRACE_LOG_LEVEL", "INFO").upper()
        _logger.setLevel(_LEVELS.get(configured, logging.INFO))
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "severity": level,
            "service": safe_service(service),
            "workflow_id": safe_id(workflow_id),
            "correlation_id": safe_id(correlation_id),
            "task_id": safe_id(task_id),
            "event": event if isinstance(event, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,79}", event) else "[REDACTED]",
            "status": status if isinstance(status, str) and status in {"success", "failed", "pending", "review", "retry"} else None,
            "duration_ms": round(float(duration_ms), 2) if duration_ms is not None else None,
            "error": (type(error).__name__ if isinstance(error, BaseException) else error
                      if isinstance(error, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,79}", error)
                      else "[REDACTED]" if error is not None else None),
            "metadata": safe_metadata(metadata),
        }
        _logger.log(_LEVELS[level], json.dumps(payload, separators=(",", ":")))
        return payload
    except Exception:
        return None
