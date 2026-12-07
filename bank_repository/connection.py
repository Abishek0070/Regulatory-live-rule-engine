import os
import re
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

RIA_PROJECT = "wwhtxquhlxytezigomgd"


def verify_dsn(dsn: str, project: str, *, allow_pooler=False) -> None:
    if not re.fullmatch(r"[a-z]{20}", project) or project == RIA_PROJECT:
        raise ValueError("A separate Supabase project reference is required")
    options = conninfo_to_dict(dsn)
    # Rebuild the connection from explicit verified parameters after validation.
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


def connect(setting="BANK_DATABASE_URL", *, bootstrap=False):
    if os.getenv("PGSERVICE") or os.getenv("PGHOSTADDR") or os.getenv("PGOPTIONS"):
        raise ValueError("Clear libpq service, address and options overrides before connecting")
    project = os.environ["BANK_PROJECT_REF"]
    dsn = os.environ[setting]
    verify_dsn(dsn, project, allow_pooler=setting == "BANK_DATABASE_URL")
    conn = psycopg.connect(dsn, row_factory=dict_row, connect_timeout=8)
    try:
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
        return conn
    except BaseException:
        conn.close()
        raise


def migrate():
    with connect("BANK_MIGRATION_DATABASE_URL", bootstrap=True) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(68240912)")
        if conn.execute("SELECT to_regnamespace('bank') AS bank").fetchone()["bank"]:
            return
        conn.execute(Path(__file__).with_name("migrations").joinpath("001.sql").read_text(encoding="utf-8-sig"))
        conn.execute("INSERT INTO bank.repository_identity VALUES (%s)", (os.environ["BANK_PROJECT_REF"],))
