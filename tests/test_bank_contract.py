"""P3: bank data contract, additive migrations 002-004, control registry, synthetic seed.

Migration path tested here: an existing bank. Migration 001 and the genuine ingestion of nine controls come
first; then 002, 003 and 004, the control registry and the synthetic seed. The clean-database path is in
test_bank_clean_migration.py.

Everything runs on a disposable local cluster (see tests/bank_local.py, including the D16 connection
override).
"""
from decimal import Decimal
from datetime import date

import psycopg
import pytest

from agents.rea_agent.engineering import TYPES, digest
from bank_repository.models import Predicate
from prism_rules import analysis
from prism_rules.contract import field_registry
from prism_rules.evaluator import evaluate, absent_fields
from tests.bank_local import (BANK_DIR, BANK_ID, LIBRARY_TABLES, MIGRATIONS, REGISTRY, SEED, LocalBank, record,
                              requires_bank_cluster)
from tests.prism_rule_gen import cond, doc, group, rea_evaluate, rea_validate

pytestmark = requires_bank_cluster

BLOCK = {"action_type": "BLOCK", "parameters": {}}
ALERT = {"action_type": "ALERT", "parameters": {"severity": "high"}}
CHARGE = "prepayment_charge_check.eligible_personal_floating_rate_prepayment_charge_inr"
DISCLOSED = "loan_disclosure_status.prepayment_terms_disclosed_in_sanction_and_agreement"

# Illustrative violation triggers, one per control, used only to show that REA's validator and both
# evaluators accept the discovered fields. The governed baselines are authored and approved in P4.
TRIGGERS = {
    "mobile-cap": ([cond("customers.segment", "EQ", "RETAIL"), cond("payments.origin_channel", "EQ", "MOBILE"),
                    cond("payments.transaction_scope", "EQ", "DOMESTIC"), cond("payments.amount_inr", "GT", 100000)], BLOCK),
    "channel-cap": ([cond("payments.origin_channel", "EQ", "MOBILE"), cond("payments.transaction_scope", "EQ", "DOMESTIC"),
                     cond("payments.amount_inr", "GT", 75000)], BLOCK),
    "pre-release": ([cond("payments.transaction_scope", "EQ", "DOMESTIC"), cond("payments.screened", "EQ", False)], BLOCK),
    "ack-days": ([cond("card_dispute_sla.ack_days", "GT", 2)], ALERT),
    "grievance-ack": ([cond("grievance_sla.customer_segment", "EQ", "RETAIL"),
                       cond("grievance_sla.ack_business_days", "GT", 1)], ALERT),
    "grievance-escalation": ([cond("grievance_sla.escalation_applicable", "EQ", True),
                              cond("grievance_sla.escalation_business_days", "GT", 2)], ALERT),
    "liquidity-reviewed": ([cond("liquidity_review_status.reviewed_same_business_day", "EQ", False)], ALERT),
    "prepayment-charge-block": ([cond("prepayment_charge_check.charge_rule_applicable", "EQ", True),
                                 cond(CHARGE, "GT", 0)], BLOCK),
    "prepayment-disclosure-check": ([cond(DISCLOSED, "EQ", False)], BLOCK),
}


def trigger(control):
    conditions, action = TRIGGERS[control]
    return doc(group("AND", *conditions), [action], rule_id=f"illustrative-{control}")


def both(document, record_):
    """Decision and actions from prism_rules and from REA's own evaluator; they must agree."""
    mine = evaluate(document, record_)
    rea_decision, rea_actions, _ = rea_evaluate(document, record_)
    assert (mine.decision, [dict(a) for a in mine.actions]) == (rea_decision, rea_actions)
    return mine.decision


