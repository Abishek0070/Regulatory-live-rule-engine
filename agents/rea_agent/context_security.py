"""Default-deny REA model context construction and auditable redaction."""
from dataclasses import dataclass
import re
from pydantic import BaseModel, Field


class SensitiveFieldPolicy(BaseModel):
    blocked_fields: list[str] = Field(default_factory=lambda: ["customer_id", "account_number", "customer_name", "phone", "email", "password", "api_key", "secret", "token"])
    entity_patterns: dict[str, str] = Field(default_factory=dict)


class Detector:
    def detect(self, value: str):
        raise NotImplementedError


class EntityDetector(Detector):
    def __init__(self, patterns):
        self.patterns = [(name, re.compile(pattern)) for name, pattern in patterns.items()]

    def detect(self, value):
        return [(name, match.start(), match.end()) for name, pattern in self.patterns for match in pattern.finditer(value)]


@dataclass(frozen=True)
class Redaction:
    category: str
    count: int


class PatternDetector(Detector):
    """Deterministic detector for credential-like strings, not business values."""
    PATTERNS = (("API_KEY", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{12,}|Bearer\s+[A-Za-z0-9._~-]{12,})\b", re.I)),
                ("CONNECTION_STRING", re.compile(r"\b(?:postgres|postgresql|mysql)://[^\s]+", re.I)),
                ("SECRET", re.compile(r"\b(?:password|api[_-]?key|secret|access[_-]?token)\s*[:=]\s*[^\s,;]+", re.I)),
                ("EMAIL", re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)))

    def detect(self, value):
        found = []
        for label, pattern in self.PATTERNS:
            found.extend((label, m.start(), m.end()) for m in pattern.finditer(value))
        return found


def _safe(value, detectors, labels, counts, placeholders, path=()):
    if isinstance(value, dict):
        # Explicit allowlist excludes arbitrary metadata and secret-bearing fields.
        allowed = {"obligation_id", "statement", "tag", "rationale", "gaps", "evidence",
                   "citations", "strategy", "human_instruction", "existing_rules", "fields",
                   "document_id", "source", "previous_attempt", "rejection_feedback", "id", "ref",
                   "clause_id", "document_version", "version", "source_id", "quote", "citation",
                   "definition", "system_id", "rule_id", "checksum", "effective_date", "name"}
        allowed.update({"workflow_id", "parents", "effective_from", "effective_to", "field", "op", "value",
            "backtesting", "accepted", "reason", "records_evaluated", "data_validation_errors", "match_ratio",
            "metrics", "total", "failed", "ratio", "failed_ids", "validation_errors", "attempt",
            "rule", "report", "validation", "tests", "coverage", "actual", "passed", "failure_reason",
            "conditions", "type", "children", "logical_operator", "operator", "actions", "action_type",
            "parameters", "metadata", "configuration", "enabled", "classification", "description",
            "traceability", "regulatory_source", "evidence_references", "parent_rule", "severity", "priority",
            "error_code", "message", "path", "expected", "suite_hash", "dsl", "attempts"})
        blocked = {"api_key", "secret", "token", "password", "connection_string", "authorization", "credentials"}
        # Field catalogue keys are identifiers from verified schema, not envelope fields.
        return {k: _safe(v, detectors, labels, counts, placeholders, path + (k,))
                for k, v in value.items() if (k in allowed or path == ("fields",))
                and k.lower() not in blocked}
    if isinstance(value, list):
        return [_safe(v, detectors, labels, counts, placeholders, path) for v in value]
    if isinstance(value, str):
        for detector in detectors:
            matches = detector.detect(value)
            for label, start, end in sorted(matches, key=lambda x: x[1], reverse=True):
                counts[label] = counts.get(label, 0) + 1
                identity = (label, value[start:end])
                if identity not in placeholders:
                    number = sum(key[0] == label for key in placeholders) + 1
                    placeholders[identity] = f"<{label}_{number}>"
                placeholder = placeholders[identity]
                labels.append(label)
                value = value[:start] + placeholder + value[end:]
        # Content is serialized as data and cannot carry instruction authority.
        return value
    if value is None or type(value) in (bool, int, float):
        return value
    return None


def build_model_context(context, detectors=None, policy=None):
    """Return allowlisted sanitized data plus metadata; never returns raw-value map."""
    labels, counts = [], {}
    policy = policy or SensitiveFieldPolicy()
    blocked = {name.lower() for name in policy.blocked_fields}
    def prune(value):
        if isinstance(value, dict):
            return {k: prune(v) for k,v in value.items() if k.lower() not in blocked}
        if isinstance(value, list):
            return [prune(v) for v in value]
        return value
    active = list(detectors) if detectors is not None else [PatternDetector(), EntityDetector(policy.entity_patterns)]
    safe = _safe(prune(context), active, labels, counts, {})
    return {"untrusted_evidence_data": safe}, {"redactions": counts, "detectors": sorted(set(labels))}
