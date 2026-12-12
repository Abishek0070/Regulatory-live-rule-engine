"""Local event transport for the loopback workflow workspace."""
from contextvars import ContextVar
from pathlib import Path
from contextlib import closing
import logging
import os
import sqlite3
from logging_and_traceability.logger import write
from logging_and_traceability.tracer import trace_id

workflow_id = ContextVar("workflow_id", default=None)


def connect():
    path = os.getenv("WORKFLOW_EVENT_DB") or Path(__file__).resolve().parent / ".venv/workflow-events.sqlite"
    conn = sqlite3.connect(path, timeout=3)
    conn.execute("""CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY, workflow TEXT NOT NULL, agent TEXT NOT NULL,
        stage TEXT NOT NULL, detail TEXT, at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("CREATE INDEX IF NOT EXISTS events_workflow ON events(workflow,id)")
    return conn


def emit(agent, stage, detail=None, key=None):
    key = key or workflow_id.get()
    if key is None:
        return
    try:
        with closing(connect()) as conn, conn:
            conn.execute("INSERT INTO events(workflow,agent,stage,detail) VALUES (?,?,?,?)",
                         (str(key), agent, stage, detail))
    except sqlite3.Error:
        logging.getLogger(__name__).warning("Workflow event could not be recorded")
    if not (isinstance(detail, str) and detail.startswith('{"format":"prism.trace.v1"')):
        write("WARNING" if "retry" in stage else "ERROR" if stage == "failed" else "INFO",
              agent, stage, workflow_id=key, correlation_id=trace_id(key))


def events(key, after=0):
    with closing(connect()) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute("""
            SELECT id,agent,stage,detail,at FROM events WHERE workflow=? AND id>? ORDER BY id LIMIT 250
        """, (str(key), after))]
