"""deploy/bank/provision_pooler.py: Session Pooler provisioning of Prism-DemoBank only, through the existing
bank_repository guard. No network: connections are faked; the guard, migrate() and ingest() are the real ones."""
import importlib.util
from contextlib import contextmanager
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("provision_pooler", ROOT / "deploy/bank/provision_pooler.py")
pp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pp)

from bank_repository import connection as bank_connection, ingestion  # noqa: E402

REF = pp.PROJECT
POOLER = "aws-1-ap-southeast-1.pooler.supabase.com"


@pytest.fixture
def ca(tmp_path):
    path = tmp_path / "supabase-ca.crt"
    path.write_text("test CA")
    return str(path)


def url(user=f"postgres.{REF}", host=POOLER, port=5432, sslmode="verify-full", extra=""):
    return f"postgresql://{user}:secret-pw@{host}:{port}/postgres?sslmode={sslmode}{extra}"


def values(ca, **overrides):
    return {"PRISM_NEW_BANK_ADMIN_URL": url(), "PRISM_NEW_BANK_INGEST_URL": url(user=f"bank_ingest.{REF}"),
            "PRISM_NEW_BANK_SSLROOTCERT": ca, **overrides}


def test_the_pinned_session_pooler_target_passes_the_existing_guard(ca):
    dsn = pp.dsn_for("PRISM_NEW_BANK_ADMIN_URL", values(ca))
    assert "sslrootcert" in dsn and "verify-full" in dsn


@pytest.mark.parametrize("change,message", [
    ({"PRISM_NEW_BANK_ADMIN_URL": url(user="postgres.abcdefghijklmnopqrst")}, "pinned bank project endpoint"),
    ({"PRISM_NEW_BANK_ADMIN_URL": url(port=6543)}, "pinned bank project endpoint"),  # transaction pooler
    ({"PRISM_NEW_BANK_ADMIN_URL": url(host="evil.example.com")}, "pinned bank project endpoint"),
    ({"PRISM_NEW_BANK_ADMIN_URL": url(sslmode="require")}, "TLS hostname verification"),
    ({"PRISM_NEW_BANK_ADMIN_URL": url(extra="&options=-c%20search_path%3Dx")}, "pinned bank project endpoint"),
    ({"PRISM_NEW_BANK_ADMIN_URL": url(host="aws-0-us-east-1.pooler.supabase.com")}, "ap-southeast-1 pooler"),
    ({"PRISM_NEW_BANK_SSLROOTCERT": "/nonexistent/ca.crt"}, "CA certificate file does not exist"),
    ({"PRISM_NEW_BANK_PROJECT_REF": "abcdefghijklmnopqrst"}, "must name Prism-DemoBank"),
])
def test_any_other_target_or_weaker_tls_is_refused(ca, change, message):
    with pytest.raises(pp.Refused, match=message):
        pp.dsn_for("PRISM_NEW_BANK_ADMIN_URL", values(ca, **change))


def test_the_prism_project_and_other_settings_are_refused(ca):
    prism = bank_connection.RIA_PROJECT
    with pytest.raises(pp.Refused, match="Prism-DemoBank"):
        pp.dsn_for("PRISM_NEW_BANK_ADMIN_URL", values(ca, PRISM_NEW_BANK_PROJECT_REF=prism))
    with pytest.raises(pp.Refused, match="not a provisioning setting"):
        pp.dsn_for("BANK_DATABASE_URL", values(ca))


def test_only_prism_new_bank_settings_are_read(monkeypatch):
    monkeypatch.setenv("BANK_MIGRATION_DATABASE_URL", "postgresql://other")
    monkeypatch.setenv("PRISM_NEW_BANK_ADMIN_URL", "<placeholder: x>")
    read = pp.settings()
    assert not any(k.startswith("BANK_") for k in read) and "PRISM_NEW_BANK_ADMIN_URL" not in read


class FakeConn:
    """Answers the identity and TLS queries; records every statement."""
    def __init__(self, state):
        self.state, self.statements = state, []
        self.pgconn = type("PGconn", (), {"ssl_in_use": state.get("client_ssl", True)})()

    def execute(self, query, params=None):
        self.statements.append(query)
        state = self.state
        text = " ".join(query.split())
        if "pg_stat_ssl" in text:
            return Rows([{"ssl": state["ssl"]}])
        if "to_regnamespace('regulatory')" in text:
            return Rows([{"agent": state["regulatory"], "installed": state["installed"]}])
        if "FROM bank.repository_identity" in text:
            return Rows([{"project_ref": r} for r in state["identity"]])
        if "to_regnamespace('bank') AS bank" in text:
            return Rows([{"bank": state["installed"]}])
        if text.startswith("INSERT INTO bank.repository_identity"):
            state["identity"].append(params[0]); state["installed"] = True
        return Rows([])

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Rows:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


def fake_db(monkeypatch, **state):
    state = {"ssl": True, "regulatory": False, "installed": False, "identity": [], **state}
    conns = []

    def connect(dsn, **kwargs):
        conns.append(FakeConn(state)); conns[-1].dsn = dsn
        return conns[-1]
    monkeypatch.setattr(pp.psycopg, "connect", connect)
    return state, conns


