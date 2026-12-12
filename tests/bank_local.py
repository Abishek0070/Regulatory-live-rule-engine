"""A disposable local bank database for the P3 tests. This is a helper, not a test module.

Every database is created on the cluster named by PRISM_BANK_TEST_ADMIN_URL: a superuser login on a dedicated,
disposable local PostgreSQL cluster, never Supabase. It stands in for the bank project's migration
administrator.

Bank roles are cluster-wide, so LocalBank refuses a cluster that already has any of them, and drops every
role it created when it closes.

Connection override (D16): the bank connection guard, bank_repository.connection.verify_dsn, accepts only
the pinned Supabase host with verify-full TLS. LocalBank therefore replaces
bank_repository.connection.connection_settings, the one function that chooses a DSN, with DSNs for local
logins. Everything after DSN selection runs unchanged:
  * validate_identity and the CMA runtime pool;
  * migrate() and ingest();
  * CMA retrieval;
  * REA's bank_context().
verify_dsn itself stays covered by bank_repository/tests/test_bank.py.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import unittest
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row
import pytest

import bank_repository.connection as bank_connection
from bank_repository.generation import generate
from bank_repository.ingestion import ingest
from bank_repository.models import Dataset
from bank_repository.providers import Embeddings

ROOT = Path(__file__).resolve().parents[1]
BANK_DIR = ROOT / "bank_repository"
MIGRATIONS = [BANK_DIR / "migrations" / name for name in
              ("002_operational.sql", "003_derived_views.sql", "004_assurance_contract.sql")]
ENFORCEMENT = BANK_DIR / "migrations" / "005_enforcement.sql"  # P6: the Demo Bank's enforcement records
JOURNAL = BANK_DIR / "migrations" / "006_enforcement_journal.sql"  # P6 follow-up: enrollment and recovery journal
ADJUSTMENTS = BANK_DIR / "migrations" / "007_ledger_adjustments.sql"  # P7: labelled demo-reset adjustments
ACCESS = BANK_DIR / "migrations" / "008_operational_access.sql"  # least-privilege runtime and seeder grants
HISTORY = BANK_DIR / "migrations" / "010_historical_samples.sql"  # sealed synthetic historical samples (backtesting)
REGISTRY = BANK_DIR / "contract" / "control_registry.sql"
SEED = BANK_DIR / "seeds" / "operational_synthetic.sql"
REPORTED = ROOT / "tests" / "fixtures" / "bank_reported_controls.json"
ADMIN_URL = os.getenv("PRISM_BANK_TEST_ADMIN_URL")
PROJECT = "prismlocalbanktestaa"  # shaped like a Supabase project ref (20 lowercase letters); not a real one
BANK_ID = "meridian-demo"
GROUP_ROLES = ("synthetic_bank_reader", "synthetic_bank_ingestor", "synthetic_bank_operator",
               "bank_controls_admin", "bank_assurance_reader", "synthetic_bank_seeder", "bank_history_reader")
STUB_ROLES = ("anon", "authenticated")  # Supabase roles that migrations 001 and 004 revoke from
LOGINS = {"reader": "synthetic_bank_reader", "ingestor": "synthetic_bank_ingestor",
          "operator": "synthetic_bank_operator", "controls": "bank_controls_admin",
          "assurance": "bank_assurance_reader"}
LIBRARY_TABLES = ("bank.repository_identity", "bank.profiles", "bank.departments", "bank.systems",
                  "bank.documents", "bank.versions", "bank.clauses", "bank.clause_refs", "bank.embeddings",
                  "bank.clause_embeddings", "bank.rules", "bank.rule_clauses", "bank_evaluation.scenarios")

requires_bank_cluster = pytest.mark.skipif(
    not ADMIN_URL, reason="Requires PRISM_BANK_TEST_ADMIN_URL: a disposable local PostgreSQL cluster")


def record(key, value):
    """Append evidence for the P3 report to the JSON file named by PRISM_P3_EVIDENCE, if set."""
    path = os.getenv("PRISM_P3_EVIDENCE")
    if not path:
        return
    data = json.loads(Path(path).read_text()) if Path(path).exists() else {}
    data[key] = value
    Path(path).write_text(json.dumps(data, indent=1, sort_keys=True, default=str))


def control_dataset() -> Dataset:
    """The repository fixture (4 controls) plus the local stand-in for the 5 user-reported controls."""
    data = json.loads(generate(BANK_DIR / "demo.json").model_dump_json())
    for key, items in json.loads(REPORTED.read_text())["additions"].items():
        data[key].extend(items)
    return Dataset.model_validate(data)


def login_name(key):
    return f"p3_bank_{key}"


class LocalBank:
    def __init__(self):
        self.admin = conninfo_to_dict(ADMIN_URL)
        self.name = "prism_bank_p3_" + secrets.token_hex(4)
        self.passwords = {}
        with self._server() as conn:
            wanted = [*GROUP_ROLES, *STUB_ROLES, *(login_name(k) for k in LOGINS)]
            existing = sorted(r["rolname"] for r in conn.execute(
                "SELECT rolname FROM pg_roles WHERE rolname = ANY(%s)", (wanted,)))
            if existing:
                raise RuntimeError(f"The disposable bank cluster already has roles {existing}; use a clean cluster")
        try:
            with self._server() as conn:
                for role in STUB_ROLES:
                    conn.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
                conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(self.name)))
            with self.connect() as conn:
                conn.execute("CREATE SCHEMA extensions")  # present in every Supabase project; 001 installs pgvector there
        except BaseException:
            self.close()
            raise

    # Connections -----------------------------------------------------------------------------------------
    def _server(self):
        return psycopg.connect(make_conninfo(**{**self.admin, "dbname": "postgres"}), autocommit=True,
                               row_factory=dict_row)

    def dsn(self, login=None):
        if login is None:
            return make_conninfo(**{**self.admin, "dbname": self.name})
        return make_conninfo(**{**self.admin, "dbname": self.name, "user": login_name(login),
                                "password": self.passwords[login]})

    def connect(self, login=None, *, timezone=None):
        conn = psycopg.connect(self.dsn(login), autocommit=True, row_factory=dict_row)
        if timezone:
            conn.execute(sql.SQL("SET TIME ZONE {}").format(sql.Literal(timezone)))
        return conn

    def settings(self, setting):
        """Stand-in for bank_repository.connection.connection_settings (D16): local DSNs per setting."""
        login = {"BANK_MIGRATION_DATABASE_URL": None, "BANK_INGEST_DATABASE_URL": "ingestor",
                 "BANK_DATABASE_URL": "reader"}[setting]
        return self.dsn(login), PROJECT

    @contextmanager
    def patched(self):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(bank_connection, "connection_settings", self.settings)
            patch.setenv("BANK_PROJECT_REF", PROJECT)
            patch.setenv("BANK_EMBEDDING_ID", "local-hash-256-v1")
            for name in ("PGSERVICE", "PGHOSTADDR", "PGOPTIONS"):
                patch.delenv(name, raising=False)
            try:
                yield
            finally:
                bank_connection.close_runtime_pool()

    def create_logins(self, *keys):
        with self.connect() as conn:
            for key in keys:
                self.passwords[key] = secrets.token_urlsafe(18)
                conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} IN ROLE {}").format(
                    sql.Identifier(login_name(key)), sql.Literal(self.passwords[key]), sql.Identifier(LOGINS[key])))

    # Steps -----------------------------------------------------------------------------------------------
    def migrate_001(self):
        with self.patched():
            bank_connection.migrate()  # genuine: applies 001.sql and records the repository identity

    def ingest_controls(self):
        with self.patched():
            ingest(control_dataset(), Embeddings())  # genuine ingestion, as synthetic_bank_ingestor

    def apply(self, path, login=None):
        """Apply one SQL file in a single transaction, like psql -1 -v ON_ERROR_STOP=1."""
        with self.connect(login) as conn, conn.transaction():
            conn.execute(path.read_text(encoding="utf-8"))

    def snapshot(self):
        """Rows, privileges and constraints of every control-library table."""
        state = {}
        with self.connect() as conn:
            for table in LIBRARY_TABLES:
                row = conn.execute(sql.SQL(
                    "SELECT count(*) AS n, md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) AS h FROM {} t"
                ).format(sql.SQL(table))).fetchone()
                state[table] = (row["n"], row["h"])
            names = [t.split(".")[1] for t in LIBRARY_TABLES]
            state["table_privileges"] = [tuple(r.values()) for r in conn.execute("""
                SELECT grantee, table_schema, table_name, privilege_type FROM information_schema.table_privileges
                WHERE table_schema IN ('bank','bank_evaluation') AND table_name = ANY(%s) ORDER BY 1,2,3,4""", (names,))]
            state["column_privileges"] = [tuple(r.values()) for r in conn.execute("""
                SELECT grantee, table_schema, table_name, column_name, privilege_type FROM information_schema.column_privileges
                WHERE table_schema IN ('bank','bank_evaluation') AND table_name = ANY(%s) ORDER BY 1,2,3,4,5""", (names,))]
            state["constraints"] = [tuple(r.values()) for r in conn.execute("""
                SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) FROM pg_constraint
                WHERE conrelid::regclass::text = ANY(%s) ORDER BY 1,2""", (list(LIBRARY_TABLES),))]
        return state

    def discover(self, evidence=("rule:mobile-cap:v1", "rule:channel-cap:v1")):
        """Genuine REA bank_context(), connected as the runtime login holding synthetic_bank_reader."""
        from agents.rea_agent.intake import MappingInput
        from agents.rea_agent.runtime import bank_context
        mapping = MappingInput.model_validate({
            "workflow_id": uuid4(), "job_id": uuid4(), "artifact_id": uuid4(), "sha256": "0" * 64,
            "bank_id": BANK_ID, "obligations": [{
                "obligation_id": uuid4(), "statement": "Cap domestic mobile transfers.", "tag": "PARTIAL",
                "rationale": "Local discovery check", "gaps": [], "evidence": [{"id": e} for e in evidence]}]})
        with self.patched():
            return bank_context(mapping)

    def run_cma_live_tests(self):
        """The five tests in tests/test_cma_retrieval_live.py, unchanged, with the class-level skip lifted."""
        import tests.test_cma_retrieval_live as live

        class Local(live.SeparateProjectSmokeTest):
            pass
        Local.__unittest_skip__ = False
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(Local)
        result = unittest.TestResult()
        with self.patched():
            suite.run(result)
        return result

    def contract(self):
        with self.connect() as conn:
            return conn.execute("SELECT * FROM bank_assurance.field_contract ORDER BY operation, qualified_field").fetchall()

    def close(self):
        bank_connection.close_runtime_pool()
        with self._server() as conn:
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(self.name)))
            for role in [*(login_name(k) for k in LOGINS), *GROUP_ROLES, *STUB_ROLES]:
                conn.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))