PAYMENT_RECORD = """
    SELECT p.amount_inr, p.origin_channel, p.transaction_scope, p.screened, p.screening_result, p.currency,
           p.rail, p.new_payee, c.segment, c.kyc_status, c.pan_verified
    FROM bank.payments p
    JOIN bank.accounts a ON (a.bank_id, a.account_id) = (p.bank_id, p.debit_account_id)
    JOIN bank.customers c ON (c.bank_id, c.customer_id) = (a.bank_id, a.customer_id)
    WHERE p.bank_id = %s AND p.payment_id = %s"""
CUSTOMER_COLUMNS = {"segment", "kyc_status", "pan_verified"}


def payment_record(conn, payment_id):
    row = conn.execute(PAYMENT_RECORD, (BANK_ID, payment_id)).fetchone()
    return {("customers." if k in CUSTOMER_COLUMNS else "payments.") + k: v for k, v in row.items()}


def view_record(conn, view, key, value):
    row = conn.execute(f"SELECT * FROM bank.{view} WHERE bank_id = %s AND {key} = %s", (BANK_ID, value)).fetchone()
    return {f"{view}.{k}": v for k, v in row.items()}


@pytest.fixture(scope="module")
def bank():
    local = LocalBank()
    try:
        local.migrate_001()
        local.create_logins("reader", "ingestor")
        local.ingest_controls()
        before = local.snapshot()
        fields_before, _, _ = local.discover()
        cma_before = local.run_cma_live_tests()
        for path in MIGRATIONS:
            local.apply(path)
        local.create_logins("operator", "controls", "assurance")
        local.apply(REGISTRY, login="controls")
        local.apply(SEED)
        local.state = {"before": before, "after": local.snapshot(), "fields_before": fields_before,
                       "cma_before": cma_before, "cma_after": local.run_cma_live_tests()}
        yield local
    finally:
        local.close()


def test_existing_control_library_rows_grants_and_constraints_are_unchanged(bank):
    before, after = bank.state["before"], bank.state["after"]
    assert {t: before[t] for t in LIBRARY_TABLES} == {t: after[t] for t in LIBRARY_TABLES}  # every row
    assert before["constraints"] == after["constraints"]
    added = {kind: sorted(set(after[kind]) - set(before[kind])) for kind in ("table_privileges", "column_privileges")}
    assert set(before["table_privileges"]) <= set(after["table_privileges"])
    assert set(before["column_privileges"]) <= set(after["column_privileges"])
    # The only privilege 004 adds on the library: registry maintainers may read rules and their clause links.
    assert {(g, t, p) for g, _, t, p in added["table_privileges"]} == {
        ("bank_controls_admin", "rules", "SELECT"), ("bank_controls_admin", "rule_clauses", "SELECT")}
    assert {(g, t, p) for g, _, t, _c, p in added["column_privileges"]} == {
        ("bank_controls_admin", "rules", "SELECT"), ("bank_controls_admin", "rule_clauses", "SELECT")}
    counts = {table: before[table][0] for table in LIBRARY_TABLES}
    assert counts["bank.rules"] == 9 and counts["bank.rule_clauses"] == 9
    record("existing_path.library_counts_unchanged", counts)


def test_cma_retrieval_passes_before_and_after_the_migrations(bank):
    summary = {}
    for label in ("cma_before", "cma_after"):
        result = bank.state[label]
        assert result.wasSuccessful(), result.failures + result.errors
        assert (result.testsRun, len(result.skipped)) == (5, 0)
        summary[label] = {"run": result.testsRun, "failures": len(result.failures),
                          "errors": len(result.errors), "skipped": len(result.skipped)}
    record("existing_path.cma_live_tests", summary)


