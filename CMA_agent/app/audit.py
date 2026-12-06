"""Canonical audit records. Persistence must serialize appends per tenant."""
import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Iterable


@dataclass(frozen=True)
class Event:
    timestamp: str
    tenant_id: str
    workflow_id: str
    task_id: str
    stage: str
    decision: str
    event_type: str
    error_category: str = ""
    evidence_ids: tuple[str, ...] = ()
    agent_id: str = "CMA"


GENESIS = "0" * 64


def event_hash(event: Event, previous: str) -> str:
    payload = {"previous_hash": previous, **asdict(event)}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def verify_chain(tenant: str, records: Iterable[tuple[Event, str, str]],
                 expected_head: str) -> bool:
    previous = GENESIS
    for event, parent, digest in records:
        if event.tenant_id != tenant or previous != parent:
            return False
        if event_hash(event, parent) != digest:
            return False
        previous = digest
    return previous == expected_head
