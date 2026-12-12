"""Provision the synthetic Demo Bank project (Prism-DemoBank) through the Supabase Session Pooler.

Direct database hosts are not reachable from the operator's Mac (no IPv4 add-on), and bank_repository's
migration and ingestion entry points accept only the direct host. This utility reuses them unchanged:
`bank_repository.connection.migrate()` and `bank_repository.ingestion.ingest()` run exactly as written, on
connections opened only after the existing guard passes:

  * `verify_dsn(dsn, project, allow_pooler=True)`: the guard's own pooler mode (pooler host pattern,
    session port 5432, user `<role>.<project ref>`, sslmode=verify-full with a CA file, PRISM ref refused);
  * plus, here: the project ref must be exactly PROJECT and the pooler must be in REGION;
  * `validate_identity`: before 001 (bootstrap) the database must hold no PRISM `regulatory` schema; after
    001 every connection must find bank.repository_identity = [PROJECT].

Only the PRISM_NEW_BANK_* settings are read (from the environment or .env); the existing BANK_* settings,
which name another project, are never used. Credentials are never printed.

  python deploy/bank/provision_pooler.py check            # read-only: TLS, target, schemas, roles, privileges
  python deploy/bank/provision_pooler.py migrate-001      # administrator login (writes: needs approval)
  python deploy/bank/provision_pooler.py ingest-controls  # restricted ingestor login (writes: needs approval)
"""
import argparse
import json
import os
import sys
from contextlib import closing, contextmanager
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from bank_repository import connection as bank_connection, ingestion  # noqa: E402
from bank_repository.connection import validate_identity, verify_dsn  # noqa: E402

PROJECT = "eyvdemzaiaqxlanjmmas"  # Prism-DemoBank; the only project this utility provisions
REGION = "ap-southeast-1"         # Singapore
# bank_repository's setting names -> this project's settings (anything else is refused)
SETTINGS = {"BANK_MIGRATION_DATABASE_URL": "PRISM_NEW_BANK_ADMIN_URL",
            "BANK_INGEST_DATABASE_URL": "PRISM_NEW_BANK_INGEST_URL"}
# Restricted logins, one per component: database role -> (setting, group role it joins at creation).
# Other memberships come from deploy/bank/30_memberships.sql (the teammate, runtime, controls and ARA logins).
LOGINS = {"demo_bank_teammate": ("PRISM_NEW_BANK_TEAMMATE_URL", "synthetic_bank_ingestor"),
          "bank_ingest": ("PRISM_NEW_BANK_INGEST_URL", "synthetic_bank_ingestor"),
          "bank_cma_rea": ("PRISM_NEW_BANK_READER_URL", "synthetic_bank_reader"),
          "bank_runtime": ("PRISM_NEW_BANK_RUNTIME_URL", None),
          "bank_controls": ("PRISM_NEW_BANK_CONTROLS_URL", None),
          "bank_ara": ("PRISM_NEW_BANK_ARA_URL", None)}
CONNECTABLE = {"PRISM_NEW_BANK_ADMIN_URL", *(s for s, _ in LOGINS.values())}
# The only SQL this utility will run, and as whom (admin = the administrator; otherwise a LOGINS role).
FILES = {"deploy/bank/00_preflight.sql": "admin", "deploy/bank/90_verify.sql": "admin",
         "deploy/bank/30_memberships.sql": "admin",
         **{f"bank_repository/migrations/{n}.sql": "admin" for n in (
             "002_operational", "003_derived_views", "004_assurance_contract", "005_enforcement",
             "006_enforcement_journal", "007_ledger_adjustments", "008_operational_access", "009_library_provenance",
             "010_historical_samples")},
         "deploy/bank/31_history_access.sql": "admin",
         "bank_repository/contract/control_registry.sql": "bank_controls",
         "bank_repository/seeds/operational_synthetic.sql": "demo_bank_teammate"}
DATASET = ROOT / "bank_repository" / "demo.json"
REPORTED = ROOT / "tests" / "fixtures" / "bank_reported_controls.json"


class Refused(ValueError):
    pass