def test_migrate_runs_the_unchanged_migration_and_then_verifies_the_recorded_identity(monkeypatch, ca):
    state, conns = fake_db(monkeypatch)
    before = (bank_connection.connect, ingestion.connect)
    monkeypatch.setattr(pp, "settings", lambda: values(ca))
    assert pp.main(["migrate-001", "--confirm-project", REF]) == 0
    assert state["identity"] == [REF]
    assert any("CREATE SCHEMA bank;" in s for s in conns[0].statements)  # the exact 001.sql
    assert any("FROM bank.repository_identity" in s for s in conns[1].statements)  # verified after 001
    assert all("sslmode=verify-full" in c.dsn for c in conns)
    assert (bank_connection.connect, ingestion.connect) == before  # restored afterwards


def test_writes_need_the_typed_project_and_a_bank_or_prism_database_is_refused(monkeypatch, ca, capsys):
    monkeypatch.setattr(pp, "settings", lambda: values(ca))
    fake_db(monkeypatch)
    assert pp.main(["migrate-001"]) == 2 and "confirm-project" in capsys.readouterr().err
    fake_db(monkeypatch, regulatory=True)  # the PRISM agent database
    assert pp.main(["migrate-001", "--confirm-project", REF]) == 2
    assert "Agent database rejected" in capsys.readouterr().err
    import bank_repository.providers as providers
    monkeypatch.setattr(providers, "Embeddings", lambda: None)
    state, _ = fake_db(monkeypatch, installed=True, identity=["abcdefghijklmnopqrst"])  # another bank's repository
    assert pp.main(["ingest-controls", "--confirm-project", REF]) == 2
    assert "identity mismatch" in capsys.readouterr().err
    fake_db(monkeypatch, client_ssl=False)
    assert pp.main(["migrate-001", "--confirm-project", REF]) == 2 and "TLS could not be verified" in capsys.readouterr().err


def test_errors_never_print_credentials(monkeypatch, ca, capsys):
    monkeypatch.setattr(pp, "settings", lambda: values(ca))

    def refuse(dsn, **kwargs):
        raise pp.psycopg.OperationalError(f"connection to {dsn} failed")
    monkeypatch.setattr(pp.psycopg, "connect", refuse)
    assert pp.main(["check"]) == 2
    err = capsys.readouterr().err
    assert "secret-pw" not in err and "postgres." not in err and "details withheld" in err


def test_the_control_dataset_keeps_nine_rules_and_labels_the_placeholders():
    dataset, placeholders = pp.control_dataset()
    assert len(dataset.rules) == 9 and len(placeholders) == 9
    assert all(any(w in p for w in ("system", "document", "clause")) for p in placeholders)


def test_tls_that_libpq_does_not_report_in_use_fails_closed(monkeypatch, ca, capsys):
    monkeypatch.setattr(pp, "settings", lambda: values(ca))
    fake_db(monkeypatch, client_ssl=False)
    assert pp.main(["migrate-001", "--confirm-project", REF]) == 2
    assert "TLS could not be verified" in capsys.readouterr().err
    fake_db(monkeypatch, client_ssl=False)
    assert pp.main(["check"]) == 2 and "TLS could not be verified" in capsys.readouterr().err


def test_only_whitelisted_pack_files_and_matching_variables_are_run(ca):
    v = values(ca)
    for path in ("bank_repository/migrations/001.sql", "../.env", "deploy/prism/90_verify.sql", "tests/bank_local.py"):
        with pytest.raises(pp.Refused, match="not a provisioning file"):
            pp.run_sql(v, path)
    with pytest.raises(pp.Refused, match="needs variables"):
        pp.run_sql(v, "deploy/bank/30_memberships.sql", {"runtime_login": "x"})
    assert pp.FILES["bank_repository/contract/control_registry.sql"] == "bank_controls"
    assert pp.FILES["bank_repository/seeds/operational_synthetic.sql"] == "demo_bank_teammate"


def test_every_login_is_a_distinct_project_scoped_pooler_login_setting():
    settings = [s for s, _ in pp.LOGINS.values()]
    assert len(set(settings)) == len(pp.LOGINS) and all(s.startswith("PRISM_NEW_BANK_") for s in settings)
    assert "BANK_DATABASE_URL" not in pp.CONNECTABLE


def test_read_and_verify_tools_never_need_the_administrator_login():
    """Administrator credentials are for provisioning only: smoke, population and history verification use restricted logins."""
    import inspect
    root = Path(__file__).resolve().parents[1]
    for name in ("smoke_runtime.py", "expand_population.py"):
        source = (root / "deploy" / "bank" / name).read_text()
        assert "ADMIN_URL" not in source and 'login_dsn("admin"' not in source, name
    verify = inspect.getsource(pp.verify_history)
    assert "ADMIN_URL" not in verify and '"admin"' not in verify
    assert 'role="admin"' in inspect.getsource(pp.fingerprint)  # provisioning keeps the administrator default
