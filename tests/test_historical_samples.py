"""Bank migration 010 and the 90-day synthetic historical dataset (inputs for independent backtesting).

Part 1 needs no database: reproducibility and coverage of the 36,000-sample generator. Part 2 runs on a disposable
bank cluster: the seal, append-only rules, the governed read path for ARA, the permission boundary, and proof that
loading samples leaves payments, balances and ledger postings untouched.
Needs PRISM_BANK_TEST_ADMIN_URL (a clean local disposable cluster) for part 2."""
import importlib.util
import secrets
from collections import Counter
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.types.json import Jsonb

from tests.bank_local import ACCESS, ADJUSTMENTS, BANK_ID, ENFORCEMENT, HISTORY, JOURNAL, MIGRATIONS, SEED, LocalBank
from bank_repository.historical import dataset_sha256

ROOT = Path(__file__).resolve().parents[1]


def load_module(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hs = load_module("historical_samples", "deploy/bank/historical_samples.py")
pp = load_module("provision_pooler", "deploy/bank/provision_pooler.py")
PINNED_SHA256 = "83308680d14bbae8b0220163ec299bde98073481cacef6b003a1c24242bf5c3b"


# ---- Part 1: the generator (no database) ---------------------------------------------------------------------

@pytest.fixture(scope="module")
def rows():
    return hs.generate()


def test_the_dataset_is_reproducible_and_pinned(rows):
    again = hs.generate()
    assert rows == again and dataset_sha256(rows) == dataset_sha256(again) == PINNED_SHA256
    assert dataset_sha256(hs.generate(seed=hs.SEED + 1)) != PINNED_SHA256  # the seed is what fixes the data
    meta = hs.provenance(rows)
    assert (meta["row_count"], str(meta["date_from"]), str(meta["date_to"]), str(meta["reference_date"])) == (
        36000, "2026-09-02", "2026-11-30", "2026-11-30")
    assert [r["sample_no"] for r in rows] == list(range(1, 36001))
    assert [r["occurred_at"] for r in rows] == sorted(r["occurred_at"] for r in rows)


def test_coverage_is_not_limited_to_upi_and_includes_unverified_inputs_and_threshold_cases(rows):
    cover = hs.coverage(rows)
    assert cover["rows"] == 36000 and cover["days"] == 90
    assert set(cover["rail"]) == {"UPI", "IMPS", "NEFT", "RTGS", "SWIFT", "INTERNAL", "CASH"}
    assert cover["rail"]["UPI"] < 0.4 * 36000  # not a UPI-only dataset
    assert set(cover["channel"]) == {"MOBILE", "INTERNET", "BRANCH", "ATM", "API"}
    assert set(cover["screening"]) == {"CLEAR", "PENDING", "NOT_STARTED", "HIT"}
    assert set(cover["kyc"]) == {"FULL", "MINIMUM", "PENDING", "EXPIRED"}
    assert set(cover["pan_verified"]) == {True, False} and set(cover["new_payee"]) == {True, False}
    assert set(cover["segment"]) == {"RETAIL", "SME"} and {"USD", "EUR", "GBP", "AED", "SGD", "INR"} == set(cover["currency"])
    # Both mobile-transfer caps (INR 75,000 / 100,000), and one paise either side of each.
    assert cover["boundary_amounts_paise"] == {n: 240 for n in hs.BOUNDARY_AMOUNTS_PAISE}
    assert cover["sample_kind"] == {"ORDINARY": 34560, "THRESHOLD_BOUNDARY": 1440}
    mobile_boundary = Counter(r["payments.origin_channel"] for r in rows if r["sample_kind"] == "THRESHOLD_BOUNDARY")
    assert mobile_boundary["MOBILE"] > 1000 and set(mobile_boundary) == {"MOBILE", "INTERNET"}
    for r in rows:  # the field contract: INR when DOMESTIC; international payments are SWIFT in a foreign currency
        international = r["payments.transaction_scope"] == "INTERNATIONAL"
        assert (r["payments.currency"] != "INR") == international and (r["payments.rail"] == "SWIFT") == international
        assert 1 <= r["amount_paise"] <= 1_000_000_000
    assert 0.06 < cover["scope"]["INTERNATIONAL"] / 36000 < 0.10
    weekday = Counter(r["occurred_at"].astimezone(hs.IST).weekday() for r in rows)
    assert weekday[5] / 13 < weekday[2] / 13 and sum(weekday.values()) == 36000  # weekends are quieter


# ---- Part 2: the database ------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def hbank():
    local = LocalBank()
    created = []
    try:
        local.migrate_001()
        local.create_logins("reader", "ingestor")
        local.ingest_controls()
        for path in (*MIGRATIONS, ENFORCEMENT, JOURNAL, ADJUSTMENTS, ACCESS):
            local.apply(path)
        local.create_logins("operator", "assurance")
        local.apply(SEED)
        local.fields_before, _, _ = local.discover()  # what REA and CMA see, before 010
        local.apply(HISTORY)
        with local.connect() as admin:
            local.passwords["hseed"] = secrets.token_urlsafe(18)
            admin.execute(sql.SQL("CREATE ROLE p3_bank_hseed LOGIN PASSWORD {} IN ROLE synthetic_bank_seeder").format(
                sql.Literal(local.passwords["hseed"])))
            created.append("p3_bank_hseed")
        grant = (ROOT / "deploy/bank/31_history_access.sql").read_text().replace(":'ara_bank_login'", "'p3_bank_assurance'")
        with local.connect() as admin:
            admin.execute(grant)
        yield local
    finally:
        with local.connect() as admin:
            for role in created:
                admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))
        local.close()


