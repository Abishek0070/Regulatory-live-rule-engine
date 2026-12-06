import json
from pathlib import Path
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from app.local_keys import envelope,generate
from app.main import app
from app.kb import checksum
from app.transport import encode,canonical
from scripts.mock_handoff import mock_rea
from app.rea_result import CMAResult


def test_durable_retry(monkeypatch):
    import app.lifecycle as service
    generate()
    monkeypatch.setenv("CMA_MODE","local-secure")
    task=json.loads(Path("data/sample_inputs/verify_full.json").read_bytes())
    task["task_id"]=str(uuid4())
    tenant=task["tenant_id"]
    body=dict(task=task,tenant_id=tenant,workflow_id=task["workflow_id"],correlation_id=str(uuid4()))
    client=TestClient(app)
    def request():
        reply=client.post("/api/v1/a2a/tasks",json=envelope("ORCHESTRATOR",tenant,body))
        reply.raise_for_status()
        return envelope("ORCHESTRATOR",tenant,reply.json(),opening=True,reserve=lambda *_:True)
    def outage(*args,**kwargs):
        raise TimeoutError()
    monkeypatch.setattr(service,"map_task",outage)
    assert request()["status"]=="FAILED"
    result=CMAResult.model_validate_json(Path("data/sample_outputs/CMA_FULL.json").read_bytes())
    result=result.model_copy(update=dict(task_id=task["task_id"],correlation_id=body["correlation_id"]))
    monkeypatch.setattr(service,"map_task",lambda *a,**k:result)
    assert request()==request()==result.model_dump(mode="json")
    body["correlation_id"]=str(uuid4())
    assert client.post("/api/v1/a2a/tasks",json=envelope("ORCHESTRATOR",tenant,body)).status_code==409


def test_mock_rea_requires_signed_hash_approval():
    raw=json.loads(Path("data/sample_outputs/CMA_PARTIAL.json").read_bytes())
    key=Ed25519PrivateKey.generate()
    decision=dict(decision="PENDING",owner="test owner",report_hash=checksum(raw),tenant_id=raw["tenant_id"])
    def check():
        return mock_rea(raw,decision,encode(key.sign(canonical(decision))),key.public_key())
    with pytest.raises(PermissionError):
        check()
    decision["decision"]="APPROVED"
    assert len(check())==1
    raw["message_id"]=str(uuid4())
    with pytest.raises(PermissionError):
        check()
