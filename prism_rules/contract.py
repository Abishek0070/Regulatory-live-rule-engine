"""Reading genuine REA candidates: REA's own schema, validator, serializer and hash.

The contract comes from REA's checked-in code, imported read-only:
- `agents.rea_agent.prism.validator.DslValidator` with REA's default operator and action registries;
- `agents.rea_agent.engineering.TYPES` to map Postgres column types to field types, exactly as
  REA's `engineer()` builds its field registry;
- `agents.rea_agent.engineering.digest` (sha256 of REA's canonical JSON) for the candidate hash;
- `agents.rea_agent.prism.serializer.PrismDslSerializer` for the text DSL.

Two different checksums are involved, and they are never interchangeable:
- the candidate hash is ``digest(prism_dsl_document)`` for one rule, the value REA stores in
  `rea_candidates.sha256` and lists in `ara_handoff.json`;
- an artifact checksum is the sha256 of the stored bytes of a whole file (for example
  `rule_dsl.json`, which holds a list of documents), the value in the manifest's `evidence`.

A loaded candidate stays a DRAFT. Its `configuration.enabled` value is preserved exactly as REA
wrote it, and nothing here grants deployment authorization.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from agents.rea_agent.engineering import TYPES as REA_FIELD_TYPES, canonical as rea_canonical, digest as rea_digest
from agents.rea_agent.prism.generation import PrismDsl
from agents.rea_agent.prism.registries import DefaultActionRegistry, DefaultFieldRegistry, DefaultOperatorRegistry
from agents.rea_agent.prism.serializer import PrismDslSerializer
from agents.rea_agent.prism.validator import DslValidator


class CandidateRejected(ValueError):
    def __init__(self, code: str, message: str, errors: list[dict[str, Any]] | None = None):
        super().__init__(f"{code}: {message}")
        self.code, self.errors = code, errors or []


def field_registry(fields: Mapping[str, str]) -> DefaultFieldRegistry:
    """REA's field registry from ``{"table.column": postgres_data_type}``, built as REA builds it."""
    return DefaultFieldRegistry({name: REA_FIELD_TYPES[kind] for name, kind in fields.items() if kind in REA_FIELD_TYPES})


def strict_json(data: bytes | str) -> Any:
    """Parse JSON, refusing duplicate keys and NaN or Infinity (REA's canonical form forbids them)."""
    def pairs(items):
        keys = [k for k, _ in items]
        if len(keys) != len(set(keys)):
            raise CandidateRejected("DUPLICATE_JSON_KEY", "A JSON object repeats a key")
        return dict(items)

    def constant(name):
        raise CandidateRejected("NON_FINITE_NUMBER", f"{name} is not allowed")
    text = data.decode("utf-8") if isinstance(data, bytes) else data
    return json.loads(text, object_pairs_hook=pairs, parse_constant=constant)


def candidate_hash(document: Mapping) -> str:
    """REA's candidate hash: sha256 of REA's canonical JSON of the PrismDsl document."""
    return rea_digest(document)


def artifact_checksum(data: bytes) -> str:
    """Checksum of a stored artifact's bytes (a different value from any candidate hash)."""
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True, eq=False)
class Candidate:
    """An immutable, validated REA draft. The document can't be changed through this object."""
    _canonical: str
    _document: dict
    candidate_sha256: str

    @property
    def document(self) -> dict:
        """A fresh copy of the document exactly as REA published it."""
        return json.loads(self._canonical)

    @property
    def rule_id(self) -> str: return self._document["rule"]["rule_id"]
    @property
    def version(self) -> int: return self._document["rule"]["version"]
    @property
    def status(self) -> str: return self._document["rule"]["status"]
    @property
    def enabled(self) -> bool: return self._document["rule"]["configuration"]["enabled"]
    @property
    def classification(self) -> str: return self._document["rule"]["classification"]
    @property
    def priority(self) -> int:
        """Carried as REA wrote it. Its meaning across rules is open (D15); nothing here orders by it."""
        return self._document["rule"]["metadata"]["priority"]
    @property
    def metadata(self) -> dict: return json.loads(self._canonical)["rule"]["metadata"]


