import io
import json
import logging
from contextlib import contextmanager
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from logging_and_traceability.audit import timeline, log_entries, workflows_for_correlation
from logging_and_traceability.logger import safe_service, safe_text, write
from logging_and_traceability.tracer import bind_trace, record, span, trace_id
from workflow_events import emit


def test_json_logging_redacts_secrets(monkeypatch):
    output = io.StringIO()
    import logging_and_traceability.logger as module
    handler = logging.StreamHandler(output)
    module._logger.addHandler(handler)
    key = uuid4()
    try:
        monkeypatch.setenv("TRACE_LOG_LEVEL", "DEBUG")
        payload = write("DEBUG", "RIA", "authorization=Bearer very-secret-token", workflow_id=key,
              error="password=hunter2 postgresql://user:pass@db.example/test")
        payload = json.loads(output.getvalue())
        assert payload["severity"] == "DEBUG"
        assert payload["workflow_id"] == str(key)
        assert "hunter2" not in output.getvalue()
        assert "very-secret-token" not in output.getvalue()
        assert "user:pass" not in output.getvalue()
        assert payload["timestamp"].endswith("+00:00")
    finally:
        module._logger.removeHandler(handler)


def test_audit_orders_legacy_and_structured_events(monkeypatch, tmp_path):
    key, correlation = uuid4(), uuid4()
    monkeypatch.setenv("WORKFLOW_EVENT_DB", str(tmp_path / "events.sqlite"))
    emit("RIA", "verification", "authorization=Bearer secret", key=key)
    with bind_trace(key, correlation):
        record("CMA", "bank_retrieval_retry", key, status="retry", task_id=uuid4(),
               error=ValueError("password=hunter2"), evidence_refs=["clause:POLICY:v1:7"])
    record("Orchestrator", "workflow_completed", key, status="success", duration_ms=12.5)
    rows = timeline(key)
    assert [row["id"] for row in rows] == [1, 2, 3]
    assert [row["status"] for row in rows] == ["pending", "retry", "success"]
    assert rows[0]["detail"] is None
    assert rows[1]["correlation_id"] == str(correlation)
    assert rows[1]["error"] == "ValueError"
    assert rows[1]["evidence_refs"] == ["clause:POLICY:v1:7"]
    assert rows[2]["duration_ms"] == 12.5
    assert len(timeline(key, status="retry")) == 1
    logs = log_entries(key)
    assert [log["severity"] for log in logs] == ["INFO", "WARNING", "INFO"]
    assert logs[1]["timestamp"].endswith("+00:00")
    assert logs[1]["error"] == "ValueError"
    assert "hunter2" not in json.dumps(logs)


def test_invalid_ids_are_ignored_without_database_use(monkeypatch, tmp_path):
    monkeypatch.setenv("WORKFLOW_EVENT_DB", str(tmp_path / "events.sqlite"))
    record("RIA", "invalid", "not-a-uuid")
    assert not (tmp_path / "events.sqlite").exists()
    key = uuid4()
    assert trace_id(key, "bad-id") == str(key)
    assert safe_text("token=abc123") == "[REDACTED]"
    assert safe_service("sk_abcdefghijklmnopqrstuvwxyz") == "PRISM"


def test_local_trace_endpoint_uses_only_local_events(monkeypatch, tmp_path):
    import orchestrator

    key = uuid4()
    monkeypatch.setenv("WORKFLOW_EVENT_DB", str(tmp_path / "events.sqlite"))
    monkeypatch.setenv("ORCHESTRATOR_LOCAL_CONSOLE", "1")
    record("Orchestrator", "workflow_submitted", key)
    client = TestClient(orchestrator.app, base_url="http://127.0.0.1:8002",
                        client=("127.0.0.1", 12345))
    response = client.get(f"/local-console/traces/{key}")
    assert response.status_code == 200
    assert response.json()["events"][0]["event"] == "workflow_submitted"
    assert response.json()["logs"][0]["severity"] == "INFO"
    search = client.get("/local-console/trace-search", params={"correlation_id": str(key)})
    assert search.json()["workflows"] == [str(key)]
    assert TestClient(orchestrator.app).get(f"/local-console/traces/{key}").status_code == 403


@pytest.mark.parametrize("pdf", [b"", b"%PDF-test"])
def test_orchestrator_propagates_ids_for_url_and_upload(monkeypatch, tmp_path, pdf):
    import orchestrator

    key, job = uuid4(), uuid4()
    monkeypatch.setenv("WORKFLOW_EVENT_DB", str(tmp_path / "events.sqlite"))
    monkeypatch.setenv("RIA_URL", "http://127.0.0.1:8000")
    monkeypatch.setattr(orchestrator, "start_workflow", lambda: key)
    monkeypatch.setattr(orchestrator, "workflow", lambda conn, value: {"state": "RIA_STOPPED"})

    class Connection:
        def execute(self, *_args, **_kwargs):
            return self

    @contextmanager
    def fake_db():
        yield Connection()

    monkeypatch.setattr(orchestrator, "db", fake_db)
    calls = []

    def fake_send(url, **kwargs):
        calls.append((url, kwargs))
        return {"job_id": str(job), "status": "REVIEW_REQUIRED"}

    monkeypatch.setattr(orchestrator, "send", fake_send)
    orchestrator.extract("RBI", "https://rbi.org.in/example.pdf", pdf)
    url, options = calls[0]
    assert url.endswith("/upload" if pdf else "/url")
    assert options["headers"]["X-Workflow-ID"] == str(key)
    assert options["headers"]["X-Correlation-ID"] == str(key)


