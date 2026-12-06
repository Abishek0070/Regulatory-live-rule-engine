from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.contracts import validate_task
from app.main import app

SAMPLE = Path(__file__).resolve().parents[1] / "data/sample_inputs/cash_pan.json"


def test_sample():
    task = validate_task(SAMPLE.read_bytes(), "BANK-001", "WF-001")
    assert task["payload"]["obligations"][0]["clause_id"] == "2.1"


def test_wrong_tenant():
    with pytest.raises(PermissionError):
        validate_task(SAMPLE.read_bytes(), "BANK-002", "WF-001")


def test_service_status():
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 503
