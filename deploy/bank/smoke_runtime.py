"""Connect the existing Demo Bank application to Prism-DemoBank (project eyvdemzaiaqxlanjmmas) and smoke-test it.

Uses only the restricted bank_runtime login (PRISM_NEW_BANK_RUNTIME_URL) for the application, through the Session
Pooler with verify-full. No administrator login is needed: identity is checked through a restricted read login and reconciliation is the bank's own.
Bank() runs its own supported startup (bootstrap: clearing account and opening balances, recorded once).
No ARA release is followed. Payments need an enrolled instance (the bank holds everything until then). The smoke
test enrolls its own instance, `bank-smoke`, STANDALONE (the bank's baseline only, no ARA key or credential), so
`bank-main` stays unenrolled for the explicit ARA-record enrollment later. A standalone enrollment is permanent
for its instance (append-only journal).

  python deploy/bank/smoke_runtime.py            # read-only: startup, retrieval, restart persistence
  python deploy/bank/smoke_runtime.py --pay N    # also N controlled synthetic payments (writes real rows to
                                                 # the bank database; keys are deterministic, so re-running is idempotent)
"""
import argparse
import importlib.util
import json
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("provision_pooler", ROOT / "deploy/bank/provision_pooler.py")
pp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pp)

from demo_bank.service import Bank, PaymentRequest  # noqa: E402

INSTANCE = "bank-smoke"
TABLES = ("customers", "accounts", "payments", "ledger_entries", "account_openings", "operation_requests",
          "regulatory_decisions", "loan_facilities", "grievances")


def counts(dsn):
    with closing(pp.open_verified(dsn)) as db:
        return {t: db.execute(f"SELECT count(*) AS n FROM bank.{t}").fetchone()["n"] for t in TABLES}


def batch(n):
    """Deterministic, labelled synthetic domestic instructions between seeded demo accounts."""
    senders = ("DEMO-001", "DEMO-002", "DEMO-003", "DEMO-004", "DEMO-005", "DEMO-006")
    receivers = ("DEMO-007", "DEMO-008", "DEMO-009", "DEMO-010")
    for i in range(n):
        yield PaymentRequest(request_key=f"p9-supabase-smoke-{i:04d}-synthetic", debit_account_id=senders[i % 6],
                             beneficiary=receivers[i % 4], amount_inr=f"{100 + 25 * (i % 8)}.00", rail="IMPS",
                             origin_channel="MOBILE", screening_result="CLEAR")


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--pay", type=int, default=0)
    args = parser.parse_args(argv)
    values = pp.settings()
    pp.project(values)
    report_identity = pp.verify_project_identity(values)  # a restricted read login, never the administrator
    dsn = pp.login_dsn("bank_runtime", values)  # verify_dsn: pinned pooler, <role>.<ref>, verify-full
    report = {"target": pp.PROJECT, "identity_checked_as": report_identity, "before": counts(dsn)}
    bank = Bank(dsn, tenant="prism-demobank", instance_id=INSTANCE, public_key="")  # supported startup
    if args.pay and bank.crel.unenrolled:
        report["enrollment"] = bank.enroll(enrolled_by="smoke-test: standalone, synthetic")["mode"]
    report["after_startup"] = counts(dsn)
    with closing(pp.open_verified(dsn)) as db:
        report["runtime_role_reads"] = {
            "current_user": db.execute("SELECT current_user AS u").fetchone()["u"],
            "accounts": db.execute("SELECT count(*) AS n FROM bank.accounts WHERE bank_id='meridian-demo'").fetchone()["n"]}
    receipts = [bank.payment(r) for r in batch(args.pay)]
    if receipts:
        report["payments"] = {"submitted": len(receipts),
                              "status": {s: sum(r["status"] == s for r in receipts) for s in {r["status"] for r in receipts}},
                              "outcome": {s: sum(r["outcome"] == s for r in receipts) for s in {r["outcome"] for r in receipts}},
                              "enforced": sorted({r["enforced"] for r in receipts})}
        replay = bank.payment(next(batch(1)))
        report["idempotent_replay"] = bool(replay.get("idempotent_replay"))
        try:
            bank.payment(PaymentRequest(request_key="p9-supabase-smoke-0000-synthetic", debit_account_id="DEMO-001",
                                        beneficiary="DEMO-007", amount_inr="999.00"))
            report["different_details_refused"] = False
        except ValueError:
            report["different_details_refused"] = True
    mid = counts(dsn)
    restarted = Bank(dsn, tenant="prism-demobank", instance_id=INSTANCE, public_key="")  # a new process
    report["restart"] = {"counts_unchanged": counts(dsn) == mid, "replay_survives": bool(receipts) and bool(
        restarted.payment(next(batch(1))).get("idempotent_replay"))} if receipts else {"counts_unchanged": counts(dsn) == mid}
    report["after"] = counts(dsn)
    report["reconciliation"] = bank.ledger_check()  # the bank's own reconciliation, as bank_runtime
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
