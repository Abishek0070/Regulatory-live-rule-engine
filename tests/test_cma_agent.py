import json
from uuid import uuid4

import pytest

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
    monkeypatch.setattr(cma_agent, "model_call_interval", 0.0)
    clock = [104.0]
    waits = []

    def wait(delay):
        waits.append(delay)
        clock[0] += delay

    monkeypatch.setattr(cma_agent, "monotonic", lambda: clock[0])
    monkeypatch.setattr(cma_agent.cloud_pacing, "wait", wait)
    response = httpx.Response(200, headers={"x-ratelimit-limit-tokens": "8000"},
                              json={"usage": {"total_tokens": 1600}})
    cma_agent.record_model_usage(response, started=100.0)
    cma_agent.pace_model_call()
    assert waits == [8.0]
    cma_agent.pace_model_call()
    assert waits == [8.0, 12.0]
    cma_agent.defer_model_calls(20)
    cma_agent.pace_model_call()
    assert waits == [8.0, 12.0, 20.0]


def test_classification_worker_defaults_and_override(monkeypatch):
    monkeypatch.delenv("CMA_CLASSIFICATION_WORKERS", raising=False)
    monkeypatch.setenv("CMA_LLM_PROVIDER", "api")
    assert cma_agent.classification_workers() == 1
    monkeypatch.setenv("CMA_LLM_PROVIDER", "ollama")
    assert cma_agent.classification_workers() == 2
    monkeypatch.setenv("CMA_CLASSIFICATION_WORKERS", "3")
    assert cma_agent.classification_workers() == 3