def settings(env=None):
    """PRISM_NEW_BANK_* values from the process environment, else .env. No other setting is read."""
    values = dict(env) if env is not None else {}
    if env is None:
        try:
            from dotenv import dotenv_values
            values = {k: v for k, v in dotenv_values(ROOT / ".env").items() if k.startswith("PRISM_NEW_BANK_")}
        except ImportError:
            pass
        values.update({k: v for k, v in os.environ.items() if k.startswith("PRISM_NEW_BANK_")})
    return {k: v for k, v in values.items() if v and not v.startswith("<placeholder")}


def project(values):
    ref = values.get("PRISM_NEW_BANK_PROJECT_REF", PROJECT)
    if ref != PROJECT:
        raise Refused("PRISM_NEW_BANK_PROJECT_REF must name Prism-DemoBank")
    return ref


def dsn_for(name, values):
    """The connection string for one PRISM_NEW_BANK_* setting, after every check (CA file added if separate)."""
    if name not in CONNECTABLE:
        raise Refused(f"{name} is not a provisioning setting")
    raw = values.get(name)
    if not raw:
        raise Refused(f"{name} is not set")
    options = conninfo_to_dict(raw)
    if not options.get("sslrootcert") and values.get("PRISM_NEW_BANK_SSLROOTCERT"):
        options["sslrootcert"] = values["PRISM_NEW_BANK_SSLROOTCERT"]
    dsn = make_conninfo(**options)
    ref = project(values)
    try:
        verify_dsn(dsn, ref, allow_pooler=True)  # the existing guard, unchanged
    except ValueError as exc:
        raise Refused(str(exc)) from None
    host = options.get("host", "")
    if host != f"db.{ref}.supabase.co" and f"-{REGION}." not in host:
        raise Refused(f"The pooler must be the project's {REGION} pooler")
    if not Path(options["sslrootcert"]).is_file():
        raise Refused("The CA certificate file does not exist")
    return dsn


@contextmanager
def pooler_connect(values):
    """Replacement for bank_repository.connection.connect with the same checks, through the pooler."""
    @contextmanager
    def connect(setting="BANK_DATABASE_URL", *, bootstrap=False):
        if setting not in SETTINGS:
            raise Refused(f"{setting} is not used for provisioning")
        dsn = dsn_for(SETTINGS[setting], values)
        conn = psycopg.connect(dsn, row_factory=dict_row, connect_timeout=8)
        with closing(conn):
            ssl_in_use(conn)
            validate_identity(conn, PROJECT, bootstrap=bootstrap)
            with conn:
                yield conn

    saved = (bank_connection.connect, ingestion.connect, os.environ.get("BANK_PROJECT_REF"))
    bank_connection.connect = ingestion.connect = connect
    os.environ["BANK_PROJECT_REF"] = PROJECT  # what migrate() records as the repository identity
    try:
        yield connect
    finally:
        bank_connection.connect, ingestion.connect = saved[:2]
        if saved[2] is None:
            os.environ.pop("BANK_PROJECT_REF", None)
        else:
            os.environ["BANK_PROJECT_REF"] = saved[2]


def ssl_in_use(conn):
    """Fail closed: the client's libpq must report TLS in use (Psycopg 3: pgconn.ssl_in_use), and Certificate and host name were already verified by sslmode=verify-full."""
    # pg_stat_ssl is not used here: behind the Session Pooler (Supavisor) it describes the pooler's own hop
    # to Postgres inside Supabase, not this client's connection, which is the one verify-full protects.
    if getattr(conn.pgconn, "ssl_in_use", False) is not True:
        raise Refused("TLS could not be verified on this connection")


def login_dsn(role, values):
    """The pooler connection string for one provisioned login (user `<role>.<project ref>`)."""
    return dsn_for("PRISM_NEW_BANK_ADMIN_URL" if role == "admin" else LOGINS[role][0], values)


def open_verified(dsn, *, autocommit=False):
    conn = psycopg.connect(dsn, row_factory=dict_row, connect_timeout=8, autocommit=autocommit)
    try:
        ssl_in_use(conn)
        return conn
    except BaseException:
        conn.close()
        raise


