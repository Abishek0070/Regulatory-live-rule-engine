from copy import deepcopy
import pytest
from agents.rea_agent.acceptance import TestAcceptancePolicy as AcceptancePolicy
from agents.rea_agent.backtesting import BacktestPolicy, backtest
from agents.rea_agent.sandbox import PrismSandbox, SandboxLimits
from agents.rea_agent.prism.generation import PrismDsl


def candidate():
    return PrismDsl.model_validate({"rule": {"rule_id": "draft", "version": 1, "classification": "NEW",
        "metadata": {"name": "Threshold", "description": "Threshold", "effective_date": "2025-01-01", "severity": "low", "priority": 1},
        "conditions": {"type": "group", "logical_operator": "AND", "children": [
            {"type": "condition", "field": "amount", "operator": "GTE", "value": 4}]},
        "actions": [{"action_type": "BLOCK"}], "configuration": {"enabled": False},
        "traceability": {"obligation_id": "one", "regulatory_source": {"document_id": "doc", "clause_id": "r"}, "evidence_references": ["r"]}}})


def test_acceptance_cannot_ignore_validation_or_critical_cases():
    policy = AcceptancePolicy(minimum_pass_ratio=.5, mandatory_ids=["critical"], required_coverage=[])
    report = {"tests": [{"id": "critical", "passed": False}, {"id": "other", "passed": True}]}
    assert not policy.evaluate(report, 1)["accepted"]
    report["tests"][0]["passed"] = True
    assert policy.evaluate(report, 2)["accepted"]
    report["validation"] = [{"error_code": "INVALID_LINEAGE"}]
    assert not policy.evaluate(report, 2)["accepted"]


def test_sandbox_bounds_and_detached_evaluation():
    dsl = candidate()
    fixture = {"amount": 4}
    original = deepcopy(fixture)
    sandbox = PrismSandbox(SandboxLimits(max_cases=1))
    assert sandbox.evaluate(dsl, fixture).decision.value == "MATCH"
    assert fixture == original
    with pytest.raises(ValueError, match="budget"):
        sandbox.evaluate(dsl, fixture)
    with pytest.raises(ValueError, match="size"):
        PrismSandbox(SandboxLimits(max_fixture_bytes=1)).evaluate(dsl, fixture)


def test_backtest_is_read_only_and_does_not_invent_accuracy():
    records = [{"fixture": {"amount": 3}}, {"fixture": {"amount": 4}}]
    original = deepcopy(records)
    class Source:
        def snapshot(self, fields, limit):
            return {"identifier": "history", "version": "1"}, records
    report = backtest(candidate(), Source(), ["amount"], BacktestPolicy(), SandboxLimits())
    assert report["execution_status"] == "PASS"
    assert report["quality_status"] == "INSUFFICIENT_EVIDENCE" and not report["accepted"]
    assert report["applicable_matched"] == 1
    assert "labelled_accuracy" not in report
    assert records == original
    assert not backtest(candidate(), None, ["amount"], BacktestPolicy(), SandboxLimits())["accepted"]
