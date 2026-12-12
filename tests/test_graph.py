from uuid import uuid4
import hashlib
import json
import httpx
import pytest
from fastapi import HTTPException
from agents.RIA_agent import service


def test_model_retries_rate_limited_batch(monkeypatch):
    calls, delays = [], []
    monkeypatch.setattr(service, "sleep", delays.append)

    def respond(request):
        calls.append(request.content)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "19"})
        return httpx.Response(200, json={"choices": []})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        reply = service.request_extraction(client, "https://model.example", {}, {"model": "test"})
    assert reply.status_code == 200
    assert len(calls) == 2 and calls[0] == calls[1]
    assert delays == [19]


def test_local_parser_timeout_has_its_own_status(monkeypatch):
    monkeypatch.delenv("PARSER_SOCKET", raising=False)
    monkeypatch.setattr(service, "event", lambda *_: None)

    def timeout(args, **kwargs):
        assert kwargs["timeout"] == 480
        raise service.subprocess.TimeoutExpired(args, kwargs["timeout"])

    monkeypatch.setattr(service.subprocess, "run", timeout)
    with pytest.raises(ValueError, match="^PARSER_TIMEOUT$"):
        service.parse({"job": uuid4(), "data": b"%PDF-test"})


def test_local_parser_uses_credential_free_subprocess(monkeypatch):
    monkeypatch.delenv("PARSER_SOCKET", raising=False)
    monkeypatch.setenv("DATABASE_URL", "private")
    monkeypatch.setenv("LLM_KEY", "private")
    monkeypatch.setattr(service, "event", lambda *_: None)
    block = {"page": 1, "ref": "#/texts/0", "heading": None, "kind": "text",
             "text": "Banks shall report.",
             "bbox": {"l": 0, "t": 0, "r": 10, "b": 10, "coord_origin": "TOPLEFT"}}

    def run(args, **kwargs):
        assert service.Path(args[-1]).name == "document_parser.py"
        assert kwargs["input"] == b"%PDF-test"
        assert "DATABASE_URL" not in kwargs["env"]
        assert "LLM_KEY" not in kwargs["env"]
        return service.subprocess.CompletedProcess(args, 0, json.dumps([block]).encode())

    monkeypatch.setattr(service.subprocess, "run", run)
    assert service.parse({"job": uuid4(), "data": b"%PDF-test"}) == {"blocks": [block]}


@pytest.mark.parametrize("error", [
    httpx.ConnectError("socket unavailable"),
    RuntimeError("Attempted to connect to a UNIX socket on a Windows system."),
])
def test_unavailable_parser_reports_specific_status(monkeypatch, error):
    monkeypatch.setenv("PARSER_SOCKET", "/ipc/parser.sock")
    monkeypatch.setattr(service, "event", lambda *_: None)

    def unavailable(request):
        raise error

    client = httpx.Client
    monkeypatch.setattr(service.httpx, "Client",
                        lambda **_: client(transport=httpx.MockTransport(unavailable)))
    with pytest.raises(ValueError, match="^PARSER_UNAVAILABLE$"):
        service.parse({"job": uuid4(), "data": b"%PDF-1.7"})

@pytest.mark.parametrize("blocks", [
    {"text": "Banks shall report."},
    [{"ref": "#/texts/0", "page": "1", "heading": None, "kind": "text",
      "text": "Banks shall report.", "bbox": {}}],
])
def test_invalid_parser_output_requires_review(blocks):
    with pytest.raises(ValueError,match="REVIEW_REQUIRED"):
        service.validate_blocks(blocks)

def test_failed_scan_never_reaches_parser(monkeypatch):
    stages=[]
    monkeypatch.setattr(service,"event",lambda _,stage:stages.append(stage))
    monkeypatch.setattr(service.security,"retrieve",lambda *_:b"%PDF-1.7")
    revisions = []
    monkeypatch.setattr(service, "record_revision", lambda *args: revisions.append(args))
    def deny(_):
        raise ValueError("SCAN_INCONCLUSIVE")
    monkeypatch.setattr(service.security,"scan",deny)
    with pytest.raises(ValueError,match="SCAN_INCONCLUSIVE"):
        service.pipeline.invoke({"job":uuid4(),"source":service.Source(regulator="RBI",source_url="https://rbi.org.in/a.pdf"),"upload":None})
    assert stages==["verification","scan"]
    assert len(revisions) == 1

