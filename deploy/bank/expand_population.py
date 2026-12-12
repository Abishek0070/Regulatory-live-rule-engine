"""Expand the Demo Bank's synthetic population from 24 to 100 customers and 150 customer accounts. Reproducible and
idempotent. Synthetic: every name, balance and status is invented; nothing here describes a real person.

  python deploy/bank/expand_population.py plan                     # offline: the population, its checksum, a summary
  python deploy/bank/expand_population.py apply --confirm-project <ref>   # insert what is missing (login: demo_bank_teammate)
  python deploy/bank/expand_population.py verify                   # read-only: compare the live bank with the plan
No administrator login is used: `apply` writes as demo_bank_teammate and records openings as bank_runtime; reads use
bank_runtime; the sealed-dataset check uses bank_ara when PRISM_NEW_BANK_ARA_URL is set (otherwise it is skipped).

The 24 seeded customers and 24 accounts (DEMO-C001..024, DEMO-001..024) are never touched. 76 new customers
(DEMO-C025..DEMO-C100) hold 126 new accounts (DEMO-025..DEMO-150): 34 hold one, 34 hold two, 8 hold three.
Rows are inserted by the seeding login (demo_bank_teammate, INSERT-only on customers and accounts). The opening
balance of each new account is then recorded by the Demo Bank's own startup (bank_runtime), exactly as for the
seeded accounts: balance = opening + postings, with no ledger entry (ledger postings belong to payments).
Re-running changes nothing: a row that already exists must equal the plan (balances may have moved since), or the run stops.
Everything is derived from SEED by hashing, with no random-number library: the same seed gives the same population.
"""
import argparse
import hashlib
import importlib.util
import json
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def _load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hs = _load("historical_samples", "deploy/bank/historical_samples.py")
draw, pick = hs.draw, hs.pick

BANK_ID = "meridian-demo"
VERSION = "1"
SEED = 20261201
FIRST_CUSTOMER, LAST_CUSTOMER = 25, 100
FIRST_ACCOUNT, LAST_ACCOUNT = 25, 150
SEEDED = {"customers": 24, "accounts": 24}
LOCK = f"{BANK_ID}:population-expansion"

FIRST = ("Aadhya", "Advait", "Alok", "Amara", "Anika", "Arnav", "Bhavna", "Chaitra", "Charu", "Darshan", "Devika",
         "Eshaan", "Farhan", "Gauri", "Harsh", "Hemant", "Indira", "Isha", "Jaya", "Kavya", "Kunal", "Lakshmi",
         "Madhav", "Manya", "Mohan", "Naina", "Nikhil", "Omkar", "Pallavi", "Pranav", "Qadir", "Radhika", "Rahul",
         "Rhea", "Sahil", "Samira", "Sanjay", "Shreya", "Siddharth", "Sneha", "Suhana", "Tanvi", "Uday", "Vaani",
         "Varun", "Veda", "Yash", "Zoya", "Imran", "Gopal", "Anwar", "Preeti", "Jatin", "Rukmini", "Tejas", "Uma")
LAST = ("Agarwal", "Banerjee", "Chandra", "Desai", "Dutta", "Fernandes", "Gill", "Hegde", "Iyengar", "Jain", "Kamat",
        "Khan", "Kulkarni", "Lal", "Malhotra", "Menon", "Mishra", "Naidu", "Pillai", "Prasad", "Qureshi", "Reddy",
        "Saxena", "Sethi", "Sinha", "Srinivasan", "Thakur", "Trivedi", "Upadhyay", "Venkat", "Verma", "Wagh",
        "Yadav", "Zaveri", "D'Souza", "Bhatt", "Chopra", "Dhawan", "Ganguly", "Pandey")
BUSINESS_HEAD = ("Lotus", "Harbour", "Summit", "Cedar", "Saffron", "Indigo", "Monsoon", "Granite", "Peacock", "Riverside",
                 "Zenith", "Tamarind", "Juniper", "Beacon", "Coral", "Ember", "Maple", "Orchid", "Quartz", "Willow")
