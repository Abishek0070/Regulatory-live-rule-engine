"""Provision the demo reader on a fresh local shared DB; preserve existing logins."""
import os
import secrets
from pathlib import Path
from dotenv import dotenv_values,set_key
from sqlalchemy.engine import URL,make_url
from sqlalchemy import text
from app.db import local_admin_engine,engine


def main():
    path=Path(".env")
    configured=dotenv_values(path).get("DATABASE_URL")
    if os.getenv("DATABASE_URL") and os.environ["DATABASE_URL"]!=configured:
        raise SystemExit("Resolve the conflicting process DATABASE_URL first")
    with local_admin_engine().begin() as conn:
        if conn.scalar(text("SELECT count(*) FROM pg_roles WHERE rolname='cma_bank001'")):
            if not configured or make_url(configured).username!="cma_bank001":
                raise SystemExit("Existing reader preserved. Configure its password in DATABASE_URL locally.")
            with engine().connect() as runtime:
                assert runtime.exec_driver_sql("SELECT tenant_id FROM banking.reader_scope WHERE login=session_user").scalar_one()=="BANK-001"
            return
        password=secrets.token_urlsafe(36)
        # URL-safe generated alphabet has no SQL quote characters.
        conn.exec_driver_sql("CREATE ROLE cma_bank001 LOGIN PASSWORD '"+password+"'")
        conn.exec_driver_sql("GRANT prism_shared_reader,prism_task_writer TO cma_bank001")
        conn.exec_driver_sql("INSERT INTO banking.reader_scope VALUES('cma_bank001','BANK-001')")
    url=URL.create("postgresql+psycopg",username="cma_bank001",password=password,
                   host="127.0.0.1",port=55432,database="prism_cma")
    set_key(str(path),"DATABASE_URL",url.render_as_string(hide_password=False))


if __name__=="__main__":
    main()
