from uuid import uuid4

from fastapi.testclient import TestClient

from agents.cma_agent import service as cma_agent


def test_a2a_dispatch_persists_result_and_replays_once(tmp_path, monkeypatch):
    monkeypatch.setenv("CMA_A2A_TOKEN", "test")
    monkeypatch.setenv("CMA_TASK_DB", str(tmp_path / "tasks.sqlite"))
    calls = []

    def mapping(ref, checkpoint, *, resumed=False):
        calls.append(ref)
        return {"obligations": [{"tag": tag} for tag in ("COVERED", "PARTIAL", "NEW")]}

    monkeypatch.setattr(cma_agent, "publish_cma_audit", lambda *_: {"bucket": "agent-artifact"})
    monkeypatch.setattr(cma_agent, "publish_rea_handoff", lambda ref, task: {
        "bucket": "rea-handoff", "object_path": "test.json", "sha256": "b" * 64,
    })
    monkeypatch.setattr(cma_agent, "map_handoff", mapping)
    key, job = str(uuid4()), str(uuid4())
    digest = "a" * 64
    data = dict(operation="map_obligations", workflow_id=key, job_id=job,
                artifact_id=str(uuid4()), bucket="cma-handoffs", schema_version="3.0",
                sha256=digest, object_path=f"{job}/v1/{digest}.json")
    message = dict(kind="message", role="user", messageId=key,
                   parts=[dict(kind="data", data=data)])
    client = TestClient(cma_agent.app)

    def rpc(method, params):
        return client.post("/", headers={"Authorization": "Bearer test"},
                           json=dict(jsonrpc="2.0", id=key, method=method, params=params)).json()

    assert client.post("/", json={}).status_code == 401
    result = rpc("message/send", {"message": message})["result"]
    assert result["status"]["state"] == "completed"
    assert rpc("message/send", {"message": message})["result"] == result
    assert rpc("tasks/get", {"id": key})["result"] == result
    data["artifact_id"] = str(uuid4())
    assert "error" in rpc("message/send", {"message": message})
    assert len(calls) == 1


def test_bank_retrieval_includes_versioned_clause_and_rule(monkeypatch):
    from agents.RIA_agent.artifact_storage import Obligation
    from agents.cma_agent.retrieval import Evidence, LinkedRule, Match, SearchResult
    from datetime import date

    effective = date(2025, 4, 1)
    clause = Evidence(document_id="DISPUTE", version=1, id="ack", title="Disputes",
                      heading="Acknowledgement", body="Acknowledge each card dispute.",
                      conditions=[], exceptions=[], effective_from=effective, effective_to=None)
    rule = LinkedRule(id="ack-days", version=1, system_id="disputes",
                      effective_from=effective, effective_to=None,
                      definition={"field":"ack_days","op":"lte","value":2})
    def search(query, *, observe=None):
        assert query.bank_id == "meridian-demo" and "dispute" in query.query
        return SearchResult(status="FOUND", matches=[Match(evidence=clause, context=[])]), {
            ("DISPUTE", 1, "ack"): [rule],
        }
    monkeypatch.setattr(cma_agent, "search_policies_with_rules", search)
    item = Obligation(obligation_id=str(uuid4()), statement="Resolve each card dispute.")
    records = cma_agent.retrieve_obligation("meridian-demo", item)
    assert [record["id"] for record in records] == ["clause:DISPUTE:v1:ack", "rule:ack-days:v1"]


def test_provider_failure_preserves_validated_obligations(tmp_path, monkeypatch):
    import httpx
    import sqlite3

    key, job = uuid4(), uuid4()
    digest = "a" * 64
    ref = cma_agent.Reference(
        operation="map_obligations", workflow_id=key, job_id=job, artifact_id=uuid4(),
        bucket="cma-handoffs", schema_version="3.0", sha256=digest,
        object_path=f"{job}/v1/{digest}.json",
    )
    calls = []

    def run(_, checkpoint, *, resumed=False):
        def retrieve():
            calls.append("retrieve")
            return [{"id": "control"}]

        assert checkpoint("retrieval:first-obligation", retrieve) == [{"id": "control"}]

        def classify():
            calls.append("first")
            return {"tag": "COVERED"}

        result = checkpoint("first-obligation", classify)
        if not resumed:
            run.retried = True
            raise httpx.HTTPStatusError(
                "limited", request=httpx.Request("POST", "https://provider.invalid"),
                response=httpx.Response(429),
            )
        return result

    monkeypatch.setattr(cma_agent, "publish_cma_audit", lambda *_: {"bucket": "agent-artifact"})
    monkeypatch.setattr(cma_agent, "publish_rea_handoff", lambda ref, task: {
        "bucket": "rea-handoff", "object_path": "test.json", "sha256": "b" * 64,
    })
    monkeypatch.setattr(cma_agent, "map_handoff", run)
    with sqlite3.connect(tmp_path / "test.sqlite") as conn:
        conn.execute("CREATE TABLE cma_tasks (id TEXT PRIMARY KEY, request TEXT, task TEXT)")
        conn.execute("CREATE TABLE cma_progress (task_id TEXT, request TEXT, obligation_id TEXT, mapping TEXT, PRIMARY KEY(task_id, request, obligation_id))")
        try:
            cma_agent.task_for(conn, str(key), ref)
        except httpx.HTTPStatusError:
            pass
        else:
            raise AssertionError("Expected rate limit")
        assert conn.execute("SELECT count(*) FROM cma_progress").fetchone() == (2,)
        assert cma_agent.task_for(conn, str(key), ref)["status"]["state"] == "completed"
        assert conn.execute("SELECT count(*) FROM cma_progress").fetchone() == (0,)
        assert calls == ["retrieve", "first"]


def test_model_pacing_uses_provider_token_usage(monkeypatch):
    import httpx

    monkeypatch.setattr(cma_agent, "next_model_call", 0.0)
    monkeypatch.setattr(cma_agent, "monotonic", lambda: 104.0)
    waits = []
    monkeypatch.setattr(cma_agent, "sleep", waits.append)
    response = httpx.Response(200, headers={"x-ratelimit-limit-tokens": "8000"},
                              json={"usage": {"total_tokens": 1600}})
    cma_agent.record_model_usage(response, started=100.0)
    cma_agent.pace_model_call()
    assert waits == [8.0]
