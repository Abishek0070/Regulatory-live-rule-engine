"""P6 item 1 and 5: the Demo Bank's payment entry point on the P3 bank schema (bank migrations 001-005,
the P3 registry and synthetic seed), without ARA: receipts, ledger, idempotency, bank checks after the
regulatory outcome, alerts recorded once, concurrency, reconciliation, bypass detection, the 005 grants,
and the evidence rules for marking a control IMPLEMENTED.
Needs PRISM_BANK_TEST_ADMIN_URL (a disposable local cluster)."""
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import time

import psycopg
import pytest
from psycopg.types.json import Jsonb

from bank_local import ACCESS, ADJUSTMENTS, ENFORCEMENT, JOURNAL, MIGRATIONS, REGISTRY, SEED, LocalBank, requires_bank_cluster
from prism_rule_gen import cond, doc, group, rea_validate

from demo_bank import controls
from demo_bank.engines import bank_engines
from demo_bank.enforcement import digest
from demo_bank.service import CLEARING, Bank, PaymentRequest, load_baseline, payment_id_for

pytestmark = requires_bank_cluster
BANK_ID = "meridian-demo"
NEW_TABLES = ("account_openings", "operation_requests", "regulatory_decisions", "regulatory_alerts",
              "enforcement_state", "engine_test_reports")
DOMESTIC = dict(debit_account_id="DEMO-001", beneficiary="DEMO-002", amount_inr="1500.00", origin_channel="MOBILE",
                rail="UPI", transaction_scope="DOMESTIC", currency="INR", screening_result="CLEAR")


@pytest.fixture(scope="module")
def local():
    bank = LocalBank()
    try:
        bank.migrate_001()
        bank.create_logins("reader", "ingestor")
        bank.ingest_controls()
        for path in MIGRATIONS:
            bank.apply(path)
        bank.create_logins("operator", "controls", "assurance")
        bank.apply(REGISTRY, "controls")
        bank.apply(SEED)
        bank.apply(ENFORCEMENT)
        bank.apply(JOURNAL)
        bank.apply(ADJUSTMENTS)
        bank.apply(ACCESS)
        yield bank
    finally:
        bank.close()


@pytest.fixture(scope="module")
def bank(local):
    return enrolled(Bank(local.dsn("operator"), instance_id="bank-svc"))


def enrolled(bank):
    """Explicit first-time enrollment; no ARA key is pinned here, so it is STANDALONE (bank baseline only)."""
    assert bank.enroll()["mode"] == "STANDALONE"
    return bank


keys = iter(range(1, 10 ** 6))


def key(prefix="svc"):
    return f"{prefix}-{next(keys):08d}-p6service"


def pay(bank, k, **fields):
    return bank.payment(PaymentRequest.model_validate({"request_key": k, **DOMESTIC, **fields}))


def balance(local, account):
    with local.connect("operator") as conn:
        return conn.execute("SELECT balance_paise FROM bank.accounts WHERE bank_id=%s AND account_id=%s",
                            (BANK_ID, account)).fetchone()["balance_paise"]


