"""Reset BANK-001 CMA runtime records for a fresh loopback demonstration."""
import argparse
import os
import socket

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.db import local_admin_engine


RUNTIME_TABLES = ("tasks", "messages", "audit")
KNOWLEDGE_TABLES = (
    "bank_profiles", "documents", "clauses", "policies", "policy_versions",
    "sections", "controls", "rules", "obligations", "chunks", "fields",
    "operators", "actions", "transactions",
)
TENANT = "BANK-001"


def local_configuration():
    load_dotenv()
    url = make_url(os.environ["DATABASE_URL"])
    if (url.host, url.port, url.database) != ("127.0.0.1", 55432, "prism_cma"):
        raise RuntimeError("Reset requires the known loopback prism_cma database")
    if not os.environ.get("POSTGRES_PASSWORD"):
        raise RuntimeError("Local administrator password is not configured")


def backend_stopped():
    with socket.socket() as probe:
        probe.settimeout(0.3)
        if probe.connect_ex(("127.0.0.1", 8002)) == 0:
            raise RuntimeError("Stop the local FastAPI backend before resetting demo state")


def counts(connection, schema, names):
    return {name: connection.scalar(text(f"SELECT count(*) FROM {schema}.{name} WHERE tenant_id=:tenant"),
                                     {"tenant": TENANT}) for name in names}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Clear the BANK-001 runtime rows")
    args = parser.parse_args()
    local_configuration()
    if args.apply:
        backend_stopped()

    database = local_admin_engine()
    try:
        with database.begin() as connection:
            if connection.scalar(text("SELECT current_database()")) != "prism_cma":
                raise RuntimeError("Unexpected database")
            present = set(connection.execute(text("""SELECT table_name FROM information_schema.tables
                WHERE table_schema='cma'""")).scalars())
            if present != set(RUNTIME_TABLES):
                raise RuntimeError("CMA runtime table inventory changed; review reset scope")
            before = counts(connection, "cma", RUNTIME_TABLES)
            knowledge = counts(connection, "banking", KNOWLEDGE_TABLES)
            print("Runtime BANK-001 rows before reset", before)
            print("Knowledge BANK-001 rows preserved", knowledge)
            if args.apply:
                connection.execute(text("LOCK TABLE cma.tasks,cma.messages,cma.audit IN ACCESS EXCLUSIVE MODE NOWAIT"))
                removed = {name: connection.execute(text(f"DELETE FROM cma.{name} WHERE tenant_id=:tenant"),
                                                    {"tenant": TENANT}).rowcount
                           for name in RUNTIME_TABLES}
                after = counts(connection, "cma", RUNTIME_TABLES)
                if any(after.values()) or counts(connection, "banking", KNOWLEDGE_TABLES) != knowledge:
                    raise RuntimeError("Reset verification failed; transaction rolled back")
                print("Runtime BANK-001 rows removed", removed)
                print("Runtime BANK-001 rows after reset", after)
            else:
                print("Dry run only. Stop FastAPI and pass --apply to reset")
    finally:
        database.dispose()


if __name__ == "__main__":
    main()