BUSINESS_TAIL = {"SOLE_PROPRIETOR": ("Traders", "Stores", "Tailors", "Studio", "Repairs", "Catering"),
                 "PARTNERSHIP": ("& Sons", "Associates", "Brothers", "Partners"),
                 "COMPANY": ("Logistics Pvt Ltd", "Foods Pvt Ltd", "Textiles Pvt Ltd", "Labs Pvt Ltd", "Exports Pvt Ltd",
                             "Software Pvt Ltd")}
# Customer mix of the 76 new customers (exact counts, placed by hash order).
TYPES = (("INDIVIDUAL", 58), ("SOLE_PROPRIETOR", 8), ("PARTNERSHIP", 4), ("COMPANY", 6))
KYC = (("FULL", 60), ("MINIMUM", 7), ("PENDING", 5), ("EXPIRED", 4))
HOLDINGS = {1: 34, 2: 34, 3: 8}  # customers with 1, 2 and 3 accounts: 76 customers, 126 accounts
FROZEN_ACCOUNTS = 3
# Balance bands in whole rupees, by (segment, product): (low, high, weight).
BANDS = {("RETAIL", "SAVINGS"): ((10_000, 50_000, 22), (50_000, 200_000, 40), (200_000, 600_000, 26), (600_000, 1_500_000, 12)),
         ("RETAIL", "CURRENT"): ((25_000, 150_000, 40), (150_000, 600_000, 40), (600_000, 1_800_000, 20)),
         ("SME", "CURRENT"): ((100_000, 500_000, 25), (500_000, 2_500_000, 40), (2_500_000, 8_000_000, 25),
                              (8_000_000, 25_000_000, 10)),
         ("SME", "SAVINGS"): ((50_000, 250_000, 50), (250_000, 1_000_000, 50))}


def ranked(keys, tag):
    """The keys ordered by a hash of (tag, key): a fixed, seed-derived permutation."""
    return sorted(keys, key=lambda k: draw(SEED, k, tag))


def exact(mix, ids, tag):
    """Assign `mix` ((value, count), ...) to `ids` so each value appears exactly `count` times, placed by hash order."""
    values = [v for v, n in mix for _ in range(n)]
    assert len(values) == len(ids)
    return dict(zip(ranked(ids, tag), values))


def population():
    ids = list(range(FIRST_CUSTOMER, LAST_CUSTOMER + 1))
    types, kyc = exact(TYPES, ids, "type"), exact(KYC, ids, "kyc")
    taken, customers = set(), []
    for n in ids:
        kind = types[n]
        if kind == "INDIVIDUAL":
            for attempt in range(1000):
                name = f"{FIRST[draw(SEED, n, f'first{attempt}') % len(FIRST)]} {LAST[draw(SEED, n, f'last{attempt}') % len(LAST)]}"
                if name not in taken:
                    break
        else:
            for attempt in range(1000):
                name = (f"{BUSINESS_HEAD[draw(SEED, n, f'head{attempt}') % len(BUSINESS_HEAD)]} "
                        f"{BUSINESS_TAIL[kind][draw(SEED, n, f'tail{attempt}') % len(BUSINESS_TAIL[kind])]}")
                if name not in taken:
                    break
        taken.add(name)
        status = kyc[n]
        chance = {"FULL": 97, "MINIMUM": 30, "PENDING": 0, "EXPIRED": 55}[status]  # percent with a verified PAN
        customers.append({"customer_id": f"DEMO-C{n:03d}", "display_name": name, "customer_type": kind,
                          "segment": "RETAIL" if kind == "INDIVIDUAL" else "SME", "kyc_status": status,
                          "pan_verified": draw(SEED, n, "pan") % 100 < chance})
    # Holdings: businesses hold more accounts than individuals; the hash breaks ties.
    score = {c["customer_id"]: (0 if c["segment"] == "SME" else 1, draw(SEED, c["customer_id"], "holdings"))
             for c in customers}
    order = sorted(score, key=score.get)
    holdings = {cid: count for cid, count in zip(order, [3] * HOLDINGS[3] + [2] * HOLDINGS[2] + [1] * HOLDINGS[1])}
    accounts = []
    for c in customers:  # first account of each customer: its primary product
        primary = "SAVINGS" if c["customer_type"] == "INDIVIDUAL" else "CURRENT"
        accounts.append({"customer_id": c["customer_id"], "product": primary, "rank": 1})
    extras = []
    for c in customers:
        for rank in range(2, holdings[c["customer_id"]] + 1):
            other = {"INDIVIDUAL": (("SAVINGS", 55), ("CURRENT", 45)), "": (("CURRENT", 60), ("SAVINGS", 40))}[
                "INDIVIDUAL" if c["customer_type"] == "INDIVIDUAL" else ""]
            extras.append({"customer_id": c["customer_id"], "rank": rank,
                           "product": pick(other, draw(SEED, c["customer_id"], f"product{rank}"))})
    accounts += extras
    assert len(accounts) == LAST_ACCOUNT - FIRST_ACCOUNT + 1
    segment = {c["customer_id"]: c["segment"] for c in customers}
    frozen = set(ranked(range(len(accounts)), "frozen")[:FROZEN_ACCOUNTS])
    for i, a in enumerate(accounts):
        a["account_id"] = f"DEMO-{FIRST_ACCOUNT + i:03d}"
        bands = BANDS[(segment[a["customer_id"]], a["product"])]
        band = pick([((lo, hi), w) for lo, hi, w in bands], draw(SEED, a["account_id"], "band"))
        rupees = band[0] + draw(SEED, a["account_id"], "rupees") % (band[1] - band[0])
        a["balance_paise"] = rupees * 100 + draw(SEED, a["account_id"], "paise") % 100
        a["frozen"] = i in frozen
    return customers, accounts