def test_rea_discovers_exactly_the_contracted_fields_with_their_types(bank):
    fields, links, rules = bank.discover()
    before = bank.state["fields_before"]
    contract = {row["qualified_field"]: row for row in bank.contract()}
    added = {name: kind for name, kind in fields.items() if name not in before}
    assert {name: kind for name, kind in fields.items() if name in before} == before
    assert set(added) == set(contract)
    assert all(added[name] == contract[name]["pg_type"] for name in added)
    assert all(kind in TYPES for kind in added.values())  # every contracted field survives REA's type filter
    assert not any(name.split(".")[0] in {"operations", "field_contract", "control_implementations"} for name in fields)
    assert set(rules) == {"rule:mobile-cap:v1", "rule:channel-cap:v1"}
    assert rules["rule:mobile-cap:v1"]["definition"] == {"field": "amount_inr", "op": "lte", "value": 100000}
    operational_links = [l for l in links if l["origin"].split(".")[1] not in {t.split(".")[1] for t in LIBRARY_TABLES}]
    record("discovery.library_fields_before", before)
    record("discovery.contracted_fields_added", added)
    record("discovery.rule_parents", {k: {"definition": v["definition"], "checksum": digest(v["definition"])}
                                      for k, v in rules.items()})
    record("discovery.operational_relationships_visible", [l["origin"] + " " + l["relationship"] for l in operational_links])


def test_reader_sees_fields_but_cannot_read_operational_rows(bank):
    with bank.connect() as admin:
        relations = [r["n"] for r in admin.execute("""
            SELECT c.relname AS n FROM pg_class c WHERE c.relnamespace = 'bank'::regnamespace AND c.relkind IN ('r','v')
              AND c.relname <> ALL(%s) ORDER BY 1""", ([t.split(".")[1] for t in LIBRARY_TABLES],))]
        privileges = admin.execute("""
            SELECT table_name || '.' || column_name AS field, privilege_type FROM information_schema.column_privileges
            WHERE grantee = 'synthetic_bank_reader' AND table_schema = 'bank' AND table_name = ANY(%s)""", (relations,)).fetchall()
    assert len(relations) == 20  # 14 tables and 6 views
    assert {p["privilege_type"] for p in privileges} == {"REFERENCES"}
    assert {p["field"] for p in privileges} == {row["qualified_field"] for row in bank.contract()}
    refused = {}
    with bank.connect("reader") as conn:
        for relation in relations + ["bank_assurance.field_contract"]:
            name = relation if "." in relation else f"bank.{relation}"
            with pytest.raises(psycopg.errors.InsufficientPrivilege) as caught:
                conn.execute(f"SELECT 1 FROM {name} LIMIT 1")
            refused[name] = caught.value.diag.message_primary
        assert conn.execute("SELECT count(*) AS n FROM bank.rules").fetchone()["n"] == 9  # library still readable
    record("permissions.reader_row_access", refused)


def test_fields_permitted_for_each_operation(bank):
    with bank.connect("assurance") as conn:
        rows = conn.execute("""
            SELECT o.operation, o.permitted_actions, array_agg(f.qualified_field ORDER BY f.qualified_field) AS fields
            FROM bank_assurance.operations o JOIN bank_assurance.field_contract f USING (operation)
            GROUP BY o.operation, o.permitted_actions ORDER BY o.operation""").fetchall()
    assert len(rows) == 7
    sla = {r["operation"]: r["permitted_actions"] for r in rows if r["operation"].endswith(("_sla", ".sla", "daily_review"))}
    assert sla and all("BLOCK" not in actions for actions in sla.values())
    record("contract.fields_per_operation", {r["operation"]: {"actions": r["permitted_actions"], "fields": r["fields"]} for r in rows})