def small(rows_n=600, days=10, dataset="HIST-TEST-A-0001"):
    rows = hs.generate(rows=rows_n, days=days)
    return rows, hs.provenance(rows, dataset_id=dataset)


def operational(bank):
    with bank.connect() as admin:
        return dict(admin.execute(pp.FINGERPRINT).fetchone())


def load(bank, rows, meta, *, row_count=None, login="hseed"):
    with bank.connect(login) as conn, conn.transaction():
        conn.execute("""INSERT INTO bank.historical_datasets (bank_id, dataset_id, generator_version, seed, reference_date,
            date_from, date_to, row_count, sha256, parameters) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                     (BANK_ID, meta["dataset_id"], meta["generator_version"], meta["seed"], meta["reference_date"],
                      meta["date_from"], meta["date_to"], row_count or meta["row_count"], meta["sha256"],
                      Jsonb(meta["parameters"])))
        with conn.cursor().copy("""COPY bank.historical_samples (bank_id, dataset_id, sample_no, occurred_at, amount_paise,
            currency, origin_channel, rail, transaction_scope, screening_result, new_payee, segment, kyc_status,
            pan_verified, sample_kind) FROM STDIN""") as copy:
            for r in rows:
                copy.write_row((BANK_ID, meta["dataset_id"], r["sample_no"], r["occurred_at"], r["amount_paise"],
                                r["payments.currency"], r["payments.origin_channel"], r["payments.rail"],
                                r["payments.transaction_scope"], r["payments.screening_result"],
                                r["payments.new_payee"], r["customers.segment"], r["customers.kyc_status"],
                                r["customers.pan_verified"], r["sample_kind"]))


def contract_fields(bank):
    with bank.connect("assurance") as ara:
        return [dict(r) for r in ara.execute("SELECT operation, qualified_field AS field FROM "
                                             "bank_assurance.field_contract WHERE contract_version = 1")]


def test_loading_a_dataset_changes_no_payment_balance_or_ledger_posting(hbank):
    before, (rows, meta) = operational(hbank), small()
    load(hbank, rows, meta)
    assert operational(hbank) == before and before["payments"] > 0 and before["accounts"] > 0
    with hbank.connect() as admin:
        stored = admin.execute("SELECT * FROM bank.historical_payment_release_inputs WHERE dataset_id=%s "
                               "ORDER BY sample_no", (meta["dataset_id"],)).fetchall()
        assert len(stored) == 600 and dataset_sha256(stored) == meta["sha256"]  # persisted exactly as generated
        # No sample column references an account, payment or ledger posting.
        assert admin.execute("""SELECT count(*) AS n FROM pg_constraint WHERE conrelid = 'bank.historical_samples'::regclass
            AND contype = 'f' AND confrelid <> 'bank.historical_datasets'::regclass""").fetchone()["n"] == 0


def test_a_dataset_must_match_its_provenance_at_commit_and_cannot_grow_afterwards(hbank):
    rows, meta = small(300, 5, "HIST-TEST-B-0001")
    with pytest.raises(psycopg.errors.RaiseException, match="holds 300 samples .* not the recorded 301"):
        load(hbank, rows, meta, row_count=301)
    with pytest.raises(psycopg.errors.RaiseException, match="holds 299 samples"):
        load(hbank, rows[:-1], meta)
    load(hbank, rows, meta)
    with hbank.connect("hseed") as conn:
        with pytest.raises(psycopg.errors.RaiseException, match="only be added in the transaction that creates"):
            conn.execute("""INSERT INTO bank.historical_samples (bank_id, dataset_id, sample_no, sample_kind, occurred_at,
                amount_paise, currency, origin_channel, rail, transaction_scope, screening_result, new_payee, segment,
                kyc_status, pan_verified) VALUES (%s,%s,301,'ORDINARY',now(),100,'INR','MOBILE','UPI','DOMESTIC','CLEAR',
                false,'RETAIL','FULL',true)""", (BANK_ID, meta["dataset_id"]))
    with hbank.connect() as admin:  # append-only for every role, the administrator included
        for statement in ("UPDATE bank.historical_samples SET amount_paise = 1", "DELETE FROM bank.historical_samples",
                          "TRUNCATE bank.historical_samples", "UPDATE bank.historical_datasets SET row_count = 1",
                          "DELETE FROM bank.historical_datasets", "TRUNCATE bank.historical_datasets CASCADE"):
            with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
                admin.execute(statement)
        with pytest.raises(psycopg.errors.CheckViolation), admin.transaction():
            admin.execute("""INSERT INTO bank.historical_datasets (bank_id, dataset_id, generator_version, seed,
                reference_date, date_from, date_to, row_count, sha256, parameters)
                VALUES (%s,'HIST-TEST-D-0001','1',1,'2026-11-30','2026-11-30','2026-11-30',1,'x','{}')""", (BANK_ID,))
            admin.execute("""INSERT INTO bank.historical_samples (bank_id, dataset_id, sample_no, sample_kind, occurred_at,
                amount_paise, currency, origin_channel, rail, transaction_scope, screening_result, new_payee, segment,
                kyc_status, pan_verified) VALUES (%s,'HIST-TEST-D-0001',1,'ORDINARY',now(),100,'USD','MOBILE','UPI',
                'DOMESTIC','CLEAR',false,'RETAIL','FULL',true)""", (BANK_ID,))


def test_the_assurance_reader_reads_only_the_governed_view_and_can_re_verify_the_checksum(hbank):
    _, meta = small()
    fields = contract_fields(hbank)
    names = sorted(f["field"] for f in fields if f["operation"] == "payment.release")
    with hbank.connect("assurance") as ara:  # a bank_history_reader member: the view and provenance, nothing operational
        view = ara.execute("SELECT * FROM bank.historical_payment_release_inputs WHERE dataset_id=%s ORDER BY sample_no",
                           (meta["dataset_id"],)).fetchall()
        recorded = ara.execute("SELECT row_count, sha256 FROM bank.historical_datasets WHERE dataset_id=%s",
                               (meta["dataset_id"],)).fetchone()
        assert len(view) == recorded["row_count"] == 600 and dataset_sha256(view) == recorded["sha256"] == meta["sha256"]
        assert all(n in view[0] for n in names)  # every contracted payment.release field is exposed by the view
        for relation in ("bank.payments", "bank.accounts", "bank.ledger_entries", "bank.historical_samples"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                ara.execute(f"SELECT 1 FROM {relation}")  # noqa: S608
        for statement in ("DELETE FROM bank.historical_datasets", "INSERT INTO bank.historical_datasets (bank_id) "
                          "VALUES ('x')"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                ara.execute(statement)


def test_other_logins_cannot_read_the_samples_and_cma_rea_discovery_is_unchanged(hbank):
    for login in ("reader", "operator", "ingestor"):
        with hbank.connect(login) as conn:
            for relation in ("bank.historical_payment_release_inputs", "bank.historical_datasets",
                             "bank.historical_samples"):
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    conn.execute(f"SELECT 1 FROM {relation}")  # noqa: S608
    with hbank.connect("hseed") as seeder:  # the loader can add datasets, not read them back or change anything
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            seeder.execute("SELECT 1 FROM bank.historical_samples")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            seeder.execute("UPDATE bank.payments SET status = status")
    fields_after, _, _ = hbank.discover()
    assert fields_after == hbank.fields_before  # REA and CMA still see exactly the contracted fields
    with hbank.connect() as admin:
        assert admin.execute("SELECT count(*) AS n FROM bank_assurance.control_implementations WHERE status = 'IMPLEMENTED'"
                             ).fetchone()["n"] == 0  # loading samples marks no control implemented


def test_a_tampered_sample_no_longer_matches_the_recorded_checksum(hbank):
    rows, meta = small(120, 3, "HIST-TEST-C-0001")
    load(hbank, rows, meta)
    with hbank.connect() as admin:
        admin.execute("ALTER TABLE bank.historical_samples DISABLE TRIGGER historical_samples_append_only")
        admin.execute("UPDATE bank.historical_samples SET amount_paise = amount_paise + 1 WHERE dataset_id = %s "
                      "AND sample_no = 7", (meta["dataset_id"],))
        admin.execute("ALTER TABLE bank.historical_samples ENABLE TRIGGER historical_samples_append_only")
    with hbank.connect("assurance") as ara:
        view = ara.execute("SELECT * FROM bank.historical_payment_release_inputs WHERE dataset_id=%s ORDER BY sample_no",
                           (meta["dataset_id"],)).fetchall()
        assert len(view) == 120 and dataset_sha256(view) != meta["sha256"]