def test_verified_document_produces_revision_bound_evidence(monkeypatch):
    data = b"%PDF-1.7"
    block = {
        "ref": "#/texts/0", "page": 1, "heading": None, "kind": "text",
        "text": "Banks shall report.",
        "bbox": {"l": 0, "t": 0, "r": 10, "b": 10, "coord_origin": "TOPLEFT"},
    }
    stages = []
    monkeypatch.setenv("PARSER_SOCKET", "/ipc/parser.sock")
    monkeypatch.setattr(service, "event", lambda _, stage: stages.append(stage))
    monkeypatch.setattr(service.security, "retrieve", lambda *_: data)
    monkeypatch.setattr(service, "record_revision", lambda *_: None)
    monkeypatch.setattr(service.security, "scan", lambda _: "ClamAV test")
    monkeypatch.setenv("LLM_ENDPOINT", "https://model.example/extract")
    monkeypatch.setenv("LLM_KEY", "test-model-key")
    monkeypatch.setenv("LLM_MODEL", "test-model")

    def respond(request):
        if request.url.host == "parser":
            assert request.content == data
            assert "Authorization" not in request.headers
            return httpx.Response(200, json=[block])
        assert request.headers["Authorization"] == "Bearer test-model-key"
        selection = {"ambiguous": False, "picks": [
            {"index": 0, "quote": block["text"], "area": "return_reconciliation", "system": "Returns Register"},
        ]}
        return httpx.Response(200, json={"choices": [
            {"message": {"content": json.dumps(selection)}},
        ]})

    client = httpx.Client
    monkeypatch.setattr(service.httpx, "Client",
                        lambda **_: client(transport=httpx.MockTransport(respond)))
    source = service.Source(regulator="RBI", source_url="https://rbi.org.in/a.pdf")
    result = service.pipeline.invoke({"job": uuid4(), "source": source, "upload": data})
    assert stages == ["verification", "scan", "parse", "extract"]
    obligation, = result["obligations"]
    assert obligation["potential_change"]["area"] == "return_reconciliation"
    assert obligation["potential_change"]["system"] == "Returns Register"
    citation = obligation["citation"]
    assert citation["document_sha256"] == hashlib.sha256(data).hexdigest()
    assert citation["quote"] == block["text"]


@pytest.mark.parametrize("empty,retry", [(False,False), (True,False), (False,True)])
def test_local_model_selection_binds_to_server_text(monkeypatch, empty, retry):
    monkeypatch.delenv("PARSER_SOCKET", raising=False)
    monkeypatch.setenv("LLM_ENDPOINT", "https://model.example/extract")
    monkeypatch.setenv("LLM_KEY", "test")
    monkeypatch.setenv("LLM_MODEL", "test")
    monkeypatch.setattr(service, "event", lambda *_: None)
    block = {"page": 1, "ref": "#/texts/0", "text": "Banks shall report."}

    requests = []

    def respond(request):
        payload = json.loads(request.content)
        assert json.loads(payload["messages"][1]["content"])[0]["index"] == 0
        requests.append(payload)
        if retry and len(requests) == 2:
            assert "failed evidence validation" in payload["messages"][0]["content"]
        duty = {"source_ref": block["ref"], "basis": "explicit", "duty_bearer": "regulated_entity", "modality": "must",
                "quote": block["text"], "area": "return_reconciliation", "system": "Returns Register"}
        selection = {"ambiguous": False, "picks": [] if empty else [
            {**duty, "statement": "Submit the required reports."},
            {**duty, "statement": "File a separate return."},
        ]}
        if retry and len(requests) == 1:
            selection["picks"][0]["source_ref"] = "#/texts/1"
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(selection)}}]})

    client = httpx.Client
    monkeypatch.setattr(service.httpx, "Client",
                        lambda **_: client(transport=httpx.MockTransport(respond)))
    state = {"job": uuid4(), "blocks": [block], "digest": "a" * 64}
    if empty:
        with pytest.raises(ValueError, match="REVIEW_REQUIRED"):
            service.extract(state)
        return
    result = service.extract(state)
    assert len(requests) == (2 if retry else 1)
    assert result["obligations"][0]["citation"]["quote"] == block["text"]
    assert [item["statement"] for item in result["obligations"]] == [
        "Submit the required reports.", "File a separate return.",
    ]
    assert len({item["obligation_id"] for item in result["obligations"]}) == 2


