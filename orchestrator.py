import asyncio
from contextlib import contextmanager
from functools import partial
import hashlib
import json
import os
import re
from pathlib import Path
import secrets
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

import httpx
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from workflow_events import emit, events
from logging_and_traceability.audit import timeline, log_entries, workflows_for_correlation
from logging_and_traceability.tracer import record, trace_id, span

app = FastAPI(title="Regulatory workflow orchestrator")


def authorize(authorization, setting):
    token = os.getenv(setting)
    if not token:
        raise HTTPException(503, "Orchestrator authentication is not configured")
    if not secrets.compare_digest((authorization or "").encode(), ("Bearer " + token).encode()):
        raise HTTPException(401, "Invalid credentials")


def intake_access(authorization: str | None = Header(default=None)):
    authorize(authorization, "ORCHESTRATOR_TOKEN")


def reviewer_access(authorization: str | None = Header(default=None)):
    authorize(authorization, "ORCHESTRATOR_REVIEW_TOKEN")


def config(name):
    value = os.getenv(name)
    if not value:
        raise HTTPException(503, f"{name} is not configured")
    return value


@contextmanager
def db():
    with psycopg.connect(config("ORCHESTRATOR_DATABASE_URL"), connect_timeout=5,
                         row_factory=dict_row) as conn:
        yield conn


def workflow(conn, key, *, lock=False):
    sql = "SELECT * FROM regulatory.agent_runs WHERE id=%s"
    row = conn.execute(sql + (" FOR UPDATE" if lock else ""), (key,)).fetchone()
    if row is None:
        raise HTTPException(404, "Workflow not found")
    return row


def send(url, **kwargs):
    try:
        with httpx.Client(timeout=600, trust_env=False) as client:
            response = client.request(url=url, **kwargs)
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "Upstream agent request failed") from exc


@app.post("/workflows", dependencies=[Depends(intake_access)])
async def submit(request: Request, regulator: Literal["RBI", "SEBI"], source_url: str):
    from starlette.concurrency import run_in_threadpool

    max_bytes = 16 * 1024 * 1024
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > max_bytes:
            raise HTTPException(413)
        data.extend(chunk)
    return await run_in_threadpool(extract, regulator, source_url, bytes(data))


def start_workflow():
    key = uuid4()
    with db() as conn:
        conn.execute("INSERT INTO regulatory.agent_runs(id,state) VALUES (%s,'EXTRACTING')", (key,))
    return key


def extract(regulator, source_url, pdf, key=None, *, ria_only=False, expected_sha256=None, force=False):
    endpoint = config("RIA_URL").rstrip("/")
    key = key or start_workflow()
    started = monotonic()
    correlation = trace_id(key)
    source = {"regulator": regulator, "source_url": source_url}
    record("Orchestrator", "workflow_submitted", key, correlation_id=correlation)
    emit("RIA", "submitted", key=key)
    try:
        headers = {"X-Workflow-ID": str(key), "X-Correlation-ID": correlation}
        if pdf:
            result = send(endpoint + "/v1/jobs/upload", method="POST", params=source,
                          content=pdf, headers={**headers, "Content-Type": "application/pdf"})
        else:
            if expected_sha256:
                source["expected_sha256"] = expected_sha256
            if force:
                headers["X-Reprocess"] = "1"
            result = send(endpoint + "/v1/jobs/url", method="POST", json=source, headers=headers)
        job = UUID(result["job_id"])
        result_status = result["status"]
    except (HTTPException, KeyError, TypeError, ValueError):
        with db() as conn:
            conn.execute("UPDATE regulatory.agent_runs SET state='RIA_ERROR' WHERE id=%s", (key,))
        emit("RIA", "failed", "RIA request failed", key=key)
        record("Orchestrator", "ria_request_failed", key, correlation_id=correlation,
               status="failed", duration_ms=(monotonic()-started)*1000, error="RIA_REQUEST_FAILED")
        return get_workflow(key)
    with db() as conn:
        handoff = None
        state = "RIA_STOPPED"
        if result_status == "completed":
            if ria_only:
                state = "RIA_COMPLETED"
            else:
                handoff = conn.execute("""
                    SELECT artifact_id, sha256 FROM regulatory.cma_ready WHERE job_id=%s
                """, (job,)).fetchone()
                state = "AWAITING_APPROVAL" if handoff else "HANDOFF_PENDING"
        conn.execute("""
            UPDATE regulatory.agent_runs SET job_id=%s,state=%s,ria_status=%s,
                artifact_id=%s,handoff_sha256=%s WHERE id=%s
        """, (job, state, result["status"], handoff and handoff["artifact_id"],
              handoff and handoff["sha256"], key))
        row = workflow(conn, key)
    emit("RIA", row["state"].lower(), result_status, key=key)
    outcome = ("review" if state == "AWAITING_APPROVAL" or result_status == "REVIEW_REQUIRED"
               else "success" if state == "RIA_COMPLETED" else "failed" if state == "RIA_STOPPED" else "pending")
    record("Orchestrator", "human_review_requested" if state == "AWAITING_APPROVAL" else "ria_returned",
           key, correlation_id=correlation,
           status=outcome,
           task_id=job, duration_ms=(monotonic()-started)*1000)
    return row