def test_driver_types_match_the_contract_and_reas_discovered_names(bank):
    fields, _, _ = bank.discover()
    with bank.connect() as admin:
        scales = {f"{r['table_name']}.{r['column_name']}": r["numeric_scale"] for r in admin.execute("""
            SELECT table_name, column_name, numeric_scale FROM information_schema.columns
            WHERE table_schema = 'bank' AND data_type = 'numeric'""")}
    observed = []
    with bank.connect("operator", timezone="UTC") as conn:
        for row in bank.contract():
            relation, column = row["qualified_field"].split(".")
            value = conn.execute(f"SELECT {column} AS v, pg_typeof({column})::text AS t FROM bank.{relation} "
                                 f"WHERE {column} IS NOT NULL ORDER BY 1 LIMIT 1").fetchone()
            assert value is not None, row["qualified_field"]
            assert type(value["v"]).__name__ == row["runtime_type"]
            assert value["t"].split("(")[0] == row["pg_type"] == fields[row["qualified_field"]]
            if row["pg_type"] == "numeric":
                assert scales[row["qualified_field"]] == row["numeric_scale"]
            observed.append({"field": row["qualified_field"], "operation": row["operation"],
                             "rea_discovered_type": fields[row["qualified_field"]], "pg_typeof": value["t"],
                             "driver_type": type(value["v"]).__name__, "example": repr(value["v"]),
                             "null_meaning": row["null_meaning"]})
    record("types.observed", observed)


def test_integer_paise_become_exact_inr_and_reach_both_evaluators(bank):
    channel_cap = trigger("channel-cap")
    results = []
    with bank.connect("operator", timezone="UTC") as conn:
        for payment_id, paise, inr, decision in (("P-0001", 7499999, "74999.99", "NO_MATCH"),
                                                 ("P-0002", 7500000, "75000.00", "NO_MATCH"),
                                                 ("P-0003", 7500001, "75000.01", "MATCH")):
            stored = conn.execute("SELECT amount_paise, amount_inr, pg_typeof(amount_inr)::text AS t FROM bank.payments "
                                  "WHERE payment_id = %s", (payment_id,)).fetchone()
            assert stored["amount_paise"] == paise and type(stored["amount_paise"]) is int
            assert type(stored["amount_inr"]) is Decimal and str(stored["amount_inr"]) == inr
            row = payment_record(conn, payment_id)
            assert both(channel_cap, row) == decision
            results.append({"payment": payment_id, "amount_paise": paise, "amount_inr": repr(stored["amount_inr"]),
                            "pg_type": stored["t"], "channel_cap_trigger": decision})
    fields, _, _ = bank.discover()
    above = group("AND", cond("payments.amount_inr", "GT", 75000))
    at_or_above_next_paisa = group("AND", cond("payments.amount_inr", "GTE", 75000.01))
    exact = analysis.equivalent(above, at_or_above_next_paisa, fields, scales={"payments.amount_inr": 2})
    unscaled = analysis.equivalent(above, at_or_above_next_paisa, fields)
    assert exact.status == analysis.HOLDS and unscaled.status == analysis.FAILS
    record("money.boundaries", {"rows": results, "gt_75000_equiv_gte_75000.01_scale_2": exact.status,
                                "same_without_scale": unscaled.status, "counterexample": repr(unscaled.witness)})