def create_logins(values, env_path=None):
    """Create the restricted logins (never a password reset: an existing login stops the run) and write only
    their PRISM_NEW_BANK_* connection settings into .env, replacing the placeholders. Nothing is printed."""
    import secrets
    from urllib.parse import quote
    from psycopg import sql
    env_path = env_path or ROOT / ".env"
    admin = conninfo_to_dict(dsn_for("PRISM_NEW_BANK_ADMIN_URL", values))
    created, lines = {}, env_path.read_text().splitlines()
    # autocommit: conn.transaction() below is then a real transaction that commits (all six logins, or none)
    with closing(open_verified(dsn_for("PRISM_NEW_BANK_ADMIN_URL", values), autocommit=True)) as conn:
        validate_identity(conn, PROJECT, bootstrap=False)  # migration 001 recorded exactly this project
        existing = {r["rolname"] for r in conn.execute("SELECT rolname FROM pg_roles WHERE rolname = ANY(%s)",
                                                       (list(LOGINS),)).fetchall()}
        if existing:
            raise Refused("A provisioned login already exists: " + ", ".join(sorted(existing)))
        with conn.transaction():
            for role, (_, group) in LOGINS.items():
                created[role] = secrets.token_urlsafe(24)
                statement = sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE "
                                    "NOBYPASSRLS NOREPLICATION").format(sql.Identifier(role), sql.Literal(created[role]))
                if group:
                    statement += sql.SQL(" IN ROLE {}").format(sql.Identifier(group))
                conn.execute(statement)
    base = {k: admin[k] for k in ("host", "port", "dbname", "sslmode", "sslrootcert")}
    for role, (setting, _) in LOGINS.items():
        dsn = ("postgresql://{u}:{p}@{h}:{port}/{db}?sslmode=verify-full&sslrootcert={c}".format(
            u=f"{role}.{PROJECT}", p=quote(created[role], safe=""), h=base["host"], port=base["port"],
            db=base["dbname"], c=quote(base["sslrootcert"], safe="/")))
        verify_dsn(dsn, PROJECT, allow_pooler=True)
        for i, line in enumerate(lines):
            if line.startswith(setting + "="):
                lines[i] = f"{setting}={dsn}"
                break
        else:
            lines.append(f"{setting}={dsn}")
    env_path.write_text("\n".join(lines) + "\n")
    return sorted(created)


def run_sql(values, relative, variables=None):
    """Run one whitelisted pack file as its login, in one transaction (psql -1) unless the file manages its own
    read-only transaction. `:'name'` psql variables are replaced by quoted literals."""
    import re
    from psycopg import sql
    if relative not in FILES:
        raise Refused(f"{relative} is not a provisioning file")
    role = FILES[relative]
    text = (ROOT / relative).read_text(encoding="utf-8")
    declared = set(re.findall(r":'([a-z_]+)'", text))
    if declared != set(variables or {}):
        raise Refused(f"{relative} needs variables {sorted(declared)}")
    managed = "BEGIN READ ONLY;" in text
    if role != "admin":  # a restricted login may not read the identity table: the administrator verifies it first
        with closing(open_verified(login_dsn("admin", values))) as admin:
            validate_identity(admin, PROJECT)
    with closing(open_verified(login_dsn(role, values), autocommit=managed)) as conn:
        if role == "admin":
            validate_identity(conn, PROJECT)
        elif conn.execute("SELECT current_user AS u").fetchone()["u"] != role:
            raise Refused("The connection is not the expected login")
        if not managed:
            conn.commit()  # end the identity check's implicit transaction so the block below is the real one
        conn.add_notice_handler(lambda n: print("  notice: " + n.message_primary))  # the scripts' reviewer notes
        for name, value in (variables or {}).items():
            text = text.replace(f":'{name}'", sql.Literal(value).as_string(conn))
        if managed:
            conn.execute(text)
        else:
            with conn.transaction():
                conn.execute(text)
    return relative