def test_local_extraction_rejects_misattributed_and_non_obligation_picks(monkeypatch):
    monkeypatch.delenv("PARSER_SOCKET", raising=False)
    monkeypatch.setenv("LLM_ENDPOINT", "https://model.example/extract")
    monkeypatch.setenv("LLM_KEY", "test")
    monkeypatch.setenv("LLM_MODEL", "test")
    monkeypatch.setattr(service, "event", lambda *_: None)
    letterhead = {"page": 1, "ref": "#/texts/1", "text": "Reserve Bank letterhead"}
    direction = {"page": 2, "ref": "#/texts/2", "text":
                 "A bank shall send mandatory alerts. These Directions shall apply to commercial banks."}
    alerts = {"basis": "explicit", "duty_bearer": "regulated_entity", "modality": "must", "area": "transaction_alerts",
              "system": None, "statement": "A bank must send mandatory alerts."}
    scope = {"source_ref": "#/texts/2", "basis": "explicit", "duty_bearer": "regulated_entity", "modality": "applicability",
             "quote": "These Directions shall apply to commercial banks.", "area": "applicability_scope",
             "system": None, "statement": "Commercial banks must comply with these Directions."}
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        invented = {**alerts, "source_ref": "#/texts/2", "quote": "A bank shall report every alert within one hour.",
                    "statement": "A bank must report every alert within one hour."}
        if len(requests) == 2:
            # The repair request: the model insists on the invented quote.
            content = json.dumps({"ambiguous": False, "picks": [invented]})
            return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})
        # The alerts duty is pinned to the letterhead but quoted exactly; the invented quote exists nowhere.
        picks = [{**alerts, "source_ref": "#/texts/1", "quote": "A bank shall send mandatory alerts."}, scope,
                 invented]
        content = json.dumps({"ambiguous": False, "picks": picks})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    client = httpx.Client
    monkeypatch.setattr(service.httpx, "Client",
                        lambda **_: client(transport=httpx.MockTransport(respond)))
    result = service.extract({"job": uuid4(), "blocks": [letterhead, direction], "digest": "a" * 64})
    assert len(requests) == 2
    repair = requests[1]["messages"]
    assert repair[-2]["role"] == "assistant" and "failed evidence validation" in repair[-1]["content"]
    assert "within one hour" in repair[-1]["content"] and "mandatory alerts" not in repair[-1]["content"]
    obligation, = result["obligations"]
    assert obligation["citation"]["ref"] == "#/texts/2"
    assert obligation["citation"]["quote"] == "A bank shall send mandatory alerts."
    assert obligation["citation"]["model_cited_ref"] == "#/texts/1"
    reasons = sorted(r["reason"] for r in result["reconciliation"]["rejected_picks"])
    assert reasons == ["non_obligation", "ungrounded"]
    assert not any(c["issues"] for c in result["reconciliation"]["chunks"])


def test_review_reason_is_audited_without_changing_status(monkeypatch):
    from unittest.mock import MagicMock
    db = MagicMock()
    monkeypatch.setattr(service, "db", db)
    monkeypatch.setattr(service,"verified_input",lambda *_: (b"pdf","digest"))
    monkeypatch.setattr(service,"previous_result",lambda *_: None)
    def review(_):
        raise service.ExtractionReview("MODEL_FLAGGED_AMBIGUITY")
    monkeypatch.setattr(service.pipeline, "invoke", review)
    source = service.Source(regulator="RBI", source_url="https://rbi.org.in/source.pdf")
    result = service.process(source, None, "test-owner")
    assert result["status"] == "REVIEW_REQUIRED"
    assert result["review_reason"] == "MODEL_FLAGGED_AMBIGUITY"
    calls = db.return_value.__enter__.return_value.execute.call_args_list
    assert any(call.args[1] == (result["job_id"], "MODEL_FLAGGED_AMBIGUITY") for call in calls)

