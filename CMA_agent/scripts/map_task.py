"""Run one synthetic mapping using the permanent tenant reader and seed manifest."""
import argparse
import json
from pathlib import Path

from sqlalchemy import text

from app.db import engine
from app.kb import checksum
from app.mapping import map_task
from scripts.seed import records


def run(path, workflow_id, correlation_id):
    raw = path.read_bytes()
    with engine().connect().execution_options(isolation_level="REPEATABLE READ") as conn:
        conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        tenant = conn.scalar(text("SELECT tenant_id FROM banking.reader_scope WHERE login=session_user"))
        if not tenant or conn.scalar(text("SELECT has_table_privilege(session_user,'banking.rules','UPDATE')")):
            raise PermissionError("A provisioned tenant reader is required")
        manifest = sorted([row["rule_id"],row["rule_version"],row["checksum"]]
                          for name,row in records(tenant) if name=="rules")
        return map_task(conn,raw,tenant=tenant,workflow_id=workflow_id,
                        correlation_id=correlation_id,inventory_digest=checksum(manifest))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("path",type=Path)
    parser.add_argument("--workflow-id",required=True)
    parser.add_argument("--correlation-id",required=True)
    args=parser.parse_args()
    print(run(args.path,args.workflow_id,args.correlation_id).model_dump_json(indent=2))
