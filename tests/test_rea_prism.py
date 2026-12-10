from uuid import uuid4

from agents.rea_agent.engineering import Assessment, Case, Suite, engineer
from agents.rea_agent.prism.generation import PrismDsl


def test_repair_uses_frozen_independent_outcomes():
    oid = str(uuid4())
    ctx = dict(workflow_id=str(uuid4()), obligation_id=oid, tag="NEW", fields={"demo.value":"integer"},
               citations=[{"ref":"r"}], document_id="doc")
    calls = []
    def provider(instruction, data, schema):
        calls.append(schema)
        if schema is Assessment:
            return Assessment(executable=True, reason="Supported threshold", dependencies=["demo.value"])
        if schema is Suite:
            assert "rule" not in data and "previous_attempt" not in data
            return Suite(cases=[Case(id=str(n), scenario=str(n), justification="Reference r",
                        fixture={"demo.value": n}, expected="MATCH" if n>=4 else "NO_MATCH",
                        actions=[{"action_type":"BLOCK","parameters":{}}] if n>=4 else []) for n in (3,4,5)])
        return PrismDsl.model_validate({"rule":{"rule_id":"draft","version":1,"classification":"NEW",
            "metadata":{"name":"Fixture","description":"Threshold","effective_date":"2025-01-01","severity":"low","priority":1},
            "conditions":{"type":"group","logical_operator":"AND","children":[{"type":"condition","field":"demo.value",
                          "operator":"GTE" if "previous_attempt" in data else "GT","value":4}]},
            "actions":[{"action_type":"BLOCK"}],"configuration":{"enabled":False},
            "traceability":{"obligation_id":oid,"regulatory_source":{"document_id":"doc","clause_id":"r"},"evidence_references":["r"]}}})
    events = []
    result = engineer(ctx,provider,lambda stage, detail:events.append(stage))
    assert result["status"] == "TESTED", result["report"]
    assert calls == [Assessment,Suite,PrismDsl,PrismDsl]
    assert result["history"][0]["report"]["suite_hash"] == result["report"]["suite_hash"]
    assert events.count("TEST_COMPLETED") == 6

def test_scope_only_requires_review_without_drafting():
    events = []
    def provider(instruction,data,schema):
        assert schema is Assessment
        return Assessment(executable=False, reason="Scope is contextual", dependencies=[])
    result = engineer({"obligation_id":"one","fields":{},"citations":[]}, provider,
                      lambda stage,detail:events.append(stage))
    assert result["status"] == "REVIEW_REQUIRED"
    assert "RULE_DRAFTED" not in events


def test_schema_echo_is_a_provider_failure():
    def provider(instruction,data,schema):
        return schema.model_validate(schema.model_json_schema())
    result = engineer({"obligation_id":"one","fields":{}}, provider, lambda *args:None)
    assert result["status"] == "TECHNICAL_FAILURE"


def test_registry_is_catalogue_scoped_and_in_is_type_safe():
    from agents.rea_agent.prism.evaluator import _compare
    from agents.rea_agent.prism.registries import DefaultFieldRegistry, DefaultValueTypeRegistry
    assert DefaultFieldRegistry().get("amount") is None
    assert not DefaultValueTypeRegistry().valid(True,(int,),"EQ")
    assert not _compare("IN", True, [1])