def test_duplicate_returns_before_job_creation(monkeypatch):
    source = service.Source(regulator="RBI",source_url="https://rbi.org.in/test.pdf")
    cached = {"job_id": uuid4(), "already_processed":True,"result":{"obligations":[{}]}}
    monkeypatch.setattr(service,"verified_input",lambda *_:(b"pdf","digest"))
    monkeypatch.setattr(service,"previous_result",lambda owner,src,h: cached if h=="digest" else None)
    published = []
    monkeypatch.setattr(service,"try_publish",lambda job, _: published.append(job))
    assert service.process(source,b"pdf","local-console") == cached
    assert published == [cached["job_id"]]

@pytest.fixture(autouse=True)
def configured_test_budget(monkeypatch):
    from agents.RIA_agent.document_pipeline import Budget
    monkeypatch.setattr(service,"runtime_budget",lambda model: Budget(100000,1000,lambda messages:len(json.dumps(messages))))


@pytest.mark.parametrize("reasoning,expected", [("high", {"effort": "high"}), ("none", {"enabled": False}), (None, None)])
def test_openrouter_request_options_come_from_settings(monkeypatch, reasoning, expected):
    monkeypatch.delenv("PARSER_SOCKET", raising=False)
    monkeypatch.setenv("LLM_ENDPOINT", "https://openrouter.ai/api/v1/chat/completions")
    monkeypatch.setenv("LLM_KEY", "test")
    monkeypatch.setenv("LLM_MODEL", "any/model")
    monkeypatch.setenv("LLM_STRUCTURED_OUTPUT", "json_schema")
    if reasoning:
        monkeypatch.setenv("LLM_REASONING", reasoning)
    else:
        monkeypatch.delenv("LLM_REASONING", raising=False)
    monkeypatch.setattr(service, "event", lambda *_: None)
    block = {"page": 1, "ref": "#/texts/0", "text": "Banks shall report."}
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        pick = {"source_ref": block["ref"], "basis": "explicit", "duty_bearer": "regulated_entity",
                "modality": "must", "quote": block["text"], "authority_quote": None,
                "area": "reporting", "system": None, "statement": "A bank must report."}
        content = json.dumps({"ambiguous": False, "picks": [pick]})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    client = httpx.Client
    monkeypatch.setattr(service.httpx, "Client", lambda **_: client(transport=httpx.MockTransport(respond)))
    result = service.extract({"job": uuid4(), "blocks": [block], "digest": "a" * 64})
    request, = requests
    assert request.get("reasoning") == expected
    assert request["provider"] == {"require_parameters": True}
    pick_schema = request["response_format"]["json_schema"]["schema"]["$defs"]["ReferencedPick"]
    assert set(pick_schema["required"]) == set(pick_schema["properties"])
    assert pick_schema["properties"]["source_ref"]["enum"] == ["#/texts/0"]
    assert result["obligations"][0]["basis"] == "explicit"


def _gateway_request(monkeypatch, endpoint, style):
    monkeypatch.delenv("PARSER_SOCKET", raising=False)
    monkeypatch.setenv("LLM_ENDPOINT", endpoint)
    monkeypatch.setenv("LLM_KEY", "gateway-key")
    monkeypatch.setenv("LLM_MODEL", "any/model")
    monkeypatch.setenv("LLM_STRUCTURED_OUTPUT", "json_schema")
    monkeypatch.setenv("LLM_REASONING", "medium")
    if style is None:
        monkeypatch.delenv("LLM_API_STYLE", raising=False)
    else:
        monkeypatch.setenv("LLM_API_STYLE", style)
    monkeypatch.setattr(service, "event", lambda *_: None)
    block = {"page": 1, "ref": "#/texts/0", "text": "Banks shall report."}
    requests = []

    def respond(request):
        requests.append((str(request.url), request.headers["authorization"], json.loads(request.content)))
        pick = {"source_ref": block["ref"], "basis": "explicit", "duty_bearer": "regulated_entity",
                "modality": "must", "quote": block["text"], "authority_quote": None,
                "area": "reporting", "system": None, "statement": "A bank must report."}
        content = json.dumps({"ambiguous": False, "picks": [pick]})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    client = httpx.Client
    monkeypatch.setattr(service.httpx, "Client", lambda **_: client(transport=httpx.MockTransport(respond)))
    service.extract({"job": uuid4(), "blocks": [block], "digest": "a" * 64})
    request, = requests
    return request


