import json
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text
from app.db import engine
from app.audit import Event,GENESIS,event_hash
from app.local_keys import envelope,generate
from app.main import app


def test_secure_review_queue_and_replay(monkeypatch):
    generate()
    monkeypatch.setenv("CMA_MODE","local-secure")
    task=json.loads(Path("data/sample_inputs/verify_full.json").read_bytes())
    task["task_id"]="TEST-"+str(uuid4())
    task["payload"]["obligations"][0]["source_evidence"]["quote"]="Unverified excerpt"
    tenant=task["tenant_id"]
    body=dict(task=task,tenant_id=tenant,workflow_id=task["workflow_id"],correlation_id=str(uuid4()))
    wire=envelope("ORCHESTRATOR",tenant,body)
    client=TestClient(app)
    def post(message):
        return client.post("/api/v1/a2a/tasks",json=message)
    assert post(wire).status_code==200
    assert post(wire).status_code==403
    assert post(envelope("ORCHESTRATOR",tenant,body)).status_code==200
    with engine().connect() as conn:
        status=conn.scalar(text("SELECT status FROM cma.tasks WHERE task_id=:id"),dict(id=task["task_id"]))
        assert status=="REVIEW"
        parent=GENESIS
        for e,p,h in conn.exec_driver_sql("SELECT event,parent,digest FROM cma.audit ORDER BY seq"):
            assert p==parent and event_hash(Event(**e),p)==h
            parent=h
        assert conn.exec_driver_sql("SELECT count(*) FROM banking.rules WHERE tenant_id='BANK-002'").scalar()==0
