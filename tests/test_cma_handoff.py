import hashlib
import json
from uuid import uuid4

import pytest
from RIA_agent.artifact_storage import project


def test_projection_preserves_source_and_strips_internal_fields():
    job = uuid4()
    identifier = str(uuid4())
    sha = "1" * 64
    citation = dict(ref="#/texts/0", page=1, text="File returns.", quote="File", start=0,
                    end=4, document_sha256=sha)
    item = dict(obligation_id=identifier, statement="File returns.", citation=citation,
                citations=[dict(citation, kind="paragraph"), dict(citation, page=2, clause="4(a)", heading="Returns", quote="returns.", start=5, end=13)], conditions=["on request"],
                regulatory_dependencies=["Annex A"], potential_change=dict(area="returns", system="private"))
    doc = dict(job_id=str(job), sha256=sha, obligations=[item], scanner="private",
               document=dict(regulator="R", source_url="https://example.org/circular"))
    def render():
        data = json.dumps(doc).encode()
        return project(data, job, 1, hashlib.sha256(data).hexdigest())
    body = render()
    assert render() == body and b'private' not in body
    entry = json.loads(body)["obligations"][0]
    assert entry["obligation_id"] == identifier and entry["statement"] == item["statement"]
    assert entry["semantic_classifications"] == "returns" and entry["conditions"] == ["on request"]
    assert json.loads(body)["schema_version"] == "2.0"
    assert entry["citations"] == [
        {"ref": "#/texts/0", "page": 1, "quote": "File"},
        {"ref": "#/texts/0", "page": 2, "quote": "returns.", "clause": "4(a)", "heading": "Returns"},
    ]
    assert entry["requirement_type"] is None and entry["regulatory_dependencies"] == ["Annex A"]
    citation["end"] = 2
    with pytest.raises(ValueError, match="citation binding"):
        render()