@app.get("/workflows/{key}", dependencies=[Depends(intake_access)])
def get_workflow(key: UUID):
    with db() as conn:
        row = workflow(conn, key)
        was_pending = row["state"] == "HANDOFF_PENDING"
        if was_pending:
            conn.execute("""
                UPDATE regulatory.agent_runs r SET state='AWAITING_APPROVAL',
                    artifact_id=e.artifact_id,handoff_sha256=e.sha256
                FROM regulatory.cma_ready e WHERE r.id=%s AND e.job_id=r.job_id
            """, (key,))
            row = workflow(conn, key)
    if was_pending and row["state"] == "AWAITING_APPROVAL":
        record("Orchestrator", "human_review_requested", key, status="review", task_id=row["job_id"])
    return row


class Decision(BaseModel):
    approved: bool
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


@app.post("/workflows/{key}/review", dependencies=[Depends(reviewer_access)])
def review(key: UUID, decision: Decision):
    row = record_review(key, decision)
    return dispatch(key) if decision.approved else row


def record_review(key: UUID, decision: Decision):
    with db() as conn:
        row = workflow(conn, key, lock=True)
        if row["state"] != "AWAITING_APPROVAL" or row["handoff_sha256"] != decision.sha256:
            raise HTTPException(409, "Workflow or reviewed checksum no longer matches")
        state = "REJECTED"
        if decision.approved:
            recipient = UUID(config("CMA_AUTH_USER_ID"))
            grant = conn.execute("""
                INSERT INTO regulatory.cma_approvals(artifact_id,recipient,artifact_sha256)
                SELECT artifact_id,%s,sha256 FROM regulatory.cma_ready
                WHERE artifact_id=%s AND sha256=%s
                ON CONFLICT (recipient,artifact_id) DO UPDATE
                   SET artifact_sha256=excluded.artifact_sha256, processed_at=NULL
                WHERE regulatory.cma_approvals.artifact_sha256 IS DISTINCT FROM excluded.artifact_sha256
            """, (recipient, row["artifact_id"], decision.sha256))
            if grant.rowcount == 0 and not approved_handoff(conn, row, recipient):
                raise HTTPException(409, "Reviewed handoff is no longer current")
            state = "APPROVED"
        conn.execute("UPDATE regulatory.agent_runs SET state=%s WHERE id=%s", (state, key))
    record("Orchestrator", "human_approved" if decision.approved else "human_rejected",
           key, status="success" if decision.approved else "failed")
    return get_workflow(key)


def approved_handoff(conn, row, recipient):
    return conn.execute("""
        SELECT e.artifact_id,e.job_id,e.bucket,e.object_path,e.sha256,e.schema_version
        FROM regulatory.cma_ready e JOIN regulatory.cma_approvals a USING(artifact_id)
        WHERE e.artifact_id=%s AND e.sha256=%s AND a.recipient=%s AND a.artifact_sha256=e.sha256
        FOR SHARE OF a
    """, (row["artifact_id"], row["handoff_sha256"], recipient)).fetchone()


