"""Process-local timings for authenticated demo-console submissions."""
from collections import OrderedDict
from contextvars import ContextVar
from functools import wraps
from threading import Lock
from time import monotonic
from datetime import datetime, timezone
import json
from sqlalchemy import text

scope=ContextVar("console_task",default=None)
runs=OrderedDict()
lock=Lock()


def begin(key):
    with lock:
        if key in runs and runs[key]["running"]:
            return False
        if len(runs)>=256:
            expired=next((k for k,v in runs.items() if not v["running"]),None)
            if expired is None:
                return False
            del runs[expired]
        runs[key]={"running":True,"events":[],"started":monotonic()}
        return True


def persist(key, event):
    event={"at":datetime.now(timezone.utc).isoformat(),**event}
    from app.db import engine
    with engine().begin() as connection:
        connection.execute(text("""UPDATE cma.tasks SET progress=jsonb_set(
            coalesce(progress,'{}'::jsonb),'{events}',
            coalesce(progress->'events','[]'::jsonb) || CAST(:event AS jsonb),true)
            WHERE tenant_id=:tenant AND task_id=:task"""),
            {"tenant":key[0],"task":key[1],"event":json.dumps(event)})


def record_obligation(index, status):
    key=scope.get()
    if key is None:
        return
    event={"node":"obligation_result","obligation_index":index,"status":status}
    with lock:
        runs[key]["events"].append(event)
    persist(key,event)


def tracked(fn):
    @wraps(fn)
    def wrapped(*args,**kwargs):
        key=scope.get()
        if key is None:
            return fn(*args,**kwargs)
        start=monotonic()
        state=args[0] if args and isinstance(args[0],dict) else {}
        event={"node":fn.__name__,"status":"running",
               "obligation_index":state.get("obligation_index")}
        with lock:
            runs[key]["events"].append(event)
        try:
            value=fn(*args,**kwargs)
        except Exception:
            with lock:
                event.update(status="failed",ms=round((monotonic()-start)*1000))
            event["at"]=datetime.now(timezone.utc).isoformat()
            persist(key,event)
            raise
        with lock:
            event.update(status="completed",ms=round((monotonic()-start)*1000))
            if isinstance(value,dict):
                if fn.__name__=="normalize_stage":
                    event["normalized"]=value.get("normalized") is not None
                if fn.__name__=="retrieve":
                    event["retrieval_status"]=value.get("retrieval_status")
                if fn.__name__=="comparison_eligibility":
                    event["eligible"]=value.get("comparison_eligible",False)
                    event["blockers"]=value.get("comparison_blockers",[])
                if fn.__name__=="compare_stage":
                    event["attempted"]=value.get("comparison_attempted",False)
                    event["completed"]=value.get("comparison_completed",False)
                if fn.__name__=="classify":
                    event["classification"]=value.get("classification")
                    event["blockers"]=value.get("comparison_blockers",[])
        event["at"]=datetime.now(timezone.utc).isoformat()
        persist(key,event)
        return value
    return wrapped