def report(values):
    """Read-only: tables and row counts, orphan relationships, ledger reconciliation, effective privileges."""
    out = {}
    with closing(open_verified(dsn_for("PRISM_NEW_BANK_ADMIN_URL", values))) as conn:
        conn.read_only = True
        validate_identity(conn, PROJECT)
        tables = [(r["table_schema"], r["table_name"]) for r in conn.execute(
            """SELECT table_schema, table_name FROM information_schema.tables WHERE table_type='BASE TABLE'
               AND table_schema IN ('bank','bank_assurance','bank_evaluation') ORDER BY 1,2""")]
        from psycopg import sql
        out["row_counts"] = {f"{s}.{n}": conn.execute(sql.SQL("SELECT count(*) AS n FROM {}.{}").format(
            sql.Identifier(s), sql.Identifier(n))).fetchone()["n"] for s, n in tables}
        out["identity_matches_project"] = [r["project_ref"] for r in conn.execute(
            "SELECT project_ref FROM bank.repository_identity")] == [PROJECT]
        out["constraint_violations"] = {"foreign_keys_not_validated": conn.execute(
            """SELECT count(*) AS n FROM pg_constraint c JOIN pg_namespace n ON n.oid=c.connamespace
               WHERE c.contype='f' AND NOT c.convalidated AND n.nspname LIKE 'bank%%'""").fetchone()["n"]}
        if "bank.account_openings" in out["row_counts"]:
            out["ledger"] = conn.execute("""SELECT count(*) AS accounts,
                count(*) FILTER (WHERE a.balance_paise <> o.opening_paise + coalesce(l.s,0) + coalesce(j.s,0))
                    AS not_reconciling
                FROM bank.accounts a JOIN bank.account_openings o USING (bank_id, account_id)
                LEFT JOIN (SELECT bank_id, account_id, sum(delta_paise) s FROM bank.ledger_entries GROUP BY 1,2) l
                    USING (bank_id, account_id)
                LEFT JOIN (SELECT bank_id, account_id, sum(delta_paise) s FROM bank.adjustment_entries GROUP BY 1,2) j
                    USING (bank_id, account_id)""").fetchone()
        out["registry_status"] = {r["status"]: r["n"] for r in conn.execute(
            "SELECT status, count(*) n FROM bank_assurance.control_implementations GROUP BY 1")} \
            if "bank_assurance.control_implementations" in out["row_counts"] else None
        out["logins"] = {r["rolname"]: {"member_of": sorted(r["groups"]), "admin_attributes": r["admin"]}
                         for r in conn.execute(
            """SELECT r.rolname, (r.rolsuper OR r.rolcreaterole OR r.rolcreatedb OR r.rolbypassrls
                                  OR r.rolreplication) AS admin,
                      coalesce(array_agg(g.rolname) FILTER (WHERE g.rolname IS NOT NULL), '{}') AS groups
               FROM pg_roles r LEFT JOIN pg_auth_members m ON m.member = r.oid LEFT JOIN pg_roles g ON g.oid=m.roleid
               WHERE r.rolname = ANY(%s) GROUP BY 1,2 ORDER BY 1""", (list(LOGINS),))}
    return out


FINGERPRINT = """SELECT
  (SELECT count(*) FROM bank.payments) AS payments,
  (SELECT md5(coalesce(string_agg(payment_id || status || amount_paise, ',' ORDER BY payment_id), '')) FROM bank.payments) AS payments_md5,
  (SELECT count(*) FROM bank.ledger_entries) AS ledger_entries,
  (SELECT coalesce(sum(delta_paise), 0) FROM bank.ledger_entries) AS ledger_sum_paise,
  (SELECT count(*) FROM bank.accounts) AS accounts,
  (SELECT coalesce(sum(balance_paise), 0) FROM bank.accounts) AS balances_paise,
  (SELECT md5(coalesce(string_agg(account_id || balance_paise::text || frozen::text, ',' ORDER BY account_id), '')) FROM bank.accounts) AS accounts_md5,
  (SELECT count(*) FROM bank.regulatory_decisions) AS decisions"""


def verify_project_identity(values):
    """Confirm the target is Prism-DemoBank through a restricted login that may read bank.repository_identity
    (reader, teammate or ARA); never the administrator. Returns the role that was used."""
    for role in ("bank_cma_rea", "demo_bank_teammate", "bank_ara"):
        try:
            dsn = login_dsn(role, values)
        except Refused:
            continue
        with closing(open_verified(dsn)) as conn:
            conn.read_only = True
            validate_identity(conn, PROJECT)
            conn.rollback()
        return role
    raise Refused("Set PRISM_NEW_BANK_READER_URL, PRISM_NEW_BANK_TEAMMATE_URL or PRISM_NEW_BANK_ARA_URL "
                  "to verify the project identity")


def fingerprint(values, role="admin"):
    """Operational fingerprint. Provisioning uses the administrator; read-only checks pass role='bank_runtime'."""
    with closing(open_verified(login_dsn(role, values))) as conn:
        conn.read_only = True
        return dict(conn.execute(FINGERPRINT).fetchone())


