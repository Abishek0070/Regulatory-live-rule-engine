"""Exercise local ASGI transport end to end with an explicit synthetic owner decision."""
import json
import os
from pathlib import Path
from uuid import uuid4
from fastapi.testclient import TestClient
from app.local_keys import envelope
from app.main import app
from scripts.mock_handoff import approve


def main():
    os.environ["CMA_MODE"]="local-secure"
    task=json.loads(Path("data/sample_inputs/verify_partial.json").read_bytes())
    task["task_id"]="SECURE-"+str(uuid4())
    tenant=task["tenant_id"]
    body=dict(tenant_id=tenant,workflow_id=task["workflow_id"],task=task,correlation_id=str(uuid4()))
    wire=envelope("ORCHESTRATOR",tenant,body)
    with TestClient(app) as client:
        response=client.post("/api/v1/a2a/tasks",json=wire)
        response.raise_for_status()
        raw=envelope("ORCHESTRATOR",tenant,response.json(),opening=True,reserve=lambda *_:True)
        assert raw["obligations"][0]["classification"]=="PARTIAL"
        assert raw["approval"]["status"]=="PENDING"
        query=dict(tenant_id=tenant,workflow_id=task["workflow_id"],task_id=task["task_id"])
        reply=client.post("/api/v1/a2a/lookup",json=envelope("ORCHESTRATOR",tenant,query))
        reply.raise_for_status()
        saved=envelope("ORCHESTRATOR",tenant,reply.json(),opening=True,reserve=lambda *_:True)
        assert saved["result"]==raw
        assert client.post("/api/v1/a2a/tasks",json=wire).status_code==403
        assert len(approve(raw,"synthetic-test-owner"))==1
        print("Verified pending PARTIAL, durable lookup, replay rejection and signed mock owner handoff")


if __name__=="__main__":
    main()