def canonical(customers, accounts):
    lines = [json.dumps(["C", *(c[k] for k in ("customer_id", "display_name", "customer_type", "segment", "kyc_status",
                                              "pan_verified"))], separators=(",", ":")) for c in customers]
    lines += [json.dumps(["A", *(a[k] for k in ("account_id", "customer_id", "product", "balance_paise", "frozen"))],
                         separators=(",", ":")) for a in accounts]
    return hashlib.sha256(("\n".join(lines) + "\n").encode()).hexdigest()


def summary(customers, accounts):
    from collections import Counter
    return {"version": VERSION, "seed": SEED, "customers": len(customers), "accounts": len(accounts),
            "sha256": canonical(customers, accounts),
            "customer_type": dict(Counter(c["customer_type"] for c in customers)),
            "segment": dict(Counter(c["segment"] for c in customers)),
            "kyc_status": dict(Counter(c["kyc_status"] for c in customers)),
            "pan_verified": dict(Counter(c["pan_verified"] for c in customers)),
            "product": dict(Counter(a["product"] for a in accounts)),
            "accounts_per_customer": dict(sorted(Counter(Counter(a["customer_id"] for a in accounts).values()).items())),
            "frozen": sum(a["frozen"] for a in accounts),
            "balance_inr": {"min": min(a["balance_paise"] for a in accounts) / 100,
                            "max": max(a["balance_paise"] for a in accounts) / 100,
                            "total": sum(a["balance_paise"] for a in accounts) / 100},
            "accounts_under_inr_25000": sum(a["balance_paise"] < 2_500_000 for a in accounts)}


# ---- Live bank --------------------------------------------------------------------------------------------------

def apply(conn, customers, accounts):
    """Insert what is missing, in one transaction. A row already present must equal the plan on every column that
    cannot change after creation (balances and the frozen flag legitimately move), otherwise nothing is written."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (LOCK,))
    have_c = {r["customer_id"]: r for r in conn.execute("SELECT * FROM bank.customers WHERE bank_id=%s", (BANK_ID,))}
    have_a = {r["account_id"]: r for r in conn.execute("SELECT * FROM bank.accounts WHERE bank_id=%s", (BANK_ID,))}
    for c in customers:
        row = have_c.get(c["customer_id"])
        if row and any(row[k] != c[k] for k in ("display_name", "customer_type", "segment", "kyc_status", "pan_verified")):
            raise ValueError(f"{c['customer_id']} exists and differs from the plan: nothing was changed")
    for a in accounts:
        row = have_a.get(a["account_id"])
        if row and (row["customer_id"], row["product"]) != (a["customer_id"], a["product"]):
            raise ValueError(f"{a['account_id']} exists and differs from the plan: nothing was changed")
    added = {"customers": 0, "accounts": 0}
    for c in customers:
        if c["customer_id"] not in have_c:
            conn.execute("""INSERT INTO bank.customers (bank_id, customer_id, display_name, customer_type, segment,
                            kyc_status, pan_verified) VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                         (BANK_ID, *(c[k] for k in ("customer_id", "display_name", "customer_type", "segment",
                                                    "kyc_status", "pan_verified"))))
            added["customers"] += 1
    for a in accounts:
        if a["account_id"] not in have_a:
            conn.execute("""INSERT INTO bank.accounts (bank_id, account_id, customer_id, product, balance_paise, frozen)
                            VALUES (%s,%s,%s,%s,%s,%s)""",
                         (BANK_ID, *(a[k] for k in ("account_id", "customer_id", "product", "balance_paise", "frozen"))))
            added["accounts"] += 1
    return added


