"""Restricted local operator API. A tenant-bound database identity scopes every read."""
import json
import os
import secrets
from contextlib import contextmanager
from pathlib import Path
from datetime import date
from time import monotonic
from importlib.util import find_spec
from ipaddress import ip_address
from uuid import uuid4
from fastapi import APIRouter,Depends,HTTPException,Query,Request,Response
from pydantic import ValidationError
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool
from app.db import engine
from app.audit import Event,GENESIS,event_hash
from app.contracts import TASK,validate_task
from app.ria_input import adapt
from app.ria_input import RIA_MODELS
from app.local_keys import envelope,ROOT
from app.lifecycle import submit
from app import ui_trace

PREFIX="/api/console"
ORIGINS={"http://127.0.0.1:5173","http://localhost:5173"}
KEY=ROOT/"console.access"
SESSION=secrets.token_urlsafe(40)


def boundary(request:Request):
    if os.getenv("CMA_MODE")!="local-secure" or (not local_demo() and not KEY.exists()):
        raise HTTPException(503,"Local console disabled")
    if request.headers.get("origin") and request.headers["origin"] not in ORIGINS:
        raise HTTPException(403,"Origin denied")


def local_demo():
    return os.getenv("CMA_CONSOLE_MODE")=="loopback-demo"


def require_loopback(request:Request):
    try:
        local_peer=request.client is not None and ip_address(request.client.host).is_loopback
    except ValueError:
        local_peer=False
    demo_port = os.getenv('CMA_PORT', '8002')
    if not demo_port.isdigit() or not 1 <= int(demo_port) <= 65535:
        raise HTTPException(403, 'Invalid local demo port')
    hosts={host+":"+port for host in ("localhost","127.0.0.1","[::1]") for port in ("5173",demo_port)}
    if (not local_peer or request.headers.get("host","").lower() not in hosts
            or any(k=="forwarded" or k.startswith("x-forwarded-") for k in request.headers)
            or request.headers.get("sec-fetch-site")=="cross-site"):
        raise HTTPException(403,"Loopback demo access required")
    if request.method=="POST" and request.headers.get("origin") not in ORIGINS:
        raise HTTPException(403,"Local console origin required")


def auth(request:Request):
    boundary(request)
    if local_demo():
        require_loopback(request)
        return
    if not secrets.compare_digest(request.cookies.get("prism_session",""),SESSION):
        raise HTTPException(401,"Workspace sign-in required")


router=APIRouter(prefix=PREFIX,dependencies=[Depends(auth)])
login=APIRouter(prefix=PREFIX)


@login.post("/session")
def unlock(request:Request,response:Response):
    boundary(request)
    if local_demo():
        raise HTTPException(404,"Session endpoint disabled")
    if not secrets.compare_digest(request.headers.get("Authorization",""),"Bearer "+KEY.read_text().strip()):
        raise HTTPException(401,"Invalid workspace access key")
    response.set_cookie("prism_session",SESSION,httponly=True,samesite="strict",path=PREFIX)
    return {"authenticated":True}


@contextmanager
def reader():
    with engine().connect() as c:
        tenant=c.scalar(text("SELECT tenant_id FROM banking.reader_scope WHERE login=session_user AND NOT has_table_privilege(session_user,'banking.rules','UPDATE')"))
        if not tenant or (local_demo() and tenant!="BANK-001"):
            raise HTTPException(403,"Tenant reader required")
        yield c,tenant


def rows(c,sql,**params):
    return [dict(r) for r in c.execute(text(sql),params).mappings()]


