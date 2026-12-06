import os
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

app = FastAPI(title="PRISM Compliance Mapping Agent", version="0.1.0")
from app.ui import router as console_routes, login as console_login
from fastapi.middleware.cors import CORSMiddleware
app.add_middleware(CORSMiddleware,allow_origins=["http://127.0.0.1:5173","http://localhost:5173"],
                   allow_credentials=True,allow_methods=["GET","POST"],allow_headers=["Authorization","Content-Type"])
app.include_router(console_login)
app.include_router(console_routes)


@app.get("/health")
def health():
    return {"status": "alive", "agent": "CMA"}


@app.get("/ready")
def ready():
    if os.getenv("CMA_MODE")=="local-secure":
        from app.db import engine
        from app.local_keys import ROOT
        try:
            with engine().connect() as conn:
                configured=conn.exec_driver_sql("SELECT EXISTS(SELECT 1 FROM banking.chunks) AND has_table_privilege(session_user,'cma.tasks','INSERT')").scalar()
            if configured and (ROOT/"CMA"/"sign.private").is_file() and os.getenv("GEMINI_MODEL"):
                return {"status":"ready","profile":"local-secure"}
        except Exception:
            pass
    return JSONResponse(status_code=503, content={
        "status": "unavailable", "reason": "Mapping pipeline has not been initialized"
    })


@app.post("/api/v1/a2a/tasks")
def mapping_task(wire: dict):
    if os.getenv("CMA_MODE")!="local-secure":
        raise HTTPException(503,"Secure adapter unavailable")
    from app.lifecycle import submit
    return submit(wire)


@app.post("/api/v1/a2a/lookup")
def lookup(wire: dict):
    if os.getenv("CMA_MODE")!="local-secure":
        raise HTTPException(503,"Secure adapter unavailable")
    from app.lifecycle import authenticated
    from app.local_keys import envelope
    from app.db import engine
    from sqlalchemy import text
    db=engine()
    tenant,body=authenticated(db,wire)
    with db.connect() as conn:
        row=conn.execute(text("""SELECT task_id,workflow_id,status,result,review_reason FROM cma.tasks
            WHERE tenant_id=:t AND task_id=:id AND workflow_id=:w"""),
            dict(t=tenant,id=body.get("task_id"),w=body.get("workflow_id"))).mappings().first()
    if not row:
        raise HTTPException(404,"Task unavailable")
    return envelope("CMA",tenant,dict(tenant_id=tenant,**row))