def test_parallel_mapping_checkpoints_independent_successes_and_preserves_order(tmp_path, monkeypatch):
    import sqlite3
    from threading import Barrier, Lock, get_ident
    from types import SimpleNamespace

    import pytest

    key, job = uuid4(), uuid4()
    digest = "a" * 64
    ref = cma_agent.Reference(
        operation="map_obligations", workflow_id=key, job_id=job, artifact_id=uuid4(),
        bucket="cma-handoffs", schema_version="3.0", sha256=digest,
        object_path=f"{job}/v1/{digest}.json",
    )
    items = [SimpleNamespace(obligation_id=str(i), statement=f"obligation {i}") for i in range(4)]
    monkeypatch.setenv("CMA_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("CMA_CLASSIFICATION_WORKERS", "2")
    monkeypatch.setenv("CMA_BANK_ID", "test-bank")
    monkeypatch.setattr(cma_agent, "download", lambda *_: SimpleNamespace(obligations=items))
    monkeypatch.setattr(cma_agent, "emit", lambda *args, **kwargs: None)
    monkeypatch.setattr(cma_agent, "publish_cma_audit", lambda *_: {"bucket": "agent-artifact"})
    monkeypatch.setattr(cma_agent, "publish_rea_handoff", lambda *_: {"bucket": "rea-handoff"})
    path = tmp_path / "parallel.sqlite"
    barrier = Barrier(2)
    lock = Lock()
    caller = get_ident()
    calls = []
    retrievals = []
    retry = False

    def retrieve(bank, item, **kwargs):
        retrievals.append(item.obligation_id)
        return [{"id": "rule:" + item.obligation_id, "system_id": "bank"}]

    def compare(client, item, records):
        identifier = item.obligation_id
        assert get_ident() != caller
        assert records[0]["id"] == "rule:" + identifier
        with lock:
            calls.append(identifier)
        if not retry and identifier in ("0", "1"):
            barrier.wait(timeout=4)
        # A second connection can acquire a writer lock during inference.
        with sqlite3.connect(path, timeout=1) as other:
            other.execute("BEGIN IMMEDIATE")
        if identifier == "0" and not retry:
            raise ValueError("first mapping failed")
        return {"tag": "COVERED", "evidence": [{"id": records[0]["id"]}],
                "rationale": "test mapping", "gaps": []}

    monkeypatch.setattr(cma_agent, "retrieve_obligation", retrieve)
    monkeypatch.setattr(cma_agent, "compare", compare)
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE cma_tasks (id TEXT PRIMARY KEY, request TEXT, task TEXT)")
        conn.execute("CREATE TABLE cma_progress (task_id TEXT, request TEXT, obligation_id TEXT, mapping TEXT, PRIMARY KEY(task_id, request, obligation_id))")
        with pytest.raises(ValueError, match="first mapping failed"):
            cma_agent.task_for(conn, str(key), ref)
        assert conn.execute(
            "SELECT obligation_id FROM cma_progress WHERE obligation_id NOT LIKE 'retrieval:%' ORDER BY 1"
        ).fetchall() == [("1",), ("2",), ("3",)]
        retry = True
        task = cma_agent.task_for(conn, str(key), ref)
        assert conn.execute("SELECT count(*) FROM cma_progress").fetchone() == (0,)
        assert calls.count("0") == 2
        assert sorted(calls) == ["0", "0", "1", "2", "3"]
        assert retrievals == ["0", "1", "2", "3"]
        result = task["artifacts"][0]["parts"][0]["data"]["obligations"]
        assert [row["obligation_id"] for row in result] == ["0", "1", "2", "3"]
        assert [row["evidence"][0]["id"] for row in result] == ["rule:0", "rule:1", "rule:2", "rule:3"]


def test_openrouter_rate_limit_falls_back_to_ollama_without_forwarding_key(monkeypatch):
    import httpx
    from agents.RIA_agent.artifact_storage import Obligation

    monkeypatch.setenv("CMA_LLM_PROVIDER", "api")
    monkeypatch.setenv("CMA_LLM_ENDPOINT", "https://openrouter.ai/api/v1/chat/completions")
    monkeypatch.setenv("CMA_LLM_MODEL", "remote-model")
    monkeypatch.setenv("CMA_LLM_KEY", "cloud-token")
    monkeypatch.setenv("CMA_OLLAMA_MODEL", "qwen3.5:2b")
    monkeypatch.setattr(cma_agent, "pace_model_call", lambda: 0)
    monkeypatch.setattr(cma_agent, "defer_model_calls", lambda _: None)
    hosts = []

    def respond(request):
        hosts.append(request.url.host)
        if request.url.host == "openrouter.ai":
            assert request.headers["authorization"] == "Bearer cloud-token"
            return httpx.Response(429)
        assert request.url.host == "127.0.0.1"
        assert "authorization" not in request.headers
        return httpx.Response(200, json={"choices": [{"message": {"content":
            '{"tag":"NEW","rationale":"No matching control","gaps":[],"evidence":[]}'}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        item = Obligation(obligation_id=str(uuid4()), statement="Verify beneficiary identity.")
        records = [{"id": "rule:limit", "kind": "business_rule", "text": "Apply a transfer cap."}]
        assert cma_agent.compare(client, item, records)["tag"] == "NEW"
    assert hosts == ["openrouter.ai", "127.0.0.1"]


def _cma_api_env(monkeypatch, endpoint, **settings):
    for name in ("CMA_LLM_API_STYLE", "CMA_LLM_REASONING", "CMA_RATE_LIMIT_FALLBACK", "CMA_OLLAMA_ENDPOINT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CMA_LLM_PROVIDER", "api")
    monkeypatch.setenv("CMA_LLM_ENDPOINT", endpoint)
    monkeypatch.setenv("CMA_LLM_MODEL", "cma-mapper")
    monkeypatch.setenv("CMA_LLM_KEY", "gateway-token")
    monkeypatch.setenv("CMA_OLLAMA_MODEL", "qwen3.5:2b")
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(cma_agent, "pace_model_call", lambda: 0)
    monkeypatch.setattr(cma_agent, "defer_model_calls", lambda _: None)


NEW_MAPPING = {"choices": [{"message": {"content":
    '{"tag":"NEW","rationale":"No matching control","gaps":[],"evidence":[]}'}}]}


def _compare(respond):
    import httpx
    from agents.RIA_agent.artifact_storage import Obligation

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        item = Obligation(obligation_id=str(uuid4()), statement="Verify beneficiary identity.")
        records = [{"id": "rule:limit", "kind": "business_rule", "text": "Apply a transfer cap."}]
        return cma_agent.compare(client, item, records)


def test_gateway_rate_limit_falls_back_to_configured_ollama_endpoint(monkeypatch):
    import httpx

    _cma_api_env(monkeypatch, "http://127.0.0.1:4000/v1/chat/completions",
                 CMA_OLLAMA_ENDPOINT="http://ollama.internal:11434/v1/chat/completions")
    calls = []

    def respond(request):
        calls.append(str(request.url))
        if request.url.port == 4000:
            assert request.headers["authorization"] == "Bearer gateway-token"
            return httpx.Response(429)
        assert "authorization" not in request.headers
        return httpx.Response(200, json=NEW_MAPPING)

    assert _compare(respond)["tag"] == "NEW"
    assert calls == ["http://127.0.0.1:4000/v1/chat/completions",
                     "http://ollama.internal:11434/v1/chat/completions"]


def test_rate_limit_fallback_can_be_disabled(monkeypatch):
    import httpx
    import pytest

    _cma_api_env(monkeypatch, "http://127.0.0.1:4000/v1/chat/completions", CMA_RATE_LIMIT_FALLBACK="none")
    hosts = []

    def respond(request):
        hosts.append(request.url.host)
        return httpx.Response(429, headers={"Retry-After": "1"})

    monkeypatch.setattr(cma_agent, "sleep", lambda _: None)
    with pytest.raises(httpx.HTTPStatusError):
        _compare(respond)
    assert set(hosts) == {"127.0.0.1"}


@pytest.mark.parametrize("style,reasoning,expected", [
    ("openrouter", "none", {"reasoning": {"enabled": False}, "max_tokens": 512}),
    ("openrouter", None, {"max_tokens": 512}),
    ("openai", "none", {"reasoning_effort": "none", "max_completion_tokens": 512}),
])
def test_cma_reasoning_and_fields_come_from_settings_not_model_name(monkeypatch, style, reasoning, expected):
    import httpx

    settings = {"CMA_LLM_API_STYLE": style}
    if reasoning:
        settings["CMA_LLM_REASONING"] = reasoning
    _cma_api_env(monkeypatch, "http://127.0.0.1:4000/v1/chat/completions", **settings)
    bodies = []

    def respond(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=NEW_MAPPING)

    _compare(respond)
    body, = bodies
    assert body["model"] == "cma-mapper"
    assert {k: body[k] for k in expected} == expected
    for field in {"reasoning", "reasoning_effort", "max_tokens", "max_completion_tokens"} - set(expected):
        assert field not in body


def test_invalid_cma_settings_fail(monkeypatch):
    import pytest

    _cma_api_env(monkeypatch, "http://127.0.0.1:4000/v1/chat/completions", CMA_LLM_REASONING="extreme")
    with pytest.raises(ValueError, match="CMA_LLM_REASONING"):
        _compare(lambda request: None)