def test_unknown_values_stay_distinct_from_zero_and_false(bank):
    out = {}
    with bank.connect("operator", timezone="UTC") as conn:
        days = lambda a, b: conn.execute("SELECT bank.business_days_after(%s, %s, %s) AS d",
                                         (BANK_ID, a, b)).fetchone()["d"]
        assert days(date(2026, 11, 6), date(2026, 11, 6)) == 0
        assert days(date(2026, 11, 6), date(2026, 11, 10)) == 2       # Fri -> Tue: Mon, Tue
        assert days(date(2026, 10, 1), date(2026, 10, 5)) == 1        # Gandhi Jayanti (Fri) and the weekend skipped
        assert days(date(2027, 12, 30), date(2028, 1, 3)) is None     # beyond the calendar: unknown, not 0
        out["business_days"] = {"same day": 0, "Fri 6 Nov -> Tue 10 Nov 2026": 2,
                                "Thu 1 Oct -> Mon 5 Oct 2026 (holiday)": 1, "30 Dec 2027 -> 3 Jan 2028 (no calendar)": None}

        disputes = {r["dispute_id"]: r["ack_days"] for r in conn.execute("SELECT * FROM bank.card_dispute_sla")}
        assert disputes["D-0001"] == 2 and disputes["D-0002"] == 3
        grievances = {r["grievance_id"]: r for r in conn.execute("SELECT * FROM bank.grievance_sla")}
        assert grievances["G-0001"]["escalation_applicable"] is False and grievances["G-0001"]["escalation_business_days"] is None
        assert grievances["G-0002"]["escalation_business_days"] == 3 and grievances["G-0004"]["escalation_business_days"] == 1
        assert grievances["G-0005"]["ack_business_days"] == 1

        liquidity = {r["business_date"]: r["reviewed_same_business_day"] for r in conn.execute(
            "SELECT * FROM bank.liquidity_review_status WHERE business_date BETWEEN '2026-11-02' AND '2026-11-05'")}
        # 4 Nov: no buffer calculation recorded, so the clause's condition is not established: unknown, not false
        assert liquidity == {date(2026, 11, 2): True, date(2026, 11, 3): False, date(2026, 11, 4): None,
                             date(2026, 11, 5): True}  # 5 Nov reviewed at 23:30 IST, read in a UTC session
        today = conn.execute("SELECT calendar_date AS d, is_business_day AS b FROM bank.business_calendar "
                             "WHERE bank_id = %s AND calendar_date = bank.local_date(now())", (BANK_ID,)).fetchone()
        if today and today["b"]:
            open_day = conn.execute("SELECT reviewed_same_business_day AS v FROM bank.liquidity_review_status "
                                    "WHERE bank_id = %s AND business_date = %s", (BANK_ID, today["d"])).fetchone()
            assert open_day["v"] is None  # today's business date is still open: unknown, not false
            out["liquidity_today_open"] = {str(today["d"]): None}

        charges = {r["prepayment_id"]: (r["charge_rule_applicable"], r["eligible_personal_floating_rate_prepayment_charge_inr"])
                   for r in conn.execute("SELECT * FROM bank.prepayment_charge_check")}
        assert charges == {"PP-0001": (True, Decimal("0.00")), "PP-0002": (True, Decimal("1500.00")),
                           "PP-0003": (False, None)}
        screening = {r["payment_id"]: (r["screening_result"], r["screened"]) for r in conn.execute(
            "SELECT payment_id, screening_result, screened FROM bank.payments WHERE payment_id IN ('P-0008','P-0009')")}
        assert screening == {"P-0008": ("PENDING", False), "P-0009": ("NOT_STARTED", False)}
        disclosure = {r["facility_id"]: r for r in conn.execute("SELECT * FROM bank.loan_disclosure_status")}
        assert disclosure["F-0003"][DISCLOSED.split(".")[1]] is False and disclosure["F-0003"]["kfs_provided"] is False

        rule = trigger("prepayment-charge-block")
        verdicts = {pp: both(rule, view_record(conn, "prepayment_charge_check", "prepayment_id", pp))
                    for pp in ("PP-0001", "PP-0002", "PP-0003")}
        assert verdicts == {"PP-0001": "NO_MATCH", "PP-0002": "MATCH", "PP-0003": "NO_MATCH"}
        assert absent_fields(rule, view_record(conn, "prepayment_charge_check", "prepayment_id", "PP-0003")) == [CHARGE]

        with pytest.raises(psycopg.errors.NotNullViolation), conn.transaction():
            conn.execute("""INSERT INTO bank.payments (bank_id, payment_id, request_key, debit_account_id, beneficiary,
                amount_paise, currency, origin_channel, rail, transaction_scope, screening_result, new_payee, status)
                VALUES (%s,'X-1','x-1','DEMO-001','ext:x',100,'INR','MOBILE','UPI','DOMESTIC',NULL,false,'PENDING')""", (BANK_ID,))
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute("""INSERT INTO bank.payments (bank_id, payment_id, request_key, debit_account_id, beneficiary,
                amount_paise, currency, origin_channel, rail, transaction_scope, screening_result, new_payee, status)
                VALUES (%s,'X-2','x-2','DEMO-001','ext:x',0,'INR','MOBILE','UPI','DOMESTIC','CLEAR',false,'PENDING')""", (BANK_ID,))
    out.update({"escalation_LOW_priority": "applicable=false, value=None", "prepayment": {k: [v[0], repr(v[1])] for k, v in charges.items()},
                "prepayment_trigger": verdicts, "screening": screening})
    record("unknown_vs_zero_false", out)