def test_ria_upload_preserves_trace_across_threadpool(monkeypatch):
    from agents.RIA_agent import service
    from logging_and_traceability.tracer import trace_id
    from workflow_events import workflow_id

    key, correlation = uuid4(), uuid4()
    seen = []

    def fake_process(*_args):
        seen.append((workflow_id.get(), trace_id(key)))
        return {"status": "REVIEW_REQUIRED"}

    monkeypatch.setattr(service, "process", fake_process)
    client = TestClient(service.app, base_url="http://127.0.0.1:8000",
                        client=("127.0.0.1", 12345))
    response = client.post("/v1/jobs/upload", params={"regulator": "RBI", "source_url": "https://rbi.org.in/example.pdf"},
                           content=b"%PDF-test", headers={"X-Workflow-ID": str(key),
                                                         "X-Correlation-ID": str(correlation)})
    assert response.status_code == 200
    assert seen == [(key, str(correlation))]


def test_cma_optional_correlation_preserves_task_fingerprint():
    from agents.cma_agent.service import Reference

    key, job, artifact, correlation = uuid4(), uuid4(), uuid4(), uuid4()
    values = dict(operation="map_obligations", workflow_id=key, job_id=job, artifact_id=artifact,
                  bucket="cma-handoffs", schema_version="3.0", object_path="example.json", sha256="a" * 64)
    old = Reference(**values)
    new = Reference(**values, correlation_id=correlation)
    assert old.model_dump_json() == new.model_dump_json()
    assert new.correlation_id == correlation


def test_audit_discards_untrusted_detail_fields(monkeypatch, tmp_path):
    key = uuid4()
    monkeypatch.setenv("WORKFLOW_EVENT_DB", str(tmp_path / "events.sqlite"))
    emit("RIA", "parse", json.dumps({"format": "prism.trace.v1", "error": "Customer account 1234567890",
                                     "evidence_refs": ["1234567890", "clause:POLICY:v1:7"]}), key=key)
    row = timeline(key)[0]
    assert row["error"] is None
    assert row["evidence_refs"] == ["clause:POLICY:v1:7"]
    assert "1234567890" not in json.dumps(row)


def test_correlation_search_and_timeline_pagination_are_local(monkeypatch, tmp_path):
    from workflow_events import connect

    key, correlation = uuid4(), uuid4()
    monkeypatch.setenv("WORKFLOW_EVENT_DB", str(tmp_path / "events.sqlite"))
    with connect() as conn:
        conn.executemany("INSERT INTO events(workflow,agent,stage) VALUES(?,?,?)",
                         [(str(key), "RIA", "parse") for _ in range(251)])
    record("CMA", "mapping_completed", key, correlation_id=correlation, status="success")
    assert len(timeline(key)) == 252
    assert workflows_for_correlation(correlation) == [str(key)]
    assert workflows_for_correlation("malformed") == []


def test_failed_span_records_sanitized_failure_and_duration(monkeypatch, tmp_path):
    key = uuid4()
    monkeypatch.setenv("WORKFLOW_EVENT_DB", str(tmp_path / "events.sqlite"))
    with pytest.raises(ValueError, match="bank account"):
        with span("CMA", "mapping_completed", key):
            raise ValueError("bank account 123456789")
    row = timeline(key)[0]
    assert row["status"] == "failed"
    assert row["error"] == "ValueError"
    assert row["duration_ms"] >= 0
    assert "123456789" not in json.dumps(row)


def test_future_agents_share_store_and_keep_sanitized_metadata(monkeypatch, tmp_path):
    key, correlation = uuid4(), uuid4()
    monkeypatch.setenv("WORKFLOW_EVENT_DB", str(tmp_path / "events.sqlite"))
    with bind_trace(key, correlation):
        record("Agent3", "screening_failed", key, status="failed",
               error=ValueError("password=secret"),
               metadata={"retry_attempt": 2, "reason_code": "MODEL_LIMIT",
                         "document": "account 123456789", "retry_after_ms": -1})
        record("Agent4", "review_retry", key, status="retry",
               metadata={"retry_attempt": 1, "operation": "REVIEW"})
    rows = timeline(key)
    assert [row["agent"] for row in rows] == ["Agent3", "Agent4"]
    assert all(row["correlation_id"] == str(correlation) for row in rows)
    assert rows[0]["metadata"] == {"retry_attempt": 2, "reason_code": "MODEL_LIMIT"}
    assert rows[1]["metadata"] == {"retry_attempt": 1, "operation": "REVIEW"}
    logs = log_entries(key)
    assert [row["service"] for row in logs] == ["Agent3", "Agent4"]
    assert logs[0]["metadata"] == rows[0]["metadata"]
    assert "123456789" not in json.dumps(rows + logs)
    assert "secret" not in json.dumps(rows + logs)


def test_unknown_legacy_and_malformed_optional_data_are_isolated(monkeypatch, tmp_path):
    key = uuid4()
    monkeypatch.setenv("WORKFLOW_EVENT_DB", str(tmp_path / "events.sqlite"))
    emit("FutureAgent", "work_completed", "old untrusted detail password=secret", key=key)
    emit("bad agent token=secret", "work_failed",
         json.dumps({"format": "prism.trace.v1", "metadata": ["bad"],
                     "status": ["bad"], "evidence_refs": {"not": "a list"},
                     "log": {"severity": ["bad"]}}), key=key)
    record("Agent4", "review_completed", key, status="success",
           metadata={"retry_attempt": "bad", "reason_code": "token=secret"})
    rows = timeline(key)
    assert [row["agent"] for row in rows] == ["FutureAgent", "PRISM", "Agent4"]
    assert [row["status"] for row in rows] == ["success", "failed", "success"]
    assert rows[1]["metadata"] == {}
    assert rows[2]["metadata"] == {}
    assert len(log_entries(key)) == 3
    assert "token=secret" not in json.dumps(rows + log_entries(key))
