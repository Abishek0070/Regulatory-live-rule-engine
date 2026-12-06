"""The RIA boundary accepts different source content without fixture-specific rules."""
import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.ria_input import RiaOutput, adapt


SOURCE = Path(__file__).resolve().parents[1] / "data" / "ria_inputs" / "c1.json"


@pytest.fixture
def sample():
    if not SOURCE.exists():
        pytest.skip("Teammate integration file is not present")
    return json.loads(SOURCE.read_text(encoding="utf-8"))


def test_original_and_single_obligation(sample):
    assert len(RiaOutput.model_validate(sample).obligations) == 6
    one = copy.deepcopy(sample)
    one["obligations"] = one["obligations"][:1]
    one["document"]["regulator"] = "Example regulator"
    one["obligations"][0]["statement"] = "Maintain an operational register."
    task = adapt(one, tenant="BANK-001", workflow="WF-1", task_id="TASK-1")
    assert task["workflow_id"] == "WF-1"
    assert task["payload"]["obligations"][0]["description"] == "Maintain an operational register."
    assert task["ria_input"]["job_id"] == sample["job_id"]


@pytest.mark.parametrize("mutation", [
    lambda s: s.update(schema_version="2.0"),
    lambda s: s.update(obligations=[]),
    lambda s: s["obligations"].append(copy.deepcopy(s["obligations"][0])),
    lambda s: s["obligations"][0]["citation"].update(document_sha256="0" * 64),
    lambda s: s["obligations"][0]["citation"].pop("page"),
])
def test_rejects_invalid_contract(sample, mutation):
    mutation(sample)
    with pytest.raises(ValidationError):
        RiaOutput.model_validate(sample)