def test_both_mobile_caps_are_kept_and_90000_falls_between_them(bank):
    mobile, channel = trigger("mobile-cap"), trigger("channel-cap")
    with bank.connect("operator", timezone="UTC") as conn:
        mobile_90k, branch_90k = payment_record(conn, "P-0004"), payment_record(conn, "P-0005")
        at_cap, above_cap = payment_record(conn, "P-0006"), payment_record(conn, "P-0007")
    assert mobile_90k["payments.amount_inr"] == Decimal("90000.00")
    decisions = {
        "P-0004 INR 90,000 mobile": {"channel-cap": both(channel, mobile_90k), "mobile-cap": both(mobile, mobile_90k)},
        "P-0005 INR 90,000 branch": {"channel-cap": both(channel, branch_90k), "mobile-cap": both(mobile, branch_90k)},
        "P-0006 INR 100,000.00 mobile": {"channel-cap": both(channel, at_cap), "mobile-cap": both(mobile, at_cap)},
        "P-0007 INR 100,000.01 mobile": {"channel-cap": both(channel, above_cap), "mobile-cap": both(mobile, above_cap)},
    }
    assert decisions["P-0004 INR 90,000 mobile"] == {"channel-cap": "MATCH", "mobile-cap": "NO_MATCH"}
    assert decisions["P-0005 INR 90,000 branch"] == {"channel-cap": "NO_MATCH", "mobile-cap": "NO_MATCH"}
    assert decisions["P-0006 INR 100,000.00 mobile"]["mobile-cap"] == "NO_MATCH"
    assert decisions["P-0007 INR 100,000.01 mobile"] == {"channel-cap": "MATCH", "mobile-cap": "MATCH"}

    library = {"mobile-cap": Predicate(field="amount_inr", op="lte", value=100000),
               "channel-cap": Predicate(field="amount_inr", op="lte", value=75000)}
    as_number = {k: p.evaluate({"amount_inr": 90000}) for k, p in library.items()}
    as_decimal = {k: p.evaluate({"amount_inr": Decimal("90000.00")}) for k, p in library.items()}
    assert as_number == {"mobile-cap": True, "channel-cap": False}
    assert as_decimal == {"mobile-cap": None, "channel-cap": None}  # CMA's library predicate: a Decimal reads as missing
    no_charge = Predicate(field=CHARGE.split(".")[1], op="eq", value=0)  # and eq needs the exact Python type
    assert no_charge.evaluate({no_charge.field: Decimal("0.00")}) is False and no_charge.evaluate({no_charge.field: 0}) is True
    with bank.connect() as admin:
        caps = {r["rule_id"]: r for r in admin.execute(
            "SELECT * FROM bank_assurance.control_implementations WHERE rule_id IN ('mobile-cap','channel-cap')")}
    assert {r["status"] for r in caps.values()} == {"PENDING"} and caps["mobile-cap"]["scope_statement"] != caps["channel-cap"]["scope_statement"]
    record("mobile_caps", {"triggers": decisions, "library_predicate_int_90000": as_number,
                           "library_predicate_decimal_90000": as_decimal,
                           "library_predicate_eq0_decimal_0.00": False,
                           "scopes": {k: v["scope_statement"] for k, v in caps.items()}})


