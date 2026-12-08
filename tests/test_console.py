from fastapi.testclient import TestClient
import pytest

from agents.RIA_agent.service import app


def test_unified_frontend_is_local_and_ria_redirects(monkeypatch, tmp_path):
    import orchestrator

    monkeypatch.setenv("ORCHESTRATOR_LOCAL_CONSOLE", "1")
    monkeypatch.setattr(orchestrator, "frontend_dir", tmp_path)
    (tmp_path / "index.html").write_text("<div id='root'></div>")
    local = TestClient(orchestrator.app, base_url="http://127.0.0.1:8002",
                       client=("127.0.0.1", 54321))
    assert local.get("/").status_code == 200
    assert local.post("/local-console/workflows?regulator=RBI&source_url=https://example.org",
                      headers={"Origin": "https://example.org"}).status_code == 403
    assert TestClient(orchestrator.app).get("/").status_code == 403
    ria = TestClient(app)
    assert ria.get("/", follow_redirects=False).headers["location"] == "http://127.0.0.1:8002/"
    assert ria.get("/console/console.js").status_code == 404


def test_sse_replays_only_new_events(monkeypatch, tmp_path):
    from contextlib import contextmanager
    import asyncio
    from uuid import uuid4
    import orchestrator
    from workflow_events import emit

    key = uuid4()
    monkeypatch.setenv("WORKFLOW_EVENT_DB",str(tmp_path / "events.sqlite"))
    emit("RIA","verification",key=key)
    emit("RIA","scan",key=key)
    emit("CMA","analysis",key=uuid4())

    @contextmanager
    def fake_db():
        yield None

    class Request:
        checks = 0

        async def is_disconnected(self):
            self.checks += 1
            return self.checks > 1

    monkeypatch.setattr(orchestrator,"db",fake_db)
    monkeypatch.setattr(orchestrator,"workflow",lambda conn, key: {})
    async def replay():
        response = await orchestrator.console_events(key,Request(),last_event_id=1)
        return [frame async for frame in response.body_iterator]

    frames = asyncio.run(replay())
    assert len(frames) == 1
    assert frames[0].startswith("id: 2")
    assert '"stage": "scan"' in frames[0]


def test_cross_origin_submission_is_rejected():
    response = TestClient(app).post("/v1/jobs/url", headers={"Origin": "https://example.com"},
                                    json={"regulator": "RBI", "source_url": "https://rbi.org.in/test.pdf"})
    assert response.status_code == 403


@pytest.mark.parametrize("mode", ["url", "upload", "lookup"])
def test_preview_explains_missing_database(monkeypatch, mode):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    client = TestClient(app)
    source = {"regulator": "RBI", "source_url": "https://rbi.org.in/test.pdf"}
    if mode == "url":
        response = client.post("/v1/jobs/url", json=source)
    elif mode == "upload":
        response = client.post("/v1/jobs/upload", params=source, content=b"%PDF-1.7")
    else:
        response = client.get("/v1/jobs/12345678-1234-1234-1234-123456789012")
    assert response.status_code == 503
    assert "DATABASE_URL" in response.json()["detail"]


def test_orchestrator_requires_cma_storage_confirmation():
    from uuid import uuid4
    from fastapi import HTTPException
    import orchestrator

    key = uuid4()
    result = {"status": {"state": "completed"},
              "artifacts": [{"parts": [{"kind": "data", "data": {
                  "workflow_id": str(key), "sha256": "a" * 64
              }}]}]}
    with pytest.raises(HTTPException):
        orchestrator.validate_cma_completion(key, "a" * 64, result)
    result["rea_handoff"] = {"bucket": "rea-handoff", "object_path": f"{key}/v1/{'b' * 64}.json", "sha256": "b" * 64}
    orchestrator.validate_cma_completion(key, "a" * 64, result)

def test_repeat_pdf_opens_saved_cma_and_requires_explicit_reprocess(monkeypatch):
    from uuid import uuid4
    import orchestrator

    monkeypatch.setenv("ORCHESTRATOR_LOCAL_CONSOLE", "1")
    monkeypatch.setenv("RIA_URL", "http://127.0.0.1:8000")
    source = "https://rbi.org.in/another-copy.pdf"
    saved, job, fresh = uuid4(), uuid4(), uuid4()
    digest = "a" * 64
    starts = []
    runs = []

    def verify(url, **kwargs):
        assert url.endswith("/console-matches")
        assert kwargs["json"] == {"regulator": "RBI", "source_url": source}
        return {"sha256": digest, "jobs": [job]}

    def completed(jobs, key):
        assert jobs == [job]
        if key in (None, saved):
            return {"id": saved, "state": "CMA_DISPATCHED", "already_processed": True}

    def start():
        starts.append(fresh)
        return fresh

    monkeypatch.setattr(orchestrator, "send", verify)
    monkeypatch.setattr(orchestrator, "completed_cma_run", completed)
    monkeypatch.setattr(orchestrator, "start_workflow", start)
    monkeypatch.setattr(orchestrator, "extract", lambda *args, **kwargs: runs.append((args, kwargs)))
    local = TestClient(orchestrator.app, base_url="http://127.0.0.1:8002",
                       client=("127.0.0.1", 54321))

    def submit(**extra):
        return local.post("/local-console/workflows",
                          headers={"Origin": "http://127.0.0.1:8002"},
                          params={"regulator": "RBI", "source_url": source, **extra})

    assert submit().json() == {"id": str(saved), "state": "CMA_DISPATCHED", "already_processed": True}
    assert submit(reprocess_from=str(uuid4())).status_code == 409
    assert starts == runs == []
    assert submit(reprocess_from=str(saved)).json() == {"id": str(fresh), "state": "EXTRACTING"}
    assert starts == [fresh]
    assert runs == [(("RBI", source, b"", fresh),
                     {"ria_only": False, "expected_sha256": digest, "force": True})]


def test_ria_reprocess_requires_local_verified_request(monkeypatch):
    from uuid import uuid4
    from agents.RIA_agent import service

    calls = []
    monkeypatch.setattr(service, "process", lambda *args, **kwargs: calls.append(kwargs) or {})
    local = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 54321))
    headers = {"X-Workflow-ID": str(uuid4()), "X-Reprocess": "1"}
    source = {"regulator": "RBI", "source_url": "https://rbi.org.in/test.pdf"}
    assert local.post("/v1/jobs/url", headers=headers, json=source).status_code == 422
    source["expected_sha256"] = "a" * 64
    assert local.post("/v1/jobs/url", headers=headers, json=source).status_code == 200
    assert TestClient(app).post("/v1/jobs/url", headers=headers, json=source).status_code == 200
    assert calls == [{"force": True}, {}]