def test_gateway_fronting_openrouter_sends_openrouter_fields(monkeypatch):
    url, auth, body = _gateway_request(monkeypatch, "http://127.0.0.1:4000/v1/chat/completions", "openrouter")
    assert url == "http://127.0.0.1:4000/v1/chat/completions" and auth == "Bearer gateway-key"
    assert body["reasoning"] == {"effort": "medium"} and body["max_tokens"] == 1000
    assert body["provider"] == {"require_parameters": True}
    assert "reasoning_effort" not in body and "max_completion_tokens" not in body


@pytest.mark.parametrize("style", ["openai", None])
def test_openai_style_sends_openai_fields(monkeypatch, style):
    _, _, body = _gateway_request(monkeypatch, "http://127.0.0.1:4000/v1/chat/completions", style)
    assert body["reasoning_effort"] == "medium" and body["max_completion_tokens"] == 1000
    assert "reasoning" not in body and "provider" not in body
    assert body["response_format"]["type"] == "json_schema"


def test_invalid_api_style_is_a_configuration_error(monkeypatch):
    monkeypatch.setenv("LLM_API_STYLE", "grpc")
    monkeypatch.setenv("LLM_MODEL", "any/model")
    monkeypatch.setenv("LLM_ENDPOINT", "http://127.0.0.1:4000/v1/chat/completions")
    monkeypatch.setattr(service, "event", lambda *_: None)
    with pytest.raises(HTTPException) as caught:
        service.extract({"job": uuid4(), "blocks": [{"page": 1, "ref": "#/texts/0", "text": "x"}],
                         "digest": "a" * 64})
    assert caught.value.status_code == 503 and "LLM_API_STYLE" in caught.value.detail


def test_model_request_past_its_deadline_times_out():
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json={})))
    with pytest.raises(ValueError, match="MODEL_TIMEOUT"):
        service.post_within(client, "https://model.example", {}, {"model": "test"}, deadline=0)


def test_slow_transport_is_reported_as_model_timeout():
    def respond(request):
        raise httpx.ReadTimeout("slow", request=request)
    client = httpx.Client(transport=httpx.MockTransport(respond))
    with pytest.raises(ValueError, match="MODEL_TIMEOUT"):
        service.request_extraction(client, "https://model.example", {}, {"model": "test"}, timeout=5)


def test_request_budget_caps_model_calls_and_calls_are_recorded(monkeypatch):
    monkeypatch.delenv("PARSER_SOCKET", raising=False)
    monkeypatch.setenv("LLM_ENDPOINT", "https://model.example/extract")
    monkeypatch.setenv("LLM_KEY", "test")
    monkeypatch.setenv("LLM_MODEL", "test")
    monkeypatch.setenv("LLM_MAX_REQUESTS_PER_JOB", "1")
    monkeypatch.setattr(service, "event", lambda *_: None)
    block = {"page": 1, "ref": "#/texts/0", "text": "Banks shall report monthly."}
    requests = []

    def respond(request):
        requests.append(1)
        base = {"source_ref": block["ref"], "basis": "explicit", "duty_bearer": "regulated_entity",
                "modality": "must", "authority_quote": None, "area": "reporting", "system": None}
        picks = [{**base, "quote": "Banks shall report monthly.", "statement": "A bank must report monthly."},
                 {**base, "quote": "Banks shall report hourly.", "statement": "A bank must report hourly."}]
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {
            "content": json.dumps({"ambiguous": False, "picks": picks})}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 7,
                      "completion_tokens_details": {"reasoning_tokens": 3}}})

    client = httpx.Client
    monkeypatch.setattr(service.httpx, "Client", lambda **_: client(transport=httpx.MockTransport(respond)))
    result = service.extract({"job": uuid4(), "blocks": [block], "digest": "a" * 64})
    # The evidence repair would need a second call; the budget refuses it and keeps the grounded pick.
    assert len(requests) == 1
    assert [o["statement"] for o in result["obligations"]] == ["A bank must report monthly."]
    call, = result["reconciliation"]["model_calls"]
    assert call["finish_reason"] == "stop" and call["reasoning_tokens"] == 3 and call["targets"] == 1
    assert [r["reason"] for r in result["reconciliation"]["rejected_picks"]] == ["ungrounded"]


