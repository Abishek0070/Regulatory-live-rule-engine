import json
from pathlib import Path

import pytest

from app.ria_input import adapt
from app.project import ReviewRequired
from app.ria_normalization import NormalizedObligation


SOURCE = Path(__file__).resolve().parents[1] / "data" / "ria_inputs"


def test_normalized_model_keeps_unknowns_explicit():
    value = NormalizedObligation(requirement_type="OPERATIONAL_CONTROL",
                                 extraction_confidence="LOW", normalization_status="AMBIGUOUS")
    assert value.effective_date is None
    assert value.conditions == []
    assert value.related_obligations == []


@pytest.mark.parametrize("fixture,count", [
    ("operational_register", 1), ("consumer_disclosure", 2), ("c1", 6),
])
def test_generic_adapter_preserves_variable_obligation_counts(fixture, count):
    raw = json.loads((SOURCE / f"{fixture}.json").read_text(encoding="utf-8"))
    task = adapt(raw, tenant="BANK-001", workflow="WF", task_id="TASK")
    assert len(task["payload"]["obligations"]) == count
    assert [item["obligation_id"] for item in task["payload"]["obligations"]] == [
        item["obligation_id"] for item in raw["obligations"]]
    assert task["workflow_id"] != raw["job_id"]


def test_obligation_failure_does_not_discard_other_reviews(monkeypatch):
    from app import mapping
    from app import ria_workflow

    raw = json.loads((SOURCE / "consumer_disclosure.json").read_text(encoding="utf-8"))
    task = adapt(raw, tenant="BANK-001", workflow="WF", task_id="TASK")

    class Graph:
        def invoke(self, state):
            if state["obligation"]["obligation_id"].endswith("-1"):
                raise RuntimeError("One provider call failed")
            return {"normalized": {"requirement_type": "REPORTING_REQUIREMENT"},
                    "candidates": [], "retrieval_status": "NO_MATCH",
                    "registry_supported": False, "review_reason": "Missing authoritative evidence"}

    monkeypatch.setattr(ria_workflow, "workflow", lambda *args: Graph())
    with pytest.raises(ReviewRequired) as caught:
        mapping.map_task(None, json.dumps(task).encode(), tenant="BANK-001",
                         workflow_id="WF", correlation_id="CORR", inventory_digest="unused")
    reviews = caught.value.obligations
    assert len(reviews) == 2
    assert reviews[0]["human_review_reason"] == "Processing dependency unavailable"
    assert reviews[1]["requirement_type"] == "REPORTING_REQUIREMENT"
    assert all(item["classification"] == "HUMAN_REVIEW" for item in reviews)
    from app.ria_result import CMAReviewResult
    result = CMAReviewResult(tenant_id="BANK-001", workflow_id="WF", task_id="TASK",
                             correlation_id="CORR", obligations=reviews)
    assert result.approval.status == "PENDING"
    assert [item.obligation_id for item in result.obligations] == [
        item["obligation_id"] for item in raw["obligations"]]