def load_candidate(raw: Any, fields: Mapping[str, str], expected_sha256: str | None = None) -> Candidate:
    """Validate one PrismDsl document with REA's validator and return it unchanged.

    ``fields`` is the field catalogue REA used: ``{"table.column": postgres_data_type}``.
    Refuses anything REA's validator refuses, anything not in REA's published normal form (its
    hash would differ from REA's), and a hash mismatch when ``expected_sha256`` is given.
    """
    if not isinstance(raw, dict):
        raise CandidateRejected("NOT_A_DOCUMENT", "A PrismDsl document must be a JSON object")
    try:
        text = rea_canonical(raw)
    except (TypeError, ValueError) as exc:
        raise CandidateRejected("NOT_CANONICAL_JSON", str(exc)) from None
    document = json.loads(text)
    validator = DslValidator(field_registry(fields), DefaultOperatorRegistry(), DefaultActionRegistry())
    dsl, report = validator.validate(json.loads(text))
    if report.validation_status != "PASSED":
        raise CandidateRejected("REA_VALIDATION_FAILED", "REA's validator rejected the document",
                                [issue.model_dump() for issue in report.errors])
    if rea_canonical(dsl.model_dump(mode="json")) != text:
        raise CandidateRejected("NOT_REA_NORMAL_FORM",
                                "The document differs from REA's published form, so its hash would not match REA's")
    sha = rea_digest(document)
    if expected_sha256 is not None and sha != expected_sha256:
        raise CandidateRejected("CANDIDATE_HASH_MISMATCH", "The candidate hash does not match the expected value")
    return Candidate(text, document, sha)


def text_dsl(candidate: Candidate, fields: Mapping[str, str]) -> str:
    """REA's own text serialisation of one candidate."""
    return PrismDslSerializer(fields=field_registry(fields)).serialize_rule(PrismDsl.model_validate(candidate.document))


def read_rule_dsl_artifact(data: bytes, fields: Mapping[str, str], expected_artifact_sha256: str) -> list[Candidate]:
    """Read REA's published ``rule_dsl.json`` (a list of PrismDsl documents).

    Checks the artifact checksum of the stored bytes and that the bytes are exactly REA's
    canonical encoding, then loads each candidate and computes its own candidate hash.
    """
    if artifact_checksum(data) != expected_artifact_sha256:
        raise CandidateRejected("ARTIFACT_CHECKSUM_MISMATCH", "The stored bytes do not match the artifact checksum")
    value = strict_json(data)
    if not isinstance(value, list) or rea_canonical(value).encode() != data:
        raise CandidateRejected("NOT_REA_ARTIFACT", "rule_dsl.json must be REA's canonical JSON list of documents")
    return [load_candidate(item, fields) for item in value]


def published_documents(data: bytes, expected_artifact_sha256: str) -> list[tuple[dict, str]]:
    """Read REA's ``rule_dsl.json`` for integrity only, before any field catalogue is applied.

    Checks the artifact checksum, that the bytes are REA's canonical encoding, that every item
    has REA's PrismDsl structure in REA's published normal form, and returns each document with
    its candidate hash. Field, operator and action validity is left to the caller (ARA's
    assurance checks), so that a semantic problem is reported as a finding, not as tampering.
    """
    if artifact_checksum(data) != expected_artifact_sha256:
        raise CandidateRejected("ARTIFACT_CHECKSUM_MISMATCH", "The stored bytes do not match the artifact checksum")
    value = strict_json(data)
    if not isinstance(value, list) or rea_canonical(value).encode() != data:
        raise CandidateRejected("NOT_REA_ARTIFACT", "rule_dsl.json must be REA's canonical JSON list of documents")
    result = []
    for item in value:
        try:
            normal = PrismDsl.model_validate(item).model_dump(mode="json")
        except ValueError:
            raise CandidateRejected("INVALID_DSL_STRUCTURE", "An item is not a PrismDsl document") from None
        if rea_canonical(normal) != rea_canonical(item):
            raise CandidateRejected("NOT_REA_NORMAL_FORM", "A document differs from REA's published form")
        result.append((item, rea_digest(item)))
    return result


def verify_rules_dsl_artifact(data: bytes, candidates: list[Candidate], fields: Mapping[str, str]) -> None:
    """Check REA's ``rules.dsl`` text against its own serialisation of the same candidates, in order."""
    if data != "\n\n".join(text_dsl(c, fields) for c in candidates).encode():
        raise CandidateRejected("TEXT_DSL_MISMATCH", "rules.dsl is not REA's serialisation of rule_dsl.json")


def check_reference(candidate: Candidate, reference: Mapping) -> None:
    """Match a manifest entry ``{"rule_id", "version", "sha256"}`` to a loaded candidate."""
    if (reference.get("rule_id"), reference.get("version"), reference.get("sha256")) != (
            candidate.rule_id, candidate.version, candidate.candidate_sha256):
        raise CandidateRejected("REFERENCE_MISMATCH", "The manifest entry does not identify this candidate")