@router.get("/overview")
def overview():
    with reader() as (c,t):
        counts=rows(c,"""SELECT o->>'classification' AS label,count(*) AS n FROM cma.tasks,
            LATERAL jsonb_array_elements(result->'obligations') o WHERE tenant_id=:t GROUP BY 1""",t=t)
        states=rows(c,"SELECT status,count(*) AS n FROM cma.tasks WHERE tenant_id=:t GROUP BY status",t=t)
        activity=rows(c,"""SELECT left(event->>'timestamp',10) AS day,count(*) AS n FROM cma.audit
            WHERE tenant_id=:t AND (event->>'timestamp')::date>=current_date-13 GROUP BY 1 ORDER BY 1""",t=t)
        pending=c.scalar(text("SELECT count(*) FROM cma.tasks WHERE tenant_id=:t AND result->'approval'->>'status'='PENDING'"),{"t":t})
        with ui_trace.lock:
            durations=[v["duration_ms"] for (tenant,_),v in ui_trace.runs.items() if tenant==t and "duration_ms" in v]
        received=c.scalar(text("SELECT coalesce(sum(jsonb_array_length(incoming->'payload'->'obligations')),0) FROM cma.tasks WHERE tenant_id=:t"),{"t":t})
        with ui_trace.lock:
            active=sum(v["running"] for (tenant,_),v in ui_trace.runs.items() if tenant==t)
        return dict(received=received,active=active,developer=local_demo(),tenant=t,counts=counts,states=states,activity=activity,pending=pending,
                    avg_ms=round(sum(durations)/len(durations)) if durations else None)


@router.get("/tasks")
def history(inbox:bool=False,q:str="",status:str="",classification:str="",approval:str="",since:date|None=None,
            page:int=Query(1,ge=1,le=100000),asc:bool=False):
    with reader() as (c,t):
        with ui_trace.lock:
            running=[task for (tenant,task),trace in ui_trace.runs.items() if tenant==t and trace["running"]]
        query=""" FROM (SELECT tasks.*,CASE WHEN task_id=ANY(CAST(:running AS text[])) THEN 'PROCESSING'
            WHEN status='RECEIVED' THEN 'QUEUED' ELSE status END AS visible_status FROM cma.tasks) x
            LEFT JOIN LATERAL (SELECT event->>'timestamp' AS stamp FROM cma.audit
            WHERE tenant_id=x.tenant_id AND event->>'task_id'=x.task_id ORDER BY seq DESC LIMIT 1) a ON true
            WHERE x.tenant_id=:t AND (NOT :inbox OR x.incoming IS NOT NULL) AND (x.task_id ILIKE :q OR x.workflow_id ILIKE :q)
            AND (:s='' OR x.visible_status=:s) AND (:cl='' OR EXISTS(SELECT 1 FROM jsonb_array_elements(x.result->'obligations') o WHERE o->>'classification'=:cl))
            AND (:ap='' OR x.result->'approval'->>'status'=:ap) AND (CAST(:since AS date) IS NULL OR stamp::date>=CAST(:since AS date))"""
        p=dict(t=t,inbox=inbox,running=running,q="%"+q[:160]+"%",s=status,cl=classification,ap=approval,since=since)
        total=c.scalar(text("SELECT count(*)"+query),p)
        fields="""SELECT x.task_id,x.workflow_id,x.visible_status AS status,x.review_reason,stamp,x.received_at,
            x.incoming->>'source_agent' AS source,x.incoming->'payload'->>'circular_id' AS circular,
            x.incoming->'ria_input'->'document'->>'regulator' AS regulator,
            x.incoming->'ria_input'->'document'->>'source_url' AS document_reference,
            x.incoming->'ria_input'->>'schema_version' AS schema_version,
            jsonb_array_length(x.incoming->'payload'->'obligations') AS obligation_count,
            jsonb_path_query_array(x.result,'$.obligations[*].classification') AS labels,
            x.result->'approval'->>'status' AS approval """
        return dict(total=total,items=rows(c,fields+query+" ORDER BY coalesce(stamp,x.received_at::text) "+("ASC" if asc else "DESC")+" NULLS LAST,x.task_id LIMIT 10 OFFSET :off",**p,off=(page-1)*10))