def test_registry_keeps_every_control_pending_until_all_evidence_exists(bank):
    with bank.connect() as admin:
        rows = {r["rule_id"]: r for r in admin.execute("SELECT * FROM bank_assurance.control_implementations")}
        live = {r["id"]: digest(r["definition"]) for r in admin.execute("SELECT id, definition FROM bank.rules")}
    assert len(rows) == 9 and {r["status"] for r in rows.values()} == {"PENDING"}
    assert all(r["pending_reason"] for r in rows.values())
    # All nine definitions come from the bank's verified live export (2026-12-12); REA's parent checksum format.
    assert {r["definition_source"] for r in rows.values()} == {"LIVE_EXPORT"}
    assert all(rows[k]["definition_sha256"] == live[k] for k in rows)

    evidence = dict(scope_confirmed_by="author@bank", scope_approved_by="approver@bank", baseline_rule_id="b-1",
                    baseline_version=1, baseline_sha256="a" * 64, baseline_author="engineer@bank",
                    bank_test_report_sha256="b" * 64, verified_by="verifier@bank")
    attempts = {
        "no evidence": ("ack-days", {}),
        "user-reported definition": ("grievance-ack", {**evidence, "definition_source": "USER_REPORTED"}),
        "same person confirms and approves scope": ("ack-days", {**evidence, "scope_approved_by": "author@bank"}),
        "verifier is the baseline author": ("ack-days", {**evidence, "verified_by": "engineer@bank"}),
        "no bank test report (P6)": ("ack-days", {**evidence, "bank_test_report_sha256": None}),
    }
    refused = {}
    with bank.connect("controls") as conn:
        for label, (rule, values) in attempts.items():
            assignments = ", ".join(f"{k} = %({k})s" for k in values)
            with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
                conn.execute(f"UPDATE bank_assurance.control_implementations SET status = 'IMPLEMENTED'"
                             f"{', ' + assignments if assignments else ''} WHERE rule_id = %(rule)s", {**values, "rule": rule})
            refused[label] = "CheckViolation"
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute("UPDATE bank.rules SET version = version")
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute("UPDATE bank_assurance.field_contract SET units = units")
    with bank.connect() as admin:
        assert {r["status"] for r in admin.execute("SELECT status FROM bank_assurance.control_implementations")} == {"PENDING"}
    record("registry", {"rows": {k: {"version": r["rule_version"], "source": r["definition_source"],
                                     "definition_sha256": r["definition_sha256"], "operation": r["operation"],
                                     "status": r["status"]} for k, r in sorted(rows.items())},
                        "refused_transitions": refused})


def test_role_boundaries(bank):
    denied = {}
    checks = {
        "operator": ["SELECT 1 FROM bank.rules", "INSERT INTO bank.business_calendar VALUES ('meridian-demo','2030-01-01',true,'x')",
                     "UPDATE bank.loan_products SET kfs_required = kfs_required",
                     "SELECT 1 FROM bank_assurance.control_implementations", "DELETE FROM bank.payments"],
        "ingestor": ["SELECT 1 FROM bank.payments", "SELECT 1 FROM bank_assurance.field_contract"],
        "assurance": ["UPDATE bank_assurance.control_implementations SET status = status", "SELECT 1 FROM bank.payments"],
    }
    for login, statements in checks.items():
        with bank.connect(login) as conn:
            for statement in statements:
                with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
                    conn.execute(statement)
                denied.setdefault(login, []).append(statement)
    with bank.connect("operator") as conn:  # the operator can post (identity column) and the test rolls back
        with conn.transaction():
            conn.execute("""INSERT INTO bank.ledger_entries (bank_id, payment_id, account_id, delta_paise)
                            VALUES (%s, 'P-0011', 'DEMO-010', -1800)""", (BANK_ID,))
            assert conn.execute("SELECT count(*) AS n FROM bank.ledger_entries").fetchone()["n"] == 1
            raise psycopg.Rollback()
        assert conn.execute("SELECT count(*) AS n FROM bank.ledger_entries").fetchone()["n"] == 0
    record("permissions.denied", denied)