def cma_rpc(method, params, request_id):
    result = send(config("CMA_A2A_URL"), method="POST",
                  headers={"Authorization": "Bearer " + config("CMA_A2A_TOKEN")},
                  json={"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
    if isinstance(result, dict) and result.get("id") == request_id and isinstance(result.get("error"), dict):
        message = result["error"].get("message")
        if isinstance(message, str):
            raise HTTPException(502, message)
    if not isinstance(result, dict) or result.get("id") != request_id or not isinstance(result.get("result"), dict):
        raise HTTPException(502, "CMA did not return an A2A result")
    return result["result"]


def validate_cma_completion(key, approved_checksum, result):
    if result.get("status", {}).get("state") != "completed":
        return
    handoff = result.get("rea_handoff")
    data = [part.get("data") for artifact in result.get("artifacts", [])
            for part in artifact.get("parts", []) if part.get("kind") == "data"]
    digest = handoff.get("sha256") if isinstance(handoff, dict) else None
    if (not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
            or handoff.get("bucket") != "rea-handoff"
            or handoff.get("object_path") != f"{key}/v1/{digest}.json"
            or len(data) != 1 or not isinstance(data[0], dict)
            or data[0].get("workflow_id") != str(key) or data[0].get("sha256") != approved_checksum):
        raise HTTPException(502, "CMA did not confirm storage of the approved mapping")


@app.post("/workflows/{key}/dispatch", dependencies=[Depends(reviewer_access)])
def dispatch(key: UUID):
    with db() as conn:
        row = workflow(conn, key, lock=True)
        if row["state"] == "CMA_DISPATCHED" and (row["cma_result"] or {}).get("rea_handoff"):
            return row
        if row["state"] not in {"APPROVED", "CMA_DISPATCHED"}:
            raise HTTPException(409, "Workflow requires approval")
        handoff = approved_handoff(conn, row, UUID(config("CMA_AUTH_USER_ID")))
        if handoff is None:
            raise HTTPException(409, "Approval for this handoff is unavailable")
        data = {name: str(value) if isinstance(value, UUID) else value for name, value in handoff.items()}
        data.update(workflow_id=str(key), correlation_id=trace_id(key), operation="map_obligations")
        record("Orchestrator", "cma_dispatched", key)
        message = {"kind": "message", "role": "user", "messageId": str(key),
                   "parts": [{"kind": "data", "data": data}]}
        started = monotonic()
        try:
            result = cma_rpc("message/send", {"message": message}, str(key))
            validate_cma_completion(key, row["handoff_sha256"], result)
        except Exception as exc:
            record("Orchestrator", "cma_dispatch_failed", key, status="failed",
                   duration_ms=(monotonic()-started)*1000, error=exc)
            raise
        conn.execute("""
            UPDATE regulatory.agent_runs SET state='CMA_DISPATCHED',cma_result=%s WHERE id=%s
        """, (Jsonb(result), key))
        updated = workflow(conn, key)
    finished = result.get("status", {}).get("state") == "completed"
    record("Orchestrator", "workflow_completed" if finished else "cma_result_returned", key,
           status="success" if finished else "pending", task_id=result.get("id"),
           duration_ms=(monotonic()-started)*1000)
    return updated


@app.post("/workflows/{key}/refresh", dependencies=[Depends(intake_access)])
def refresh(key: UUID):
    with db() as conn:
        row = workflow(conn, key, lock=True)
        task = row["cma_result"]
        if not task or task.get("kind") != "task":
            return row
        if task.get("status", {}).get("state") == "completed":
            return row
        result = cma_rpc("tasks/get", {"id": task["id"]}, str(key))
        validate_cma_completion(key, row["handoff_sha256"], result)
        conn.execute("UPDATE regulatory.agent_runs SET cma_result=%s WHERE id=%s", (Jsonb(result), key))
        return workflow(conn, key)



def local_console(request: Request):
    loopback = {"127.0.0.1", "::1"}
    if (os.getenv("ORCHESTRATOR_LOCAL_CONSOLE") != "1"
            or request.client is None or request.client.host not in loopback
            or request.url.hostname not in loopback | {"localhost"}):
        raise HTTPException(403, "This console requires local access")
    if request.method == "POST" and request.headers.get("origin") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "This action requires the local console origin")


frontend_dir = Path(__file__).with_name("frontend") / "dist"
app.mount("/assets", StaticFiles(directory=frontend_dir / "assets", check_dir=False), name="frontend-assets")


@app.get("/", include_in_schema=False, dependencies=[Depends(local_console)])
def console_page():
    entrypoint = frontend_dir / "index.html"
    if not entrypoint.is_file():
        raise HTTPException(503, "Build the frontend with npm --prefix frontend run build")
    return FileResponse(entrypoint, headers={
        "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        "Cache-Control": "no-store",
    })


@app.get("/local-console/workflows", dependencies=[Depends(local_console)])
def console_workflows():
    with db() as conn:
        return conn.execute("""
            SELECT id,job_id,state FROM regulatory.agent_runs
            ORDER BY CASE state WHEN 'AWAITING_APPROVAL' THEN 0 WHEN 'APPROVED' THEN 1 ELSE 2 END,id
        """).fetchall()


def completed_cma_run(jobs, key=None):
    if not jobs:
        return None
    with db() as conn:
        rows = conn.execute("""
            SELECT r.id,r.state,r.handoff_sha256,r.cma_result
            FROM regulatory.agent_runs r
            JOIN regulatory.cma_ready e ON e.artifact_id=r.artifact_id AND e.job_id=r.job_id
            WHERE r.job_id=ANY(%s::uuid[]) AND r.state='CMA_DISPATCHED'
                AND (%s::uuid IS NULL OR r.id=%s)
                AND r.cma_result #>> '{status,state}' = 'completed'
                AND r.cma_result #>> '{rea_handoff,bucket}' = 'rea-handoff'
            ORDER BY e.created_at DESC,r.id
        """, (jobs, key, key)).fetchall()
    for row in rows:
        try:
            validate_cma_completion(row["id"], row["handoff_sha256"], row["cma_result"])
        except HTTPException:
            continue
        return {"id": row["id"], "state": row["state"], "already_processed": True}
    return None


@app.post("/local-console/workflows", status_code=202, dependencies=[Depends(local_console)])
async def console_submit(background: BackgroundTasks, regulator: Literal["RBI", "SEBI"],
                         source_url: str, mode: Literal["ria", "ria-cma"] = "ria",
                         reprocess_from: UUID | None = None, retry_extraction: bool = False):
    if len(source_url) > 2048:
        raise HTTPException(422, "Circular URL is too long")
    origin = config("RIA_URL").rstrip("/")
    verified = await run_in_threadpool(send, origin + "/v1/jobs/console-matches", method="POST",
                                       json={"regulator": regulator, "source_url": source_url})
    existing = None if retry_extraction else await run_in_threadpool(completed_cma_run, verified["jobs"], reprocess_from)
    if reprocess_from is not None and existing is None:
        raise HTTPException(409, "The PDF no longer matches the saved mapping. Submit it as a new circular.")
    if existing and reprocess_from is None:
        return existing
    key = await run_in_threadpool(start_workflow)
    action = partial(extract, regulator, source_url, b"", key,
                     ria_only=(mode == "ria" and reprocess_from is None),
                     expected_sha256=verified["sha256"], force=retry_extraction or reprocess_from is not None)
    background.add_task(console_run, key, "RIA", action)
    return {"id": key, "state": "EXTRACTING"}


@app.get("/local-console/workflows/{key}", dependencies=[Depends(local_console)])
def console_view(key: UUID):
    row = get_workflow(key)
    handoff = None
    if row["state"] in {"AWAITING_APPROVAL", "APPROVED"}:
        origin = config("RIA_URL").rstrip("/")
        handoff = send(f"{origin}/v1/jobs/{row['job_id']}/console-handoff", method="GET")["handoff"]
        if handoff is None:
            raise HTTPException(409, "The saved handoff is unavailable")
        data = json.dumps(handoff, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        if hashlib.sha256(data.encode()).hexdigest() != row["handoff_sha256"]:
            raise HTTPException(409, "The saved handoff changed after it was prepared for review")
    ria = None
    if row["job_id"]:
        origin = config("RIA_URL").rstrip("/")
        data = send(f"{origin}/v1/jobs/{row['job_id']}", method="GET")
        extraction = data.get("result") or {}
        ria = {
            "status": data["status"],
            "review_reason": data.get("review_reason"),
            "source_url": (extraction.get("document") or {}).get("source_url"),
            "regulator": (extraction.get("document") or {}).get("regulator"),
            "obligations": extraction.get("obligations") or [],
            "validation_issues": list(dict.fromkeys(
                issue for chunk in (extraction.get("reconciliation") or {}).get("chunks", [])
                for issue in chunk.get("issues", [])
            )),
        }
    result = row["cma_result"]
    return {"workflow": row, "handoff": handoff, "ria": ria,
            "cma_checksum": result_checksum(result) if result else None}


def console_run(key, agent, action, *args):
    try:
        with span("Orchestrator", "background_" + agent.lower(), key):
            action(*args)
    except Exception as exc:
        message = exc.detail if isinstance(exc, HTTPException) else "Agent request failed"
        if agent == "RIA":
            with db() as conn:
                conn.execute("UPDATE regulatory.agent_runs SET state='RIA_ERROR' WHERE id=%s AND state='EXTRACTING'", (key,))
        emit(agent, "failed", message, key=key)
        record("Orchestrator", "background_failed", key, status="failed", error=exc)
    else:
        if agent == "CMA":
            emit("CMA", "completed", key=key)


@app.post("/local-console/workflows/{key}/review", status_code=202, dependencies=[Depends(local_console)])
def console_review(key: UUID, decision: Decision, background: BackgroundTasks):
    row = record_review(key, decision)
    if decision.approved:
        emit("RIA", "approved", key=key)
        emit("CMA", "queued", key=key)
        background.add_task(console_run, key, "CMA", dispatch, key)
    return row


@app.post("/local-console/workflows/{key}/dispatch", status_code=202, dependencies=[Depends(local_console)])
def console_dispatch(key: UUID, background: BackgroundTasks):
    row = get_workflow(key)
    if row["state"] != "APPROVED":
        raise HTTPException(409, "Workflow requires approval before retry")
    emit("CMA", "queued", key=key)
    background.add_task(console_run, key, "CMA", dispatch, key)
    return row


@app.get("/local-console/workflows/{key}/events", dependencies=[Depends(local_console)])
async def console_events(key: UUID, request: Request, last_event_id: int = Header(0)):
    def exists():
        with db() as conn:
            workflow(conn, key)
    await run_in_threadpool(exists)

    async def stream():
        cursor = max(0, last_event_id)
        while not await request.is_disconnected():
            batch = await run_in_threadpool(events, key, cursor)
            for event in batch:
                cursor = event["id"]
                yield f"id: {cursor}\ndata: {json.dumps(event)}\n\n"
            if not batch:
                yield ": keepalive\n\n"
                await asyncio.sleep(1)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/local-console/workflows/{key}/cma-review", dependencies=[Depends(local_console)])
def console_cma_review(key: UUID, decision: Decision):
    row = get_workflow(key)
    result = row["cma_result"]
    if not result or result.get("status", {}).get("state") != "completed" or not result.get("rea_handoff"):
        raise HTTPException(409, "CMA mapping is unavailable")
    if not decision.approved or result_checksum(result) != decision.sha256:
        raise HTTPException(409, "Reviewed mapping no longer matches")
    emit("CMA", "reviewed", decision.sha256, key=key)
    record("Orchestrator", "cma_mapping_reviewed", key, status="success")
    return {"reviewed": True}


@app.get("/workflows/{key}/trace", dependencies=[Depends(intake_access)])
def workflow_trace(key: UUID):
    return {"workflow_id": str(key), "events": timeline(key), "logs": log_entries(key)}


@app.get("/local-console/traces/{key}", dependencies=[Depends(local_console)])
def console_trace(key: UUID):
    return {"workflow_id": str(key), "events": timeline(key), "logs": log_entries(key)}


@app.get("/local-console/trace-search", dependencies=[Depends(local_console)])
def console_trace_search(correlation_id: UUID):
    return {"workflows": workflows_for_correlation(correlation_id)}


def result_checksum(result):
    return hashlib.sha256(json.dumps(result, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

@app.post("/local-console/workflows/{key}/rea", status_code=202, dependencies=[Depends(local_console)])
def console_engineer(key: UUID, decision: Decision, background: BackgroundTasks):
    from agents.rea_agent.runtime import run
    row = get_workflow(key)
    result = row.get("cma_result") or {}
    if (not decision.approved or decision.sha256 != result_checksum(result)
            or result.get("status", {}).get("state") != "completed" or not result.get("rea_handoff")):
        raise HTTPException(409, "Approve the exact completed CMA mapping before rule engineering")
    if not all(os.getenv(name) for name in ("REA_LLM_ENDPOINT", "REA_LLM_MODEL", "REA_LLM_KEY")):
        raise HTTPException(503, "Configure REA_LLM_ENDPOINT, REA_LLM_MODEL and REA_LLM_KEY before starting REA")
    with db() as conn:
        ready = conn.execute("""
            SELECT to_regclass('regulatory.rea_executions') IS NOT NULL
                AND to_regclass('regulatory.rea_candidates') IS NOT NULL AS ready
        """).fetchone()["ready"]
    if not ready:
        detail = "Rule engineering could not start. Apply agent database migration 009_rea_registry.sql, then retry."
        emit("REA", "failed", detail, key=key)
        raise HTTPException(503, detail)
    emit("REA", "queued", key=key)
    emit("CMA", "reviewed", decision.sha256, key=key)
    background.add_task(console_run, key, "REA", run, key, row, db)
    return {"accepted": True}


@app.post("/local-console/workflows/{key}/rea/obligations/{obligation_id}", dependencies=[Depends(local_console)])
def engineer_obligation(key: UUID, obligation_id: UUID, decision: Decision):
    from agents.rea_agent.runtime import run
    row = get_workflow(key)
    result = row.get("cma_result") or {}
    if (not decision.approved or decision.sha256 != result_checksum(result)
            or result.get("status", {}).get("state") != "completed" or not result.get("rea_handoff")):
        raise HTTPException(409, "Select the current completed CMA mapping")
    try:
        return run(key, row, db, obligation_id)
    except ValueError as exc:
        raise HTTPException(422, "The selected obligation or its source could not be verified") from exc


@app.post("/local-console/workflows/{key}/rea/test-case", dependencies=[Depends(local_console)])
def run_rea_test_case(key: UUID, payload: dict):
    from agents.rea_agent.engineering import ProposedRule, ProposedTest, canonical, evaluate_proposed
    with db() as conn:
        workflow(conn, key)
    try:
        case = ProposedTest.model_validate(payload["case"])
        draft = ProposedRule.model_validate({**payload["rule"], "test_cases": payload["original_cases"]})
        fields = {condition.field for condition in draft.conditions} | set(draft.output_fields.values())
        if draft.unsupported_reason or not draft.output_fields or not fields <= draft.inputs.keys():
            raise ValueError("Rule has unsupported or unbound operations")
        actual = evaluate_proposed(draft, case.fixture).model_dump()
        passed = canonical(actual) == canonical(case.expected.model_dump())
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(422, "Check the rule, fixture, and structured expected outcome.") from exc
    return {"actual": actual, "passed": passed}