@router.get("/tasks/{task_id}")
def detail(task_id:str):
    with reader() as (c,t):
        r=rows(c,"SELECT task_id,workflow_id,status,result,review_reason,incoming,received_at, correlation_id = 'CONSOLE-' || task_id AS local_import FROM cma.tasks WHERE tenant_id=:t AND task_id=:id",t=t,id=task_id)
        if not r:
            raise HTTPException(404,"Task not found")
        record=r[0]
        related={}
        excerpts={}
        for ob in ((record["result"] or {}).get("obligations",[])
                   if (record["result"] or {}).get("schema_version") != "2.0-provisional" else []):
            source=ob["regulatory_source"]
            clauses=rows(c,"""SELECT document_version,clause_content FROM banking.clauses WHERE
                tenant_id=:t AND document_id=:doc AND clause_id=:cl""",
                t=t,doc=source["document_id"],cl=source["clause_id"])
            evidence=[]
            if len(clauses)==1:
                evidence.append(dict(source=source["document_id"],version=clauses[0]["document_version"],
                                     section=source["clause_id"],quote=clauses[0]["clause_content"]))
            for ref in ob["matched_policies"]:
                hit=rows(c,"""SELECT section_content FROM banking.sections WHERE tenant_id=:t AND
                    policy_id=:pid AND policy_version=:v AND policy_section_id=:s""",
                    t=t,pid=ref["policy_id"],v=ref["version"],s=ref["section"])
                if hit:
                    evidence.append(dict(source=ref["policy_id"],version=ref["version"],section=ref["section"],quote=hit[0]["section_content"]))
            excerpts[ob["obligation_id"]]=evidence
            ref=ob.get("existing_rule")
            if ref:
                rules=rows(c,"SELECT rule_dsl,checksum FROM banking.rules WHERE tenant_id=:t AND rule_id=:id AND rule_version=:v",
                           t=t,id=ref["rule_id"],v=ref["version"])
                from app.kb import checksum
                if rules and checksum(rules[0]["rule_dsl"])==rules[0]["checksum"]:
                    related[ob["obligation_id"]]=rules[0]["rule_dsl"]
        return dict(**record,related_rules=related,excerpts=excerpts)


@router.get("/audit")
def audit(page:int=Query(1,ge=1,le=100000)):
    with reader() as (c,t):
        return rows(c,"SELECT seq,event FROM cma.audit WHERE tenant_id=:t ORDER BY seq DESC LIMIT 20 OFFSET :off",t=t,off=(page-1)*20)


@router.get("/integrity")
def integrity():
    with reader() as (c,t):
        previous=GENESIS
        n=0
        for event,parent,digest in c.execute(text("SELECT event,parent,digest FROM cma.audit WHERE tenant_id=:t ORDER BY seq"),{"t":t}):
            if event["tenant_id"]!=t or parent!=previous or event_hash(Event(**event),parent)!=digest:
                return dict(valid=False,count=n)
            previous=digest
            n+=1
        return dict(valid=True,count=n)


@router.get("/status")
def health():
    with reader() as (c,t):
        vector=c.scalar(text("SELECT extversion FROM pg_extension WHERE extname='vector'"))
        return {"FastAPI":"Operational","PostgreSQL":"Operational","pgvector":vector or "Unavailable",
        "MiniLM":"Indexed" if c.scalar(text("SELECT EXISTS(SELECT 1 FROM banking.chunks WHERE tenant_id=:t)"),{"t":t}) else "Unavailable",
        "Gemini":"Configured" if os.getenv("GEMINI_MODEL") and os.getenv("GOOGLE_API_KEY") else "Unavailable",
        "LangGraph":"Installed" if find_spec("langgraph") else "Unavailable",
        "Secure messaging":"Configured" if all((ROOT/a/f).exists() for a in ("ORCHESTRATOR","CMA") for f in ("sign.private","exchange.public","exchange.private","sign.public")) else "Unavailable",
        "Orchestrator":"Local demo","REA":"Team integration unverified"}


@router.get("/inputs")
def inputs():
    samples={k:json.loads(Path(f"data/sample_inputs/verify_{k.lower()}.json").read_bytes()) for k in ("FULL","PARTIAL","NEW")}
    for label in ("Insufficient evidence","Unsupported requirement"):
        value=json.loads(json.dumps(samples["FULL"]))
        ob=value["payload"]["obligations"][0]
        if label=="Insufficient evidence":
            ob["source_evidence"]["quote"]+=" Missing text."
        else:
            ob["required_action"]="FLAG"
        samples[label]=value
    return {"schema":TASK.schema,
            "ria_schemas":{version:model.model_json_schema() for version,model in RIA_MODELS.items()},
            "samples":samples}


