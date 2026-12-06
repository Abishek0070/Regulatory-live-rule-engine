"""Local mock Orchestrator. An interactive owner approves the exact result digest."""
import getpass
import json
from pathlib import Path
from uuid import uuid4
import httpx
from cryptography.hazmat.primitives.asymmetric import ed25519
from app.kb import checksum
from app.local_keys import ROOT,envelope
from app.transport import canonical,encode,decode
from app.rea_result import CMAResult


def mock_rea(raw,approval,signature,public):
    public.verify(decode(signature),canonical(approval))
    report=CMAResult.model_validate_json(json.dumps(raw))
    if (approval["decision"]!="APPROVED" or not approval["owner"] or
            approval["report_hash"]!=checksum(raw) or approval["tenant_id"]!=report.tenant_id):
        raise PermissionError("Missing matching hub approval")
    return [item.model_dump(mode="json") for item in report.obligations if item.classification in ("PARTIAL","NEW")]


def submit_to_cma(task):
    tenant=task["tenant_id"]
    payload=dict(task=task,tenant_id=tenant,workflow_id=task["workflow_id"],correlation_id="DEMO-"+task["task_id"])
    wire=envelope("ORCHESTRATOR",tenant,payload)
    result=httpx.post("http://127.0.0.1:8002/api/v1/a2a/tasks",json=wire,timeout=120)
    result.raise_for_status()
    seen=set()
    def reserve(sender,mid):
        if mid in seen:
            return False
        seen.add(mid)
        return True
    raw=envelope("ORCHESTRATOR",tenant,result.json(),opening=True,reserve=reserve)
    return raw


def approve(raw,owner):
    digest=checksum(raw)
    approval=dict(decision="APPROVED",owner=owner,report_hash=digest,tenant_id=raw["tenant_id"])
    key=ed25519.Ed25519PrivateKey.from_private_bytes((ROOT/"ORCHESTRATOR"/"sign.private").read_bytes())
    return mock_rea(raw,approval,encode(key.sign(canonical(approval))),key.public_key())


def main(path):
    task=json.loads(Path(path).read_bytes())
    raw=submit_to_cma(task)
    print(json.dumps(raw,indent=2))
    if raw.get("message_type")!="CMA_RESULT":
        return
    digest=checksum(raw)
    if input(f"Type APPROVE {digest} to release actionable requirements: ")!="APPROVE "+digest:
        return
    print("Mock REA accepted",approve(raw,getpass.getuser()))


if __name__=="__main__":
    import sys
    main(sys.argv[1])
