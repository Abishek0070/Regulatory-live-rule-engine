"""Local operator viewer. Use a dedicated tenant-bound database login."""
import json
import streamlit as st
from sqlalchemy import text
from app.db import engine
from app.kb import search, hydrate_rule

st.set_page_config(page_title="PRISM | Shared repository",layout="wide")
st.title("PRISM · Shared banking repository")
try:
    database=engine()
    with database.connect() as conn:
        identity=conn.execute(text("""SELECT tenant_id FROM banking.reader_scope WHERE login=session_user
          AND NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname=session_user AND (rolsuper OR rolbypassrls))
          AND NOT has_table_privilege(session_user,'banking.rules','UPDATE')""")).scalar_one()
        st.caption(f"Connected · {identity}")
        panels=st.tabs(["Knowledge base","Rule history","Registries","Backtesting","Search","Tasks and reviews","Audit"])
        for panel,tables in zip(panels,[
                ("documents","clauses","policies","sections","controls"),("rules",),
                ("fields","operators","actions"),("datasets",)],strict=False):
            with panel:
                for table in tables:
                    st.subheader(table.replace("_"," ").title())
                    rows=conn.execute(text(f"SELECT * FROM banking.{table} WHERE tenant_id=:t LIMIT 150"),{"t":identity}).mappings().all()
                    st.dataframe([{key:json.dumps(value,ensure_ascii=False) if isinstance(value,(dict,list)) else value
                                   for key,value in row.items()} for row in rows])
        with panels[3]:
            st.metric("Transactions",conn.scalar(text("SELECT count(*) FROM banking.transactions WHERE tenant_id=:t"),{"t":identity}))
        with panels[4]:
            query=st.text_input("Search policy and rule evidence")
            kind=st.selectbox("Source",["rules","sections","clauses","documents"])
            if query and st.button("Search"):
                for hit in search(conn,identity,query,kind):
                    st.write(hit["content"])
                    if kind=="rules":
                        key=hit["source_key"]
                        st.json(hydrate_rule(conn,identity,key["rule_id"],key["rule_version"],hit["source_checksum"])["rule_dsl"])
        with panels[5]:
            from pathlib import Path
            from scripts.mock_handoff import submit_to_cma,approve
            import getpass
            upload=st.file_uploader("Upload synthetic mapping task",type="json")
            sample=st.selectbox("Sample task",sorted(Path("data/sample_inputs").glob("verify_*.json")),format_func=lambda p:p.stem)
            if st.button("Submit via mock Orchestrator"):
                task=json.loads(upload.getvalue() if upload else sample.read_bytes())
                if task.get("tenant_id")!=identity:
                    st.error("Task tenant differs from the authenticated reader")
                else:
                    st.session_state["hub_result"]=submit_to_cma(task)
            latest=st.session_state.get("hub_result",{})
            if latest.get("tenant_id")==identity:
                st.json(latest)
                if latest.get("message_type")=="CMA_RESULT" and st.button("Approve this report for mock REA"):
                    st.json(approve(latest,getpass.getuser()))
            tasks=conn.execute(text("SELECT task_id,status,review_reason,result FROM cma.tasks WHERE tenant_id=:t ORDER BY task_id"),{"t":identity}).mappings().all()
            from collections import Counter
            counts=Counter(item["classification"] for row in tasks if row["status"]=="COMPLETED"
                           for item in row["result"]["obligations"])
            for column,label in zip(st.columns(5),("FULL","PARTIAL","NEW","REVIEW","FAILED")):
                column.metric(label,counts[label] if label in ("FULL","PARTIAL","NEW") else sum(row["status"]==label for row in tasks))
            st.dataframe([{k:v for k,v in row.items() if k!="result"} for row in tasks])
            if tasks:
                selected=st.selectbox("Inspect task",tasks,format_func=lambda r:r["task_id"])
                st.json(selected["result"])
                st.download_button("Export JSON",json.dumps(selected["result"],indent=2),"cma-result.json")
        with panels[6]:
            st.dataframe([dict(r) for r in conn.execute(text("SELECT seq,event,digest,parent FROM cma.audit WHERE tenant_id=:t ORDER BY seq DESC LIMIT 100"),{"t":identity}).mappings()])
except Exception:
    st.error("Repository view unavailable. Verify the tenant reader connection, grants and index readiness.")
