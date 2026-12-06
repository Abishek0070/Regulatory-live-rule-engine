import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from app.project import ReviewRequired, incoming_requirements
from app.rea_result import CMAResult


def sample():
    return json.loads(Path("data/sample_outputs/CMA_FULL.json").read_text())


@pytest.mark.parametrize("key", list(CMAResult.model_fields))
def test_every_wire_property_is_required(key):
    payload = sample()
    del payload[key]
    with pytest.raises(ValidationError):
        CMAResult.model_validate_json(json.dumps(payload))
    schema = json.loads(Path("docs/CMA_Output_Schema.json").read_text())
    assert not Draft202012Validator(schema).is_valid(payload)


def test_batch_and_invalid_classification():
    payload = sample()
    second = dict(payload["obligations"][0], obligation_id="SECOND")
    payload["obligations"].append(second)
    assert len(CMAResult.model_validate_json(json.dumps(payload)).obligations) == 2
    second["classification"] = "NEEDS_REVIEW"
    with pytest.raises(ValidationError):
        CMAResult.model_validate_json(json.dumps(payload))


def test_requirement_fidelity():
    task = json.loads(Path("data/sample_inputs/cash_pan.json").read_text())["payload"]
    obligation = task["obligations"][0]
    req = incoming_requirements(obligation, task["effective_date"])
    values = {c.field:c.value for c in req.conditions}
    assert values["customer.pan_verified"] is False
    assert values["txn.currency"] == "INR"
    assert values["txn.amount"] == 50000
    obligation["conditions"][2]["value"] = "false"
    with pytest.raises(ReviewRequired):
        incoming_requirements(obligation, task["effective_date"])


def test_processing_error_cannot_be_success():
    payload = sample()
    payload["processing"]["error"] = "DEPENDENCY_UNAVAILABLE"
    with pytest.raises(ValidationError):
        CMAResult.model_validate_json(json.dumps(payload))