def load_history(values):
    """Load the sealed 90-day dataset as the seeder login, in one transaction (dataset row, then COPY of the
    samples; the database refuses it unless row count, numbering and date range match). Idempotent by refusal:
    an existing dataset is never replaced."""
    sys.path.insert(0, str(ROOT / "deploy" / "bank"))
    import historical_samples as hs
    rows = hs.generate()
    meta = hs.provenance(rows)
    with closing(open_verified(dsn_for("PRISM_NEW_BANK_ADMIN_URL", values))) as admin:
        validate_identity(admin, PROJECT)
        if admin.execute("SELECT 1 FROM bank.historical_datasets WHERE dataset_id=%s", (meta["dataset_id"],)).fetchone():
            raise Refused("Dataset " + meta["dataset_id"] + " is already loaded (datasets are append-only)")
    before = fingerprint(values)
    from psycopg.types.json import Jsonb
    with closing(open_verified(login_dsn("demo_bank_teammate", values))) as conn:
        if conn.execute("SELECT current_user AS u").fetchone()["u"] != "demo_bank_teammate":
            raise Refused("The connection is not the expected login")
        conn.commit()
        with conn.transaction():
            conn.execute("""INSERT INTO bank.historical_datasets (bank_id, dataset_id, generator_version, seed,
                reference_date, date_from, date_to, row_count, sha256, parameters) VALUES
                (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                         ("meridian-demo", meta["dataset_id"], meta["generator_version"], meta["seed"],
                          meta["reference_date"], meta["date_from"], meta["date_to"], meta["row_count"], meta["sha256"],
                          Jsonb(meta["parameters"])))
            with conn.cursor().copy("""COPY bank.historical_samples (bank_id, dataset_id, sample_no, occurred_at,
                amount_paise, currency, origin_channel, rail, transaction_scope, screening_result, new_payee, segment,
                kyc_status, pan_verified, sample_kind) FROM STDIN""") as copy:
                for r in rows:
                    copy.write_row(("meridian-demo", meta["dataset_id"], r["sample_no"], r["occurred_at"],
                                    r["amount_paise"], r["payments.currency"], r["payments.origin_channel"],
                                    r["payments.rail"], r["payments.transaction_scope"],
                                    r["payments.screening_result"], r["payments.new_payee"], r["customers.segment"],
                                    r["customers.kyc_status"], r["customers.pan_verified"], r["sample_kind"]))
    after = fingerprint(values)
    return {"dataset_id": meta["dataset_id"], "rows": len(rows), "sha256": meta["sha256"],
            "operational_state_unchanged": before == after, "operational_fingerprint": after}


def verify_history(values, dataset_id=None):
    """Read-only: reproducibility, persistence, the governed read path and the permission boundary."""
    sys.path.insert(0, str(ROOT / "deploy" / "bank"))
    import historical_samples as hs
    from bank_repository.historical import VIEW, dataset_sha256
    dataset_id = dataset_id or hs.DATASET_ID
    regenerated = hs.provenance(hs.generate())
    out = {"dataset_id": dataset_id, "regenerated_sha256_matches_recorded": None}
    with closing(open_verified(login_dsn("bank_ara", values))) as admin:  # ARA's read-only bank_history_reader
        admin.read_only = True
        rec = admin.execute("SELECT * FROM bank.historical_datasets WHERE dataset_id=%s", (dataset_id,)).fetchone()
        out["recorded"] = {k: rec[k] for k in ("record_kind", "generator_version", "seed", "reference_date", "date_from",
                                              "date_to", "row_count", "sha256", "created_by")}
        out["regenerated_sha256_matches_recorded"] = regenerated["sha256"] == rec["sha256"]
        rows = admin.execute("""SELECT * FROM bank.historical_payment_release_inputs WHERE dataset_id=%s
                                ORDER BY sample_no""", (dataset_id,)).fetchall()
        out["stored_rows_recompute_to_recorded_sha256"] = dataset_sha256(rows) == rec["sha256"]
        out["stored_row_count"] = len(rows)
    with closing(open_verified(login_dsn("bank_ara", values))) as ara:
        ara.read_only = True
        fields = [dict(r) for r in ara.execute(
            "SELECT operation, qualified_field AS field FROM bank_assurance.field_contract WHERE contract_version=1")]
        names = sorted(f["field"] for f in fields if f["operation"] == "payment.release")
        view = ara.execute(f"SELECT * FROM {VIEW} WHERE dataset_id=%s ORDER BY sample_no", (dataset_id,)).fetchall()  # noqa: S608
        out["ara_read"] = {"rows": len(view), "fields": all(n in view[0] for n in names),
                           "sha256_matches_recorded": dataset_sha256(view) == rec["sha256"]}
        ara.rollback()
    denied = {}
    reads = {"bank_ara": ("bank.payments", "bank.historical_samples", "bank.accounts"),
             "bank_cma_rea": ("bank.historical_payment_release_inputs", "bank.historical_datasets"),
             "bank_runtime": ("bank.historical_payment_release_inputs", "bank.historical_samples"),
             "bank_controls": ("bank.historical_payment_release_inputs",),
             "demo_bank_teammate": ("bank.historical_samples", "bank.historical_payment_release_inputs")}
    for role, relations in reads.items():  # privileges are inspected, never exercised; unconfigured logins are skipped
        try:
            dsn = login_dsn(role, values)
        except Refused:
            denied[role] = "not configured: not checked"
            continue
        with closing(open_verified(dsn)) as conn:
            conn.read_only = True
            for relation in relations:
                allowed = conn.execute("SELECT has_table_privilege(current_user, %s, 'SELECT') AS p", (relation,)).fetchone()["p"]
                denied[f"{role} read {relation}"] = "ALLOWED" if allowed else "denied"
            if role in ("bank_ara", "bank_cma_rea", "bank_runtime", "bank_controls"):
                writable = [r for r in ("bank.historical_samples", "bank.historical_datasets") for p in
                            ("INSERT", "UPDATE", "DELETE", "TRUNCATE")
                            if conn.execute("SELECT has_table_privilege(current_user, %s, %s) AS p", (r, p)).fetchone()["p"]]
                denied[f"{role} write historical tables"] = "ALLOWED" if writable else "no privilege"
            conn.rollback()
    out["permissions"] = denied
    out["operational_fingerprint"] = fingerprint(values, "bank_runtime")
    return out


def check(values):
    """Read-only verification on the administrator connection. Returns a report without credentials."""
    dsn = dsn_for("PRISM_NEW_BANK_ADMIN_URL", values)
    with closing(psycopg.connect(dsn, row_factory=dict_row, connect_timeout=8,
                                 options="-c default_transaction_read_only=on")) as conn:
        one = lambda q, *a: conn.execute(q, a).fetchone()
        rows = lambda q, *a: conn.execute(q, a).fetchall()
        ssl_in_use(conn)  # fails closed before anything is read
        conn.read_only = True  # BEGIN READ ONLY on every transaction (the pooler drops startup options)
        if conn.execute("SELECT current_setting('transaction_read_only') AS v").fetchone()["v"] != "on":
            raise Refused("The check could not run read-only")
        report = {
            "target": {"project": PROJECT, "region": REGION, "user_suffix_matches": True,
                       "server_certificate_verified": "verify-full"},
            "tls": {"client_ssl_in_use": conn.pgconn.ssl_in_use, "sslmode": "verify-full", **(one(
                """SELECT ssl AS pooler_to_postgres_hop_ssl, version AS protocol FROM pg_stat_ssl
                   WHERE pid = pg_backend_pid()""") or {"pooler_to_postgres_hop_ssl": None})},
            "server": one("""SELECT current_database() AS database, current_setting('server_version') AS version,
                             current_setting('server_version_num')::int >= 150000 AS pg15,
                             current_setting('transaction_read_only') AS read_only,
                             EXISTS (SELECT FROM pg_timezone_names WHERE name='Asia/Kolkata') AS kolkata"""),
            "schemas": [r["nspname"] for r in rows("""SELECT nspname FROM pg_namespace WHERE nspname !~ '^pg_'
                         AND nspname <> 'information_schema' ORDER BY 1""")],
            "fresh": one("""SELECT to_regnamespace('bank') IS NULL AS no_bank, to_regnamespace('bank_evaluation') IS NULL
                            AS no_bank_evaluation, to_regnamespace('regulatory') IS NULL AS no_regulatory,
                            to_regnamespace('bank_assurance') IS NULL AS no_bank_assurance"""),
            "vector": one("""SELECT (SELECT default_version FROM pg_available_extensions WHERE name='vector') AS available,
                             (SELECT extversion FROM pg_extension WHERE extname='vector') AS installed,
                             to_regnamespace('extensions') IS NOT NULL AS extensions_schema"""),
            "administrator": one("""SELECT current_user AS role_name_has_project_suffix, rolsuper, rolcreaterole,
                                    rolcreatedb, rolbypassrls FROM pg_roles WHERE rolname = current_user"""),
            "can_create_in_database": one("SELECT has_database_privilege(current_database(), 'CREATE') AS v")["v"],
            "existing_roles": [r["rolname"] for r in rows("""SELECT rolname FROM pg_roles WHERE rolname IN
                ('synthetic_bank_reader','synthetic_bank_ingestor','synthetic_bank_operator','bank_controls_admin',
                 'bank_assurance_reader','synthetic_bank_seeder','demo_bank_teammate','anon','authenticated',
                 'service_role') ORDER BY 1""")],
            "default_privileges_to_client_roles": [r["acl"] for r in rows("""SELECT d.defaclacl::text AS acl
                FROM pg_default_acl d WHERE d.defaclnamespace IN (0, coalesce(to_regnamespace('bank'), 0))
                AND d.defaclacl::text ~ '(anon|authenticated|service_role)='""")],
        }
        report["administrator"]["role_name_has_project_suffix"] = False  # never print the role name
    return report


def control_dataset():
    """The control library the tests ingest: the repository fixture plus the export-aligned additions.
    The nine labelled placeholders (metadata the export does not carry) are listed with it."""
    from bank_repository.generation import generate
    from bank_repository.models import Dataset
    data = json.loads(generate(DATASET).model_dump_json())
    reported = json.loads(REPORTED.read_text())
    for key, items in reported["additions"].items():
        data[key].extend(items)
    return Dataset.model_validate(data), reported["placeholders"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("check", "migrate-001", "create-logins", "ingest-controls", "sql",
                                           "report", "load-history", "verify-history"))
    parser.add_argument("file", nargs="?", help="sql: a whitelisted pack file")
    parser.add_argument("--var", action="append", default=[], help="sql: psql variable name=value")
    parser.add_argument("--confirm-project", help="required for writes: the project ref, typed out")
    args = parser.parse_args(argv)
    values = settings()
    try:
        project(values)
        if args.action == "check":
            print(json.dumps(check(values), indent=2, default=str))
            return 0
        if args.action == "verify-history":
            print(json.dumps(verify_history(values), indent=2, default=str))
            return 0
        if args.action == "report":
            print(json.dumps(report(values), indent=2, default=str))
            return 0
        if args.confirm_project != PROJECT:
            raise Refused("Writes need --confirm-project with the Prism-DemoBank project ref")
        if args.action == "load-history":
            print(json.dumps(load_history(values), indent=2, default=str))
            return 0
        if args.action == "create-logins":
            print("created logins: " + ", ".join(create_logins(values)) + " (settings written to .env)")
            return 0
        if args.action == "sql":
            variables = dict(v.split("=", 1) for v in args.var)
            print("ran " + run_sql(values, args.file, variables))
            return 0
        with pooler_connect(values):
            if args.action == "migrate-001":
                bank_connection.migrate()  # unchanged: 001.sql and the repository identity, in one transaction
                with bank_connection.connect("BANK_MIGRATION_DATABASE_URL"):
                    pass  # reconnect: the recorded identity must now be exactly PROJECT
                print("migration 001 applied; repository identity verified")
            else:
                from bank_repository.providers import Embeddings
                if not os.environ.get("BANK_EMBEDDING_ID"):  # the embedding model CMA queries with (not a credential)
                    from dotenv import dotenv_values
                    os.environ["BANK_EMBEDDING_ID"] = dotenv_values(ROOT / ".env").get("BANK_EMBEDDING_ID", "")
                dataset, placeholders = control_dataset()
                ingestion.ingest(dataset, Embeddings())  # unchanged, as the restricted ingestor login
                print(json.dumps({"ingested_rules": len(dataset.rules), "synthetic_placeholders": placeholders},
                                 indent=2))
        return 0
    except (ValueError, psycopg.OperationalError) as exc:  # Refused and bank_repository's guard refusals
        message = str(exc) if isinstance(exc, ValueError) else type(exc).__name__ + " (details withheld)"
        print("refused: " + message, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