def operational(conn):
    """What the expansion must not change, as bank_runtime can read it: payments, ledger, decisions and the seeded rows."""
    return dict(conn.execute("""SELECT
      (SELECT count(*) FROM bank.payments) AS payments,
      (SELECT md5(coalesce(string_agg(payment_id || status || amount_paise, ',' ORDER BY payment_id), '')) FROM bank.payments) AS payments_md5,
      (SELECT count(*) FROM bank.ledger_entries) AS ledger_entries,
      (SELECT md5(coalesce(string_agg(entry_id || account_id || delta_paise, ',' ORDER BY entry_id), '')) FROM bank.ledger_entries) AS ledger_md5,
      (SELECT count(*) FROM bank.regulatory_decisions) AS decisions,
      (SELECT md5(coalesce(string_agg(t::text, '|' ORDER BY customer_id), '')) FROM bank.customers t
        WHERE bank_id = %(b)s AND customer_id ~ '^DEMO-C0(0[1-9]|1[0-9]|2[0-4])$') AS seeded_customers_md5,
      (SELECT md5(coalesce(string_agg(account_id || customer_id || product || frozen::text, '|' ORDER BY account_id), ''))
         FROM bank.accounts WHERE bank_id = %(b)s AND account_id ~ '^DEMO-0(0[1-9]|1[0-9]|2[0-4])$') AS seeded_accounts_md5""",
                              {"b": BANK_ID}).fetchone())


def sealed_history(conn):
    """The sealed dataset's identity (needs ARA's read-only login, the only one granted bank.historical_datasets)."""
    row = conn.execute("""SELECT sha256 || ':' || row_count AS history FROM bank.historical_datasets WHERE bank_id = %s
                          AND dataset_id = 'HIST-90D-20261130-S20261130'""", (BANK_ID,)).fetchone()
    return row["history"] if row else None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("action", choices=["plan", "apply", "verify"])
    parser.add_argument("--confirm-project")
    args = parser.parse_args(argv)
    customers, accounts = population()
    if args.action == "plan":
        print(json.dumps(summary(customers, accounts), indent=2))
        return
    pp = _load("provision_pooler", "deploy/bank/provision_pooler.py")
    values = pp.settings()
    pp.project(values)
    if args.action == "apply" and args.confirm_project != pp.PROJECT:
        raise SystemExit("refused: pass --confirm-project with the Prism-DemoBank project ref")
    # No administrator login: identity through a restricted read login, state through bank_runtime (SELECT on the
    # operational tables), the sealed dataset through bank_ara when that login is configured, writes as the seeder.
    out = {"plan_sha256": canonical(customers, accounts), "identity_checked_as": pp.verify_project_identity(values),
           "before": read_only(pp, values, operational)}
    out["history_before"] = read_only(pp, values, sealed_history, "bank_ara")
    if args.action == "apply":
        with closing(pp.open_verified(pp.login_dsn("demo_bank_teammate", values))) as seeder:
            with seeder:  # one transaction, committed on exit
                out["inserted_as"] = seeder.execute("SELECT current_user AS u").fetchone()["u"]
                out["added"] = apply(seeder, customers, accounts)
        out["openings_recorded_by"] = open_accounts(pp, values)
    out["after"] = read_only(pp, values, operational)
    out["history_after"] = read_only(pp, values, sealed_history, "bank_ara")
    out["operational_unchanged"] = out["before"] == out["after"] and out["history_before"] == out["history_after"]
    out["population"] = read_only(pp, values, lambda c: population_state(c, customers, accounts))
    print(json.dumps(out, indent=2, default=str))