def _controls_setup(monkeypatch, replies):
    monkeypatch.delenv("PARSER_SOCKET", raising=False)
    monkeypatch.setenv("LLM_ENDPOINT", "https://model.example/extract")
    monkeypatch.setenv("LLM_KEY", "test")
    monkeypatch.setenv("LLM_MODEL", "test")
    monkeypatch.delenv("LLM_MAX_REQUESTS_PER_JOB", raising=False)
    monkeypatch.setattr(service, "event", lambda *_: None)
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        picks = replies[min(len(requests), len(replies)) - 1]
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {
            "content": json.dumps({"ambiguous": False, "picks": picks})}}]})

    client = httpx.Client
    monkeypatch.setattr(service.httpx, "Client", lambda **_: client(transport=httpx.MockTransport(respond)))
    return requests


CONTROLS_BLOCK = {"page": 1, "ref": "#/texts/0",
                  "text": "The bank shall put in place: (1) secure systems; (2) fraud detection."}


def _control(quote, statement):
    return {"source_ref": "#/texts/0", "basis": "explicit", "duty_bearer": "regulated_entity", "modality": "must",
            "quote": quote, "authority_quote": None, "area": "controls", "system": None, "statement": statement}


def test_compound_pick_is_split_by_the_repair_request(monkeypatch):
    merged = _control("(1) secure systems; (2) fraud detection.", "A bank must have secure systems and fraud detection.")
    split = [_control("(1) secure systems;", "A bank must have secure systems."),
             _control("(2) fraud detection.", "A bank must have fraud detection.")]
    requests = _controls_setup(monkeypatch, [[merged], split])
    result = service.extract({"job": uuid4(), "blocks": [CONTROLS_BLOCK], "digest": "a" * 64})
    assert len(requests) == 2 and "'compound'" in requests[1]["messages"][-1]["content"]
    assert sorted(o["statement"] for o in result["obligations"]) == [
        "A bank must have fraud detection.", "A bank must have secure systems."]


def test_compound_pick_left_unsplit_is_published_not_lost(monkeypatch):
    merged = _control("(1) secure systems; (2) fraud detection.", "A bank must have secure systems and fraud detection.")
    requests = _controls_setup(monkeypatch, [[merged], []])
    result = service.extract({"job": uuid4(), "blocks": [CONTROLS_BLOCK], "digest": "a" * 64})
    assert len(requests) == 2
    assert [o["statement"] for o in result["obligations"]] == ["A bank must have secure systems and fraud detection."]


def test_repair_reply_repeating_passed_picks_does_not_duplicate_them(monkeypatch):
    block = {"page": 1, "ref": "#/texts/0",
             "text": "(a) Customers shall be entitled to ₹100 per day of delay in resolution. "
                     "(b) The bank shall credit compensation within five working days."}
    entitled = _control("(a) Customers shall be entitled to \t100 per day of delay in resolution.",
                        "A bank must pay ₹100 per day of delay.")
    credit = _control("(b) The bank shall credit compensation within five working days.",
                      "A bank must credit compensation within five working days.")
    reworded = {**credit, "statement": "A bank must credit compensation within five working days, subject to para (n)."}
    entitled_missing = {**entitled, "quote": "(a) Customers shall be entitled to a refund per day."}
    requests = _controls_setup(monkeypatch, [[entitled_missing, credit], [entitled, reworded]])
    result = service.extract({"job": uuid4(), "blocks": [block], "digest": "a" * 64})
    assert len(requests) == 2
    assert sorted(o["statement"] for o in result["obligations"]) == [
        "A bank must credit compensation within five working days.", "A bank must pay ₹100 per day of delay."]
    assert [r["reason"] for r in result["reconciliation"]["rejected_picks"]] == ["duplicate"]