@router.get("/progress/{task_id}")
def progress(task_id:str):
    with reader() as (connection,tenant):
        record=connection.execute(text("""SELECT status,progress FROM cma.tasks
            WHERE tenant_id=:tenant AND task_id=:task"""),
            {"tenant":tenant,"task":task_id}).mappings().first()
        if record is None:
            return {"running":False,"events":[],"total":0}
        saved=record["progress"] or {}
        events=list(saved.get("events",[]))
        with ui_trace.lock:
            current=ui_trace.runs.get((tenant,task_id))
            running=bool(current and current["running"])
            active=next((dict(event) for event in reversed(current["events"])
                         if event["status"]=="running"),None) if running else None
        if active:
            events.append(active)
        def indices(node,condition=None):
            return {event["obligation_index"] for event in events
                    if event.get("node")==node and event.get("obligation_index")
                    and event.get("status")!="running"
                    and (condition is None or condition(event))}
        return {"running":running,"events":events,"total":saved.get("total",0),
                "received":saved.get("total",0),"normalized":len(indices("normalize_stage",lambda e:e.get("normalized") is True)),
                "normalization_failed":len(indices("normalize_stage",lambda e:e.get("normalized") is False)),
                "retrieved":len(indices("retrieve",lambda e:e.get("retrieval_status")!="UNAVAILABLE")),
                "comparison_eligible":len(indices("comparison_eligibility",lambda e:e.get("eligible") is True)),
                "compared":len(indices("compare_stage",lambda e:e.get("completed") is True)),
                "comparison_blocked":len(indices("comparison_eligibility",lambda e:e.get("eligible") is False)),
                "comparison_inconclusive":len(indices("classify",lambda e:e.get("classification")=="HUMAN_REVIEW" and
                                 e.get("obligation_index") in indices("compare_stage",lambda x:x.get("completed") is True))),
                "comparison_blockers":{reason:sum(reason in event.get("blockers",[])
                    for event in events if event.get("node") in ("comparison_eligibility","classify") and event.get("status")=="completed")
                    for reason in {reason for event in events if event.get("node") in ("comparison_eligibility","classify")
                                   for reason in event.get("blockers",[])}},
                "completed":len(indices("obligation_result")),
                "review":len(indices("obligation_result",lambda e:e["status"]=="review")),
                "failed":len(indices("obligation_result",lambda e:e["status"]=="failed")),
                "duration_ms":saved.get("duration_ms"),"persisted_status":record["status"],
                "current_stage":active["node"] if active else None,
                "current_obligation":active.get("obligation_index") if active else None}


def execute(task):
    with reader() as (_,t):
        try:
            if "job_id" in task and "obligations" in task:
                task=adapt(task,tenant=t,workflow=str(uuid4()),task_id=str(uuid4()))
            validate_task(json.dumps(task).encode(),t,task["workflow_id"])
        except ValidationError as exc:
            fields=[".".join(str(part) for part in item["loc"]) + ": " + item["msg"]
                    for item in exc.errors(include_input=False,include_url=False)[:3]]
            raise HTTPException(422,"RIA input invalid: " + "; ".join(fields)) from None
        except ValueError as exc:
            if str(exc).startswith("Unsupported RIA schema version:"):
                raise HTTPException(422,str(exc)) from None
            raise HTTPException(422,"RIA input invalid: " + str(exc)[:160]) from None
        except Exception:
            raise HTTPException(422,"Task schema, clause or tenant validation failed") from None
    body=dict(tenant_id=t,workflow_id=task["workflow_id"],task=task,correlation_id="CONSOLE-"+task["task_id"])
    if "ria_input" in task:
        from app.provenance import demo_assertion
        body["upstream_provenance"]=demo_assertion(task["ria_input"])
        configured = os.getenv('CMA_LOCAL_BANK_EVIDENCE_DATASET', '').strip()
        if configured:
            body['development_bank_scope'] = {'dataset_id': configured,
                                               'dataset_version': os.getenv(
                                                   'CMA_LOCAL_BANK_EVIDENCE_VERSION', '1.0')}
    wire=submit(envelope("ORCHESTRATOR",t,body))
    reply=envelope("ORCHESTRATOR",t,wire,opening=True,reserve=lambda *_:True)
    return dict(task_id=task["task_id"],status=reply.get("status","COMPLETED"))


@router.post("/tasks")
async def start(request:Request):
    if not local_demo():
        raise HTTPException(403,"Developer imports require loopback-demo mode")
    raw=bytearray()
    async for part in request.stream():
        if len(raw)+len(part)>65536:
            raise HTTPException(413,"Maximum task size is 64 KiB")
        raw.extend(part)
    try:
        task=json.loads(raw)
    except ValueError:
        raise HTTPException(422,"Invalid JSON") from None
    return await run_in_threadpool(execute,task)
