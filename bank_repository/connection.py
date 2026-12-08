from contextlib import closing, contextmanager
from functools import partial
import os
import re
from pathlib import Path
from threading import Lock

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

RIA_PROJECT = "wwhtxquhlxytezigomgd"


def verify_dsn(dsn: str, project: str, *, allow_pooler=False) -> None:
    if not re.fullmatch(r"[a-z]{20}", project) or project == RIA_PROJECT:
        raise ValueError("A separate Supabase project reference is required")
    options = conninfo_to_dict(dsn)
    allowed = {"host", "port", "user", "password", "dbname", "sslmode", "sslrootcert"}
    host = options.get("host", "")
    direct = host == f"db.{project}.supabase.co"
    pooled = (allow_pooler
              and re.fullmatch(r"aws-[0-9]+-[a-z]+-[a-z]+-[0-9]+\.pooler\.supabase\.com", host)
              and options.get("port") == "5432"
              and options.get("user", "").endswith("." + project))
    if options.keys() - allowed or not (direct or pooled):
        raise ValueError("Use the pinned bank project endpoint")
    if options.get("sslmode") != "verify-full" or not options.get("sslrootcert"):
        raise ValueError("Bank connections require TLS hostname verification")
    if not all(options.get(k) for k in ("user", "password", "dbname", "port")):
        raise ValueError("Provide explicit database, user, password and port")


def connection_settings(setting):
    if os.getenv("PGSERVICE") or os.getenv("PGHOSTADDR") or os.getenv("PGOPTIONS"):
        raise ValueError("Clear libpq service, address and options overrides before connecting")
    project = os.environ["BANK_PROJECT_REF"]
    dsn = os.environ[setting]
    verify_dsn(dsn, project, allow_pooler=setting == "BANK_DATABASE_URL")
    return dsn, project


def validate_identity(conn, project, *, bootstrap=False):
    check = conn.execute("""
        SELECT to_regnamespace('regulatory') IS NOT NULL AS agent,
               to_regnamespace('bank') IS NOT NULL AS installed
    """).fetchone()
    if check["agent"]:
        raise ValueError("Agent database rejected")
    if not bootstrap or check["installed"]:
        rows = conn.execute("SELECT project_ref FROM bank.repository_identity").fetchall()
        if rows != [{"project_ref": project}]:
            raise ValueError("Bank repository identity mismatch")


def configure_runtime_connection(conn, project):
    validate_identity(conn, project)
    conn.commit()


_runtime_pool = None
_pool_lock = Lock()


def start_runtime_pool():
    global _runtime_pool
    with _pool_lock:
        if _runtime_pool is not None:
            return
        dsn, project = connection_settings("BANK_DATABASE_URL")
        minimum = int(os.getenv("BANK_POOL_MIN_SIZE", "1"))
        maximum = int(os.getenv("BANK_POOL_MAX_SIZE", "4"))
        if not 0 <= minimum <= maximum or maximum < 1:
            raise ValueError("Bank pool requires 0 <= minimum <= maximum and maximum >= 1")
        pool = ConnectionPool(
            dsn, open=False, min_size=minimum, max_size=maximum, timeout=15,
            kwargs={"row_factory": dict_row, "connect_timeout": 8},
            configure=partial(configure_runtime_connection, project=project),
            name="cma-bank",
        )
        try:
            pool.open(wait=True, timeout=30)
        except BaseException:
            pool.close()
            raise
        _runtime_pool = pool


def close_runtime_pool():
    global _runtime_pool
    with _pool_lock:
        pool, _runtime_pool = _runtime_pool, None
        if pool is not None:
            pool.close()


@contextmanager
def connect(setting="BANK_DATABASE_URL", *, bootstrap=False):
    pool = _runtime_pool
    if setting == "BANK_DATABASE_URL" and not bootstrap and pool is not None:
        with pool.connection() as conn:
            yield conn
        return
    dsn, project = connection_settings(setting)
    conn = psycopg.connect(dsn, row_factory=dict_row, connect_timeout=8)
    with closing(conn):
        validate_identity(conn, project, bootstrap=bootstrap)
        with conn:
            yield conn


def migrate():
    with connect("BANK_MIGRATION_DATABASE_URL", bootstrap=True) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(68240912)")
        if conn.execute("SELECT to_regnamespace('bank') AS bank").fetchone()["bank"]:
            return
        conn.execute(Path(__file__).with_name("migrations").joinpath("001.sql").read_text(encoding="utf-8-sig"))
        conn.execute("INSERT INTO bank.repository_identity VALUES (%s)", (os.environ["BANK_PROJECT_REF"],))
