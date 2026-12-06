"""Synchronous prototype lifecycle with atomic result, review and audit persistence."""
import json
from dataclasses import asdict
from datetime import datetime,timezone
from functools import lru_cache
from sqlalchemy import text
from jsonschema import ValidationError
from fastapi import HTTPException
from app.audit import Event,GENESIS,event_hash
from app.contracts import validate_task
from app.db import engine
from app.kb import checksum
from app.local_keys import envelope
from app.project import ReviewRequired
from app.mapping import map_task
from app.provider_retry import ProviderUnavailable
from scripts.seed import records
from app import ui_trace
from time import monotonic


@lru_cache(maxsize=2)
def manifest(tenant):
    return checksum(sorted([r["rule_id"],r["rule_version"],r["checksum"]]
                           for name,r in records(tenant) if name=="rules"))


def audit(conn,p,status,event_type="task_outcome"):
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:t,21))"),p)
    row=conn.execute(text("SELECT seq,digest FROM cma.audit WHERE tenant_id=:t ORDER BY seq DESC LIMIT 1"),p).first()
    seq,parent=(row[0]+1,row[1]) if row else (1,GENESIS)
    event=Event(datetime.now(timezone.utc).isoformat(),p["t"],p["w"],p["id"],"mapping",status,event_type)
    conn.execute(text("INSERT INTO cma.audit VALUES(:t,:seq,CAST(:event AS jsonb),:parent,:digest)"),
                 dict(**p,seq=seq,event=json.dumps(asdict(event)),parent=parent,digest=event_hash(event,parent)))


def authenticated(db,wire):
    with db.begin() as conn:
        tenant=conn.scalar(text("SELECT tenant_id FROM banking.reader_scope WHERE login=session_user"))
        if not tenant:
            raise HTTPException(503,"Reader scope unavailable")
        def reserve(sender,mid):
            return conn.scalar(text("""INSERT INTO cma.messages(tenant_id,message_id,sender) VALUES(:t,:id,:s)
                ON CONFLICT DO NOTHING RETURNING 1"""),dict(t=tenant,id=mid,s=sender))
        try:
            return tenant,envelope("CMA",tenant,wire,opening=True,reserve=reserve)
        except FileNotFoundError:
            raise HTTPException(503,"Trust configuration unavailable") from None
        except Exception:
            raise HTTPException(403,"Envelope rejected") from None


def submit(wire):
    db=engine()
    tenant,body=authenticated(db,wire)
    try:
        task=body["task"]
        upstream_provenance=body.get("upstream_provenance")
        development_bank_scope=body.get('development_bank_scope')
        if development_bank_scope is not None and (
                not isinstance(development_bank_scope, dict) or
                set(development_bank_scope) != {'dataset_id', 'dataset_version'} or
                any(not isinstance(value, str) or not value or len(value) > 80
                    for value in development_bank_scope.values())):
            raise ValueError('Invalid development bank scope')
        workflow=body["workflow_id"]
        corr=body["correlation_id"]
        if not isinstance(corr,str) or not corr:
            raise ValueError()
        raw=json.dumps(task,allow_nan=False).encode()
        validate_task(raw,tenant,workflow)
    except (ValueError,KeyError,TypeError,ValidationError,PermissionError):
        raise HTTPException(422,"Invalid mapping task") from None
    p=dict(t=tenant,id=task["task_id"],w=workflow,c=corr,h=checksum(body))
    with db.begin() as receipt:
        created=receipt.execute(text("""INSERT INTO cma.tasks(tenant_id,task_id,workflow_id,correlation_id,request_hash,status,received_at,incoming,progress)
            VALUES(:t,:id,:w,:c,:h,'RECEIVED',now(),CAST(:input AS jsonb),CAST(:progress AS jsonb)) ON CONFLICT DO NOTHING"""),
            {**p,"input":raw.decode(),"progress":json.dumps({"total":len(task["payload"]["obligations"]),
                "events":[],"upstream_provenance":upstream_provenance,
                "development_bank_scope":development_bank_scope})})
        if created.rowcount:
            audit(receipt,p,"RECEIVED","ria_received")
            audit(receipt,p,"VALIDATED","schema_validated")
            audit(receipt,p,"RECEIVED","task_created")
    with db.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:lock,11))"),dict(lock=tenant+"/"+p["id"]))
        old=conn.execute(text("SELECT request_hash,status,result,review_reason FROM cma.tasks WHERE tenant_id=:t AND task_id=:id"),p).first()
        if old and old.request_hash!=p["h"]:
            raise HTTPException(409,"Task identity conflict")
        if old and old.status not in ("FAILED","RECEIVED"):
            response=old.result or dict(tenant_id=tenant,status=old.status,reason=old.review_reason,task_id=p["id"])
        else:
            key=(tenant,p["id"])
            observed=ui_trace.begin(key)
            token=ui_trace.scope.set(key if observed else None)
            try:
                with db.connect().execution_options(isolation_level="REPEATABLE READ") as reader:
                    reader.exec_driver_sql("SET TRANSACTION READ ONLY")
                    result=map_task(reader,raw,tenant=tenant,workflow_id=workflow,
                        correlation_id=corr,inventory_digest=manifest(tenant),
                        upstream_provenance=upstream_provenance,
                        development_bank_scope=development_bank_scope)
                status = getattr(result, "status", "COMPLETED")
                reason = "One or more RIA obligations require human review" if status == "REVIEW" else None
                response = result.model_dump(mode="json")
            except ReviewRequired as exc:
                status,reason="REVIEW",str(exc)
                response=dict(tenant_id=tenant,task_id=p["id"],status=status,reason=reason)
                if exc.obligations is not None:
                    from app.ria_result import CMAReviewResult
                    response=CMAReviewResult(tenant_id=tenant,workflow_id=workflow,
                        task_id=p["id"],correlation_id=corr,
                        obligations=exc.obligations).model_dump(mode="json")
            except ProviderUnavailable as exc:
                status,reason="FAILED",str(exc)
                response=dict(tenant_id=tenant,task_id=p["id"],status=status,reason=reason)
            except Exception:
                status,reason="FAILED","Processing dependency or internal error"
                response=dict(tenant_id=tenant,task_id=p["id"],status=status,reason=reason)
            finally:
                ui_trace.scope.reset(token)
                if observed:
                    with ui_trace.lock:
                        trace=ui_trace.runs[key]
                        trace.update(running=False,duration_ms=round((monotonic()-trace["started"])*1000))
            duration=ui_trace.runs[key].get("duration_ms") if observed else None
            conn.execute(text("""UPDATE cma.tasks SET status=:status,result=CAST(:result AS jsonb),review_reason=:reason,
                progress=jsonb_set(coalesce(progress,'{}'::jsonb),'{duration_ms}',
                    coalesce(to_jsonb(CAST(:duration AS integer)),'null'::jsonb),true)
                WHERE tenant_id=:t AND task_id=:id"""),
                dict(**p,status=status,result=json.dumps(response),reason=reason,duration=duration))
            audit(conn,p,status,"human_review_required" if status=="REVIEW" else "mapping_completed")
    return envelope("CMA",tenant,response)