def test_005_is_additive_append_only_and_hidden_from_discovery(local, bank):
    with pytest.raises(psycopg.errors.RaiseException, match="already applied"):
        local.apply(ENFORCEMENT)
    with local.connect("reader") as reader:
        visible = reader.execute("""SELECT table_name FROM information_schema.columns WHERE table_schema='bank'
                                    AND table_name = ANY(%s)""", (list(NEW_TABLES),)).fetchall()
        assert visible == []  # never listed to REA or CMA discovery
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            reader.execute("SELECT * FROM bank.regulatory_decisions")
    receipt = pay(bank, key())
    with local.connect("operator") as operator:
        for statement in ("UPDATE bank.regulatory_decisions SET outcome='ALLOW'", "DELETE FROM bank.regulatory_alerts",
                          "DELETE FROM bank.regulatory_decisions", "UPDATE bank.operation_requests SET fingerprint=''",
                          "DELETE FROM bank.account_openings", "UPDATE bank.engine_test_reports SET passed=true"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                operator.execute(statement)
    assert receipt["status"] == "SETTLED"


def test_a_payment_settles_through_the_entry_point(local, bank):
    debit, credit = balance(local, "DEMO-001"), balance(local, "DEMO-002")
    k = key()
    receipt = pay(bank, k)
    assert receipt["payment_id"] == payment_id_for(BANK_ID, k)
    assert (receipt["status"], receipt["outcome"], receipt["enforced"], receipt["mode"], receipt["engine"]) == (
        "SETTLED", "ALLOW", "BASELINE", "BASELINE", "engine-v1")
    assert receipt["rules"] == [{"rule_id": "pre-release", "version": 1, "source": "BASELINE"}]
    assert receipt["ledger"] == [{"account_id": "DEMO-001", "delta_paise": -150000},
                                 {"account_id": "DEMO-002", "delta_paise": 150000}]
    assert (balance(local, "DEMO-001"), balance(local, "DEMO-002")) == (debit - 150000, credit + 150000)
    with local.connect("operator") as conn:
        row = conn.execute("SELECT status, amount_inr, screened FROM bank.payments WHERE bank_id=%s AND payment_id=%s",
                           (BANK_ID, receipt["payment_id"])).fetchone()
    assert (row["status"], str(row["amount_inr"]), row["screened"]) == ("SETTLED", "1500.00", True)
    external = pay(bank, key(), beneficiary="ext:merchant@upi")
    assert external["ledger"][1] == {"account_id": CLEARING, "delta_paise": 150000}
    replay = pay(bank, k)
    assert replay["idempotent_replay"] and replay["ledger"] == receipt["ledger"]
    assert balance(local, "DEMO-001") == debit - 300000  # the replay moved nothing
    with pytest.raises(ValueError, match="different payment details"):
        pay(bank, k, amount_inr="1500.01")


def test_the_established_rule_blocks_and_a_retry_is_a_replay(local, bank):
    before = balance(local, "DEMO-001")
    k = key()
    blocked = pay(bank, k, screening_result="PENDING")
    assert (blocked["outcome"], blocked["status"], blocked["ledger"]) == ("BLOCK", "REJECTED_REGULATORY", [])
    assert blocked["matched"] == [{"rule_id": "pre-release", "version": 1}]
    again = pay(bank, k, screening_result="CLEAR")  # enrichment after a final decision changes nothing
    assert again["idempotent_replay"] and again["status"] == "REJECTED_REGULATORY"
    assert len(bank.decisions(k)) == 1 and balance(local, "DEMO-001") == before


def test_missing_live_input_is_held_and_a_complete_retry_is_reevaluated(local, bank):
    k = key()
    held = pay(bank, k, screening_result=None)
    assert (held["status"], held["outcome"], held["hold"]["level"]) == ("HELD", "HOLD", "OPERATION")
    assert held["reason"] == "INCOMPLETE_INPUT: payments.screened missing"
    with local.connect("operator") as conn:
        assert conn.execute("SELECT 1 FROM bank.payments WHERE bank_id=%s AND request_key=%s", (BANK_ID, k)).fetchone() is None
    done = pay(bank, k, screening_result="CLEAR")
    assert (done["status"], done["attempts"], done["idempotent_replay"]) == ("SETTLED", 2, False)
    assert [d["outcome"] for d in bank.decisions(k)] == ["HOLD", "ALLOW"]


def test_bank_checks_run_after_the_regulatory_outcome(local, bank):
    frozen = pay(bank, key(), debit_account_id="DEMO-017")
    assert (frozen["outcome"], frozen["status"], frozen["hold"], frozen["ledger"]) == ("ALLOW", "HELD", None, [])
    assert frozen["bank_check"] == "Debit or beneficiary account is frozen (bank hold)"
    poor = pay(bank, key(), amount_inr="2500000.00", debit_account_id="DEMO-003")
    assert (poor["outcome"], poor["status"], poor["bank_check"]) == ("ALLOW", "DECLINED", "Insufficient available balance")
    # A BLOCK is final before any bank check: a frozen account changes nothing.
    blocked = pay(bank, key(), debit_account_id="DEMO-017", screening_result="NOT_STARTED")
    assert (blocked["status"], blocked["bank_check"]) == ("REJECTED_REGULATORY", None)


def test_alert_continues_to_bank_checks_and_is_recorded_once(local):
    """An ALERT rule (local test baseline) records its alert and authorizes nothing: the frozen-account
    hold still applies; the retry after unfreezing settles and the alert is not raised again."""
    baseline = load_baseline()
    review = doc(group("AND", cond("payments.new_payee", "EQ", True)),
                 [{"action_type": "ALERT", "parameters": {"severity": "low"}},
                  {"action_type": "GENERATE_ALERT", "parameters": {"queue": "payee-review"}}],
                 rule_id="new-payee-review", enabled=True)
    baseline["rules"].append({"operation": "payment.release", "rule_id": "new-payee-review", "version": 1,
                              "document": review})
    alerting = enrolled(Bank(local.dsn("operator"), instance_id="bank-alerts", baseline=baseline))
    k = key("alert")
    held = pay(alerting, k, debit_account_id="DEMO-017", new_payee=True)
    assert (held["outcome"], held["status"], held["ledger"]) == ("ALERT", "HELD", [])
    assert [(a["action_index"], a["action_type"], a["attempt"]) for a in held["alerts"]] == [
        (0, "ALERT", 1), (1, "GENERATE_ALERT", 1)]
    with local.connect() as admin:
        admin.execute("UPDATE bank.accounts SET frozen=false WHERE bank_id=%s AND account_id='DEMO-017'", (BANK_ID,))
    try:
        done = pay(alerting, k, debit_account_id="DEMO-017", new_payee=True)
    finally:
        with local.connect() as admin:
            admin.execute("UPDATE bank.accounts SET frozen=true WHERE bank_id=%s AND account_id='DEMO-017'", (BANK_ID,))
    assert (done["outcome"], done["status"], done["attempts"]) == ("ALERT", "SETTLED", 2)
    assert [(a["action_index"], a["attempt"]) for a in done["alerts"]] == [(0, 1), (1, 1)]  # once, from attempt 1


def test_concurrent_retries_settle_once_and_the_ledger_balances(local):
    bank = enrolled(Bank(local.dsn("operator"), instance_id="bank-concurrency"))
    before = balance(local, "DEMO-008")
    k = key("race")
    with ThreadPoolExecutor(8) as pool:
        receipts = list(pool.map(lambda _: pay(bank, k, debit_account_id="DEMO-008", beneficiary="DEMO-009"), range(8)))
    assert sum(not r["idempotent_replay"] for r in receipts) == 1
    assert {r["status"] for r in receipts} == {"SETTLED"}
    with ThreadPoolExecutor(8) as pool:
        others = list(pool.map(lambda i: pay(bank, key("race"), debit_account_id="DEMO-008",
                                             beneficiary=f"DEMO-01{i % 2}"), range(16)))
    assert all(r["status"] == "SETTLED" for r in others)
    assert balance(local, "DEMO-008") == before - 17 * 150000
    assert bank.ledger_check()["balanced"]


def test_reconciliation_detects_an_out_of_band_change(local, bank):
    assert bank.ledger_check()["balanced"]
    with local.connect() as admin:
        admin.execute("UPDATE bank.accounts SET balance_paise = balance_paise + 1 WHERE bank_id=%s AND account_id='DEMO-020'",
                      (BANK_ID,))
    try:
        check = bank.ledger_check()
        assert not check["balanced"] and check["account_mismatches"] == 1
    finally:
        with local.connect() as admin:
            admin.execute("UPDATE bank.accounts SET balance_paise = balance_paise - 1 WHERE bank_id=%s "
                          "AND account_id='DEMO-020'", (BANK_ID,))
    assert bank.ledger_check()["balanced"]


def test_a_payment_written_outside_the_entry_point_is_reported_as_a_bypass(local, bank):
    since = time.time() - 1
    assert bank.decided_outside_crel(since) == 0
    with local.connect("operator") as conn:
        conn.execute("""INSERT INTO bank.payments(bank_id, payment_id, request_key, debit_account_id, beneficiary,
                            amount_paise, currency, origin_channel, rail, transaction_scope, screening_result, new_payee,
                            status) VALUES (%s,'BYPASS-1','bypass-p6-0000001','DEMO-001','ext:x',100,'INR','API','UPI',
                            'DOMESTIC','NOT_STARTED',false,'SETTLED')""", (BANK_ID,))
    assert bank.decided_outside_crel(since) == 1
    assert bank.ledger_check()["settled_without_postings"] == 1
    with local.connect() as admin:  # disposable database: remove the injected row
        admin.execute("DELETE FROM bank.payments WHERE bank_id=%s AND payment_id='BYPASS-1'", (BANK_ID,))


def test_baseline_file_matches_the_contract_and_leaves_d12_open(local):
    baseline = load_baseline()
    with local.connect("controls") as conn:
        assert baseline["fields"] == controls.contract_fields(conn, "payment.release")
    assert [r["rule_id"] for r in baseline["rules"]] == ["pre-release"]  # neither mobile cap (D12 open)
    document = baseline["rules"][0]["document"]
    assert rea_validate(document, {"payments.transaction_scope": "text", "payments.screened": "boolean"}
                        ).validation_status == "PASSED"


def test_a_control_becomes_implemented_only_with_all_evidence(local):
    rule = load_baseline()["rules"][0]
    with local.connect("controls") as conn:
        fields = controls.contract_fields(conn, "payment.release")
    report = controls.execution_report(bank_engines(), BANK_ID, rule, fields)
    assert report["passed"] and report["vectors"] == 9 and report["engines"] == ["engine-v1", "engine-v2"]
    wrong = bank_engines()
    wrong[1].fault = "wrong"
    failed = controls.execution_report(wrong, BANK_ID, rule, fields)
    assert not failed["passed"] and failed["failures"] == failed["vectors"]
    with local.connect("operator") as operator:
        sha, failed_sha = controls.record_report(operator, report), controls.record_report(operator, failed)
        forged = copy.deepcopy(report)
        forged["cases"] = forged["cases"][:1]
        forged_sha = controls.record_report(operator, forged)
    people = dict(scope_confirmed_by="scope-owner-1", scope_approved_by="compliance-head-1",
                  baseline_author="bank-engineer-1", verified_by="independent-verifier-1")
    implement = lambda r=rule, report_sha=sha, **changes: controls.implement(
        conn, BANK_ID, r, engines=bank_engines(), report_sha256=report_sha, **{**people, **changes})
    with local.connect("controls") as conn:
        with pytest.raises(ValueError, match="two different people"):
            implement(scope_approved_by="scope-owner-1")
        with pytest.raises(ValueError, match="must not be the baseline's author"):
            implement(verified_by="bank-engineer-1")
        with pytest.raises(ValueError, match="No passed bank execution report"):
            implement(report_sha=failed_sha)
        with pytest.raises(ValueError, match="did not reproduce"):
            implement(report_sha=forged_sha)
        changed = copy.deepcopy(rule)
        changed["document"]["rule"]["metadata"]["name"] = "Changed after testing"
        with pytest.raises(ValueError, match="No passed bank execution report"):
            implement(changed)
        reported = dict(rule, rule_id="grievance-ack", operation="grievance.sla")
        with conn.transaction():  # a definition known only from a user report (the registry now holds the export)
            conn.execute("""UPDATE bank_assurance.control_implementations SET definition_source='USER_REPORTED',
                            definition_sha256=NULL WHERE rule_id='grievance-ack'""")
            with pytest.raises(ValueError, match="definition does not match"):
                implement(reported)
            raise psycopg.Rollback()
        with conn.transaction():  # a registry hash that differs from the stored library definition
            conn.execute("UPDATE bank_assurance.control_implementations SET definition_sha256=%s WHERE rule_id='pre-release'",
                         ("0" * 64,))
            with pytest.raises(ValueError, match="definition does not match"):
                implement()
            raise psycopg.Rollback()
        with pytest.raises(ValueError, match="No passed bank execution report"):  # verified hash, wrong baseline
            implement(reported)
        assert conn.execute("SELECT status FROM bank_assurance.control_implementations WHERE rule_id='pre-release'"
                            ).fetchone()["status"] == "PENDING"
        done = implement()
        row = conn.execute("SELECT * FROM bank_assurance.control_implementations WHERE rule_id='pre-release'").fetchone()
        statuses = {r["rule_id"]: r["status"] for r in conn.execute(
            "SELECT rule_id, status FROM bank_assurance.control_implementations")}
    assert done["status"] == row["status"] == "IMPLEMENTED"
    assert (row["baseline_sha256"], row["bank_test_report_sha256"], row["pending_reason"]) == (
        digest(rule["document"]), sha, None)
    assert {k for k, v in statuses.items() if v != "PENDING"} == {"pre-release"}


def test_the_http_api_uses_the_same_entry_point_and_local_protections(local, bank):
    from fastapi.testclient import TestClient
    from demo_bank.app import create_app
    client = TestClient(create_app(bank, live_enabled=False, sync_seconds=0))
    headers = {"X-Demo-Bank": "local-demo"}
    body = {"request_key": key("api"), **DOMESTIC}
    assert client.post("/api/payments", json=body).status_code == 403  # demo header required
    assert client.post("/api/payments", json=body, headers={**headers, "Origin": "https://evil.example"}).status_code == 403
    response = client.post("/api/payments", json=body, headers=headers)
    assert response.status_code == 200 and response.json()["status"] == "SETTLED"
    assert client.post("/api/payments", json={**body, "amount_inr": "9.99"}, headers=headers).status_code == 409
    assert client.get(f"/api/payments/{body['request_key']}").json()["ledger"] == response.json()["ledger"]
    assert client.get("/api/ledger/check").json()["balanced"]
    view = client.get("/api/regulatory").json()
    assert view["enforcing"] == "BASELINE" and set(view["open_decisions"]) == {"D12", "D15", "C02"}
    assert "token" not in json.dumps(view["link"]).lower().replace("token_configured", "")
    assert client.post("/api/backtest", json={}, headers=headers).status_code == 409  # no deployment yet
