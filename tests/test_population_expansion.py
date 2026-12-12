"""The 100-customer, 150-account Demo Bank population: reproducible, idempotent, reconciled, usable by the live
traffic generator. Pure checks need no database; the rest run on a disposable bank cluster (PRISM_BANK_TEST_ADMIN_URL)."""
import importlib.util
import random
import secrets
from collections import Counter
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from demo_bank.service import Bank, LiveTraffic
from tests.bank_local import ACCESS, ADJUSTMENTS, BANK_ID, ENFORCEMENT, HISTORY, JOURNAL, MIGRATIONS, SEED, LocalBank

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("expand_population", ROOT / "deploy/bank/expand_population.py")
ep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ep)
PINNED = "8dc8ee9bc7d48b3cee0e534a814610f7d1926e8dc491b5d7fc2774d359276e03"


def test_the_plan_is_reproducible_and_realistically_distributed():
    customers, accounts = ep.population()
    assert (customers, accounts) == ep.population() and ep.canonical(customers, accounts) == PINNED
    assert len(customers) == 76 and len(accounts) == 126  # 24 + 76 = 100 customers, 24 + 126 = 150 accounts
    assert len({c["customer_id"] for c in customers}) == 76 and len({c["display_name"] for c in customers}) == 76
    assert [a["account_id"] for a in accounts] == [f"DEMO-{n:03d}" for n in range(25, 151)]
    per_customer = Counter(Counter(a["customer_id"] for a in accounts).values())
    assert per_customer == {1: 34, 2: 34, 3: 8}
    assert {c["customer_type"] for c in customers} == {"INDIVIDUAL", "SOLE_PROPRIETOR", "PARTNERSHIP", "COMPANY"}
    assert Counter(c["kyc_status"] for c in customers) == {"FULL": 60, "MINIMUM": 7, "PENDING": 5, "EXPIRED": 4}
    assert {True, False} == {c["pan_verified"] for c in customers}
    assert not any(c["pan_verified"] for c in customers if c["kyc_status"] == "PENDING")
    assert all((c["segment"] == "RETAIL") == (c["customer_type"] == "INDIVIDUAL") for c in customers)
    assert {"SAVINGS", "CURRENT"} == {a["product"] for a in accounts} and sum(a["frozen"] for a in accounts) == 3
    assert all(1_000_000 <= a["balance_paise"] < 3_000_000_000 for a in accounts)
    assert any(a["balance_paise"] < 2_500_000 for a in accounts) and any(a["balance_paise"] > 1_000_000_000 for a in accounts)


@pytest.fixture(scope="module")
def pbank():
    local = LocalBank()
    try:
        local.migrate_001()
        local.create_logins("reader", "ingestor")
        local.ingest_controls()
        for path in (*MIGRATIONS, ENFORCEMENT, JOURNAL, ADJUSTMENTS, ACCESS):
            local.apply(path)
        local.create_logins("operator", "assurance")
        local.apply(SEED)
        local.apply(HISTORY)
        with local.connect() as admin:
            local.passwords["pseed"] = secrets.token_urlsafe(18)
            admin.execute(sql.SQL("CREATE ROLE p3_bank_pseed LOGIN PASSWORD {} IN ROLE synthetic_bank_seeder").format(
                sql.Literal(local.passwords["pseed"])))
        yield local
    finally:
        with local.connect() as admin:
            admin.execute("DROP ROLE IF EXISTS p3_bank_pseed")
        local.close()


def test_expansion_is_applied_by_the_seeder_reconciled_idempotent_and_leaves_existing_data_alone(pbank):
    customers, accounts = ep.population()
    bank = Bank(pbank.dsn("operator"), tenant="population-test", instance_id="pop-test", public_key="")
    before_check = bank.ledger_check()
    with pbank.connect() as admin:
        before = ep.operational(admin)
        assert admin.execute("SELECT count(*) AS n FROM bank.customers WHERE customer_id <> 'BANK-SELF'").fetchone()["n"] == 24
    with pbank.connect("pseed") as seeder, seeder.transaction():
        assert ep.apply(seeder, customers, accounts) == {"customers": 76, "accounts": 126}
    Bank(pbank.dsn("operator"), tenant="population-test", instance_id="pop-test", public_key="")  # startup records openings
    with pbank.connect() as admin:
        state = ep.population_state(admin, customers, accounts)
        assert ep.operational(admin) == before  # seeded rows, payments, ledger and decisions untouched
    assert state["customers"] == 100 and state["customer_accounts"] == 150
    assert state["plan_customers_match"] and state["plan_accounts_match"] and state["new_openings_equal_plan"]
    assert state["accounts_without_opening"] == 0 and state["account_mismatches"] == 0 and state["orphan_accounts"] == 0
    assert state["balances_paise"] == state["openings_paise"] == 4_800_000_000 + sum(a["balance_paise"] for a in accounts)
    assert bank.ledger_check()["balanced"] and before_check["balanced"]
    with pbank.connect("pseed") as seeder, seeder.transaction():  # idempotent: a second run adds nothing
        assert ep.apply(seeder, customers, accounts) == {"customers": 0, "accounts": 0}
    with pbank.connect("pseed") as seeder:  # the seeding login can insert but not rewrite or remove
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            seeder.execute("UPDATE bank.accounts SET balance_paise = 0")


def test_a_row_that_differs_from_the_plan_stops_the_run_without_writing(pbank):
    customers, accounts = ep.population()
    changed = [{**customers[0], "kyc_status": "EXPIRED" if customers[0]["kyc_status"] != "EXPIRED" else "FULL"}, *customers[1:]]
    with pbank.connect("pseed") as seeder, seeder.transaction():
        with pytest.raises(ValueError, match="differs from the plan"):
            ep.apply(seeder, changed, accounts)


def test_the_live_traffic_generator_draws_from_the_whole_expanded_population(pbank):
    bank = Bank(pbank.dsn("operator"), tenant="population-test", instance_id="pop-test", public_key="")
    listed = bank.accounts()
    assert len(listed) == 150 and {"DEMO-025", "DEMO-150"} <= {a["account_id"] for a in listed}
    traffic = LiveTraffic(bank, rng=random.Random(7))
    debits = {traffic.request().debit_account_id for _ in range(3000)}
    frozen = {a["account_id"] for a in listed if a["frozen"]}
    assert len(frozen) >= 3 and not debits & frozen  # a frozen account never originates generated traffic
    assert len(debits) > 120 and len([d for d in debits if int(d.split("-")[1]) > 24]) > 100
