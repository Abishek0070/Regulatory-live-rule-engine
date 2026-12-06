import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.contracts import validate_task
from app.ria_input import adapt, parse_ria


FIXTURES = Path(__file__).resolve().parents[1] / "data" / "ria_inputs"


@pytest.fixture
def v3():
    return json.loads((FIXTURES / "ria_v3.json").read_text(encoding="utf-8"))


def test_v1_and_v3_have_distinct_required_fields(v3):
    old = json.loads((FIXTURES / "c1.json").read_text(encoding="utf-8"))
    assert parse_ria(old).schema_version == "1.0"
    assert parse_ria(v3).schema_version == "3.0"
    assert "model" not in v3
    assert "sha256" not in v3
    assert "model" in old


def test_v3_original_31_round_trip(v3):
    task = adapt(v3, tenant="BANK-001", workflow="WF", task_id="TASK")
    checked = validate_task(json.dumps(task).encode(), "BANK-001", "WF")
    assert len(checked["payload"]["obligations"]) == 31
    assert checked["ria_input"] == v3
    assert [item["description"] for item in checked["payload"]["obligations"]] == [
        item["statement"] for item in v3["obligations"]]
    assert [item["obligation_id"] for item in checked["payload"]["obligations"]] == [
        item["obligation_id"] for item in v3["obligations"]]
    assert all(item["semantic_classifications"] == source["semantic_classifications"]
               for item, source in zip(checked["ria_input"]["obligations"], v3["obligations"]))


def test_v3_single_and_null_optional(v3):
    v3["obligations"] = v3["obligations"][:1]
    v3["obligations"][0].pop("deadline")
    v3["obligations"][0]["semantic_classifications"] = None
    assert len(parse_ria(v3).obligations) == 1


@pytest.mark.parametrize("change", [
    lambda item: item.pop("artifact_version"),
    lambda item: item.pop("validation_status"),
    lambda item: item.update(obligations=[]),
    lambda item: item["obligations"].append(copy.deepcopy(item["obligations"][0])),
    lambda item: item["obligations"][0].pop("statement"),
    lambda item: item["obligations"][0].update(statement=""),
])
def test_v3_rejects_malformed_required_fields(v3, change):
    change(v3)
    with pytest.raises(ValidationError):
        parse_ria(v3)


def test_unsupported_version_is_explicit(v3):
    v3["schema_version"] = "4.0"
    with pytest.raises(ValueError, match="Unsupported RIA schema version: 4.0"):
        parse_ria(v3)


def test_no_cross_version_field_leakage(v3):
    v3["schema_version"] = "1.0"
    with pytest.raises(ValidationError):
        parse_ria(v3)