def read_only(pp, values, work, role="bank_runtime"):
    """Run a read-only query as a restricted login; None if that optional login is not configured."""
    try:
        dsn = pp.login_dsn(role, values)
    except pp.Refused:
        if role == "bank_runtime":
            raise
        return None
    with closing(pp.open_verified(dsn)) as conn:
        conn.read_only = True
        return work(conn)


def open_accounts(pp, values):
    """The Demo Bank's own startup, as bank_runtime: records each new account's opening balance (once)."""
    from demo_bank.service import Bank
    dsn = pp.login_dsn("bank_runtime", values)
    Bank(dsn, tenant="prism-demobank", instance_id="bank-smoke", public_key="")
    return "bank_runtime"


def population_state(conn, customers, accounts):
    """Read-only comparison of the live bank with the plan, and the reconciliation of every account."""
    one = lambda q, *p: conn.execute(q, p).fetchone()
    live_c = {r["customer_id"]: r for r in conn.execute("SELECT * FROM bank.customers WHERE bank_id=%s", (BANK_ID,))}
    live_a = {r["account_id"]: r for r in conn.execute("SELECT * FROM bank.accounts WHERE bank_id=%s", (BANK_ID,))}
    openings = {r["account_id"]: r["opening_paise"] for r in conn.execute(
        "SELECT account_id, opening_paise FROM bank.account_openings WHERE bank_id=%s", (BANK_ID,))}
    cols = ("display_name", "customer_type", "segment", "kyc_status", "pan_verified")
    moved = {r["account_id"] for r in conn.execute("SELECT DISTINCT account_id FROM bank.ledger_entries WHERE bank_id=%s",
                                                   (BANK_ID,))}
    return {
        "customers": len(live_c) - 1,  # without BANK-SELF
        "customer_accounts": len(live_a) - 1,  # without BANK-CLEARING
        "plan_customers_match": all(c["customer_id"] in live_c and all(live_c[c["customer_id"]][k] == c[k] for k in cols)
                                    for c in customers),
        "plan_accounts_match": all(a["account_id"] in live_a and (live_a[a["account_id"]]["customer_id"],
                                   live_a[a["account_id"]]["product"]) == (a["customer_id"], a["product"]) for a in accounts),
        "new_openings_equal_plan": all(openings.get(a["account_id"]) == a["balance_paise"] for a in accounts
                                       if a["account_id"] not in moved),
        "accounts_without_opening": sum(a not in openings for a in live_a),
        "balances_paise": one("SELECT coalesce(sum(balance_paise),0)::bigint AS n FROM bank.accounts WHERE bank_id=%s",
                              BANK_ID)["n"],
        "openings_paise": sum(openings.values()),
        "account_mismatches": one("""SELECT count(*) AS n FROM bank.accounts a JOIN bank.account_openings o
              USING (bank_id, account_id) WHERE a.bank_id=%s AND a.balance_paise <>
              o.opening_paise + coalesce((SELECT sum(delta_paise) FROM bank.ledger_entries l WHERE (l.bank_id, l.account_id)
              = (a.bank_id, a.account_id)), 0) + coalesce((SELECT sum(delta_paise) FROM bank.adjustment_entries j
              WHERE (j.bank_id, j.account_id) = (a.bank_id, a.account_id)), 0)""", BANK_ID)["n"],
        "unbalanced_payments": one("""SELECT count(*) AS n FROM (SELECT payment_id FROM bank.ledger_entries WHERE bank_id=%s
              GROUP BY payment_id HAVING sum(delta_paise) <> 0 OR count(*) <> 2) x""", BANK_ID)["n"],
        "orphan_accounts": one("""SELECT count(*) AS n FROM bank.accounts a WHERE NOT EXISTS (SELECT FROM bank.customers c
              WHERE (c.bank_id, c.customer_id) = (a.bank_id, a.customer_id))""")["n"]}


if __name__ == "__main__":
    main()