def test_illustrative_triggers_validate_against_the_discovered_fields(bank):
    fields, _, _ = bank.discover()
    accepted = {control: rea_validate(trigger(control), fields).validation_status for control in TRIGGERS}
    assert accepted == {control: "PASSED" for control in TRIGGERS}
    hidden = doc(group("AND", cond("payments.amount_paise", "GT", 7500000)))
    codes = {e.error_code for e in rea_validate(hidden, fields).errors}
    assert "UNKNOWN_FIELD" in codes  # amount_paise is not contracted, so REA cannot see it
    assert field_registry(fields).get("payments.amount_inr") is not None
    record("rea_validator", {"illustrative_triggers_accepted": sorted(accepted), "uncontracted_field_rejected": sorted(codes)})


def test_a_loan_sanctioned_before_2026_has_an_unknown_prepayment_charge(bank):
    """Export review: the fee-block applies to loans sanctioned or renewed from 2026-01-01. A pre-2026 loan
    without a recorded renewal is in product scope with an UNKNOWN charge, never assumed in or out of scope."""
    with bank.connect() as admin, admin.transaction(force_rollback=True):
        admin.execute("""INSERT INTO bank.loan_facilities (bank_id, facility_id, customer_id, product_id, purpose,
            rate_type, sanctioned_paise, sanctioned_at, agreement_executed_at, status) VALUES
            (%s,'F-OLD','DEMO-C001','LP-PERSONAL','NON_BUSINESS','FLOATING',1000000,'2025-12-31 23:30+05:30',NULL,'ACTIVE')""",
                      (BANK_ID,))
        admin.execute("""INSERT INTO bank.loan_prepayments (bank_id, prepayment_id, facility_id, amount_paise,
            charge_paise, requested_at, status) VALUES (%s,'PP-OLD','F-OLD',100000,5000,'2026-11-25 10:00+05:30','REQUESTED')""",
                      (BANK_ID,))
        row = admin.execute("""SELECT charge_rule_applicable, eligible_personal_floating_rate_prepayment_charge_inr AS c,
            sanctioned_on FROM bank.prepayment_charge_check WHERE prepayment_id='PP-OLD'""").fetchone()
        assert row["charge_rule_applicable"] is True and row["c"] is None and str(row["sanctioned_on"]) == "2025-12-31"  # IST date, not UTC
        rule = trigger("prepayment-charge-block")
        assert absent_fields(rule, view_record(admin, "prepayment_charge_check", "prepayment_id", "PP-OLD")) == [CHARGE]


def test_library_provenance_is_recorded_apart_from_the_library_and_changes_no_control(bank):
    """Migration 009: export-verified rules and labelled placeholders, without editing library rows or the registry."""
    library_before = bank.snapshot()
    bank.apply(BANK_DIR / "migrations" / "009_library_provenance.sql")
    with bank.connect() as admin:
        rows = admin.execute("""SELECT provenance, object_kind, count(*) AS n FROM bank_assurance.library_provenance
                                GROUP BY 1, 2 ORDER BY 1, 2""").fetchall()
        assert {(r["provenance"], r["object_kind"]): r["n"] for r in rows} == {
            ("EXPORT_VERIFIED", "RULE"): 9, ("SYNTHETIC_PLACEHOLDER", "SYSTEM"): 4,
            ("SYNTHETIC_PLACEHOLDER", "DOCUMENT_VERSION"): 3, ("SYNTHETIC_PLACEHOLDER", "CLAUSE"): 2,
            ("REPOSITORY_FIXTURE_UNCONFIRMED", "CLAUSE"): 1}
        assert admin.execute("SELECT count(*) AS n FROM bank_assurance.control_implementations WHERE status='PENDING'"
                             ).fetchone()["n"] == 9
    assert bank.snapshot() == library_before  # no verified library record or digest was touched
    with bank.connect("assurance") as reader, pytest.raises(psycopg.errors.InsufficientPrivilege):
        reader.execute("DELETE FROM bank_assurance.library_provenance")
    with pytest.raises(psycopg.errors.RaiseException, match="already applied"):
        bank.apply(BANK_DIR / "migrations" / "009_library_provenance.sql")
