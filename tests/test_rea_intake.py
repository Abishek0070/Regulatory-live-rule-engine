import hashlib
import json
from uuid import uuid4

import httpx
import pytest

from agents.rea_agent.intake import read_handoff


@pytest.mark.parametrize("fault", [None, "bucket", "path", "checksum", "workflow", "duplicate"])
def test_read_handoff(fault):
    workflow = uuid4()
    rows = [dict(obligation_id=str(uuid4()), statement="Example", tag=tag,
                 rationale="Fixture", gaps=[], evidence=[{"id": "policy:1"}])
            for tag in ("COVERED", "PARTIAL", "NEW")]
    if fault == "duplicate":
        rows.append(rows[-1])
    mapping = dict(workflow_id=str(uuid4() if fault == "workflow" else workflow),
                   artifact_id=str(uuid4()), job_id=str(uuid4()), bank_id="fixture",
                   sha256="a" * 64, obligations=rows)
    body = json.dumps(dict(source_agent="CMA", schema_version="1.0", mapping=mapping)).encode()
    digest = hashlib.sha256(body).hexdigest()
    ref = dict(bucket="other" if fault == "bucket" else "rea-handoff", sha256=digest,
               object_path="other" if fault == "path" else f"{workflow}/v1/{digest}.json")

    def respond(request):
        assert fault not in ("bucket", "path")
        assert request.url.path.endswith(ref["object_path"])
        return httpx.Response(200, content=b"changed" if fault == "checksum" else body)

    with httpx.Client(base_url="https://storage.test", transport=httpx.MockTransport(respond)) as client:
        if fault:
            with pytest.raises(ValueError):
                read_handoff(client, workflow, ref)
        else:
            result = read_handoff(client, workflow, ref)
            assert [row.model_dump(mode="json") for row in result.selected] == rows[1:]
