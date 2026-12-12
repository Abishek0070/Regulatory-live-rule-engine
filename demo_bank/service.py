"""Demo Bank operations on the P3 bank schema (PostgreSQL): payments, ledger, idempotency,
reconciliation, continuous synthetic traffic and views (ported from the backup's SQLite bank, P6).

Every payment passes through payment(), the bank's single entry point for payment.release:

1. Idempotency. One row per request key in bank.operation_requests holds the fingerprint of the
   customer's instruction. A different instruction under a used key is refused. A final request
   (SETTLED, REJECTED_REGULATORY, DECLINED) returns its stored receipt (idempotent_replay); only a
   HELD request is evaluated again, under the rules in force at the retry.
2. Input. A complete instruction is written to bank.payments and read back with the paying
   customer through the same join ARA's history uses, so generated columns (amount_inr, screened)
   are the bank's own values. An instruction without a screening result is kept out of
   bank.payments (its columns are NOT NULL) and evaluated with the field missing.
3. Regulatory decision. The Central Regulatory Enforcement Layer (enforcement.py) decides locally on
   engine-v1 or engine-v2. BLOCK: REJECTED_REGULATORY, final, no money moves. HOLD: HELD, nothing
   posted, retryable. ALERT: the alert is recorded and the bank's own checks still run.
4. Bank checks, after an ALLOW or ALERT outcome: a frozen account holds the payment (bank hold,
   retryable); insufficient balance declines it (final).
5. Settlement: a double-entry posting in the same transaction as the decision and its alerts:
   debit the customer, credit the internal beneficiary or the bank's clearing account.

Decisions and alerts are append-only. An alert is unique per (request, rule, version, action index),
so a retry never raises it twice. Nothing here sends a transaction or customer record to ARA.

Enrollment and the enforcement journal (bank migration 006). bank.enforcement_journal is the instance's append-only,
hash-linked record of its explicit enrollment and of every outstanding refusal and obligation; it is written in the
same transaction as bank.enforcement_state, by diffing what the saved state holds against what the journal lists.
An entry is closed only with the signed evidence the state rests on, and never while a recovery is pending. A Bank
that is not enrolled writes no state and holds every operation until enroll(). See
docs/demo-bank-state-recovery.md.
"""
import asyncio
from contextlib import contextmanager, suppress
from decimal import Decimal
import hashlib
import json
import logging
from pathlib import Path
import random
import secrets
import threading
import time
from typing import Literal

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from .ara_link import AraLink
from .engines import bank_engines
from .enforcement import Enforcement, digest, valid_key

BASELINE = Path(__file__).with_name("baseline.json")
BANK_ID = "meridian-demo"
OPERATION = "payment.release"
CLEARING = "BANK-CLEARING"
FINAL = ("SETTLED", "REJECTED_REGULATORY", "DECLINED")
FIELDS = """p.amount_inr AS "payments.amount_inr", p.origin_channel AS "payments.origin_channel",
    p.transaction_scope AS "payments.transaction_scope", p.screened AS "payments.screened",
    p.screening_result AS "payments.screening_result", p.currency AS "payments.currency", p.rail AS "payments.rail",
    p.new_payee AS "payments.new_payee", c.segment AS "customers.segment", c.kyc_status AS "customers.kyc_status",
    c.pan_verified AS "customers.pan_verified\""""
JOIN = """FROM bank.payments p
    JOIN bank.accounts a ON (a.bank_id, a.account_id) = (p.bank_id, p.debit_account_id)
    JOIN bank.customers c ON (c.bank_id, c.customer_id) = (a.bank_id, a.customer_id)"""
log = logging.getLogger("demo_bank")


class PaymentRequest(BaseModel):
    """A customer's payment instruction. screening_result None: the screening service has not supplied a
    result yet (missing live input, D2); a retry with the result is evaluated again."""
    model_config = ConfigDict(extra="forbid")
    request_key: str = Field(pattern=r"^[A-Za-z0-9_-]{16,100}$")
    debit_account_id: str = Field(min_length=1, max_length=64)
    beneficiary: str = Field(min_length=1, max_length=120)
    amount_inr: Decimal = Field(gt=0, le=Decimal("10000000"), max_digits=12, decimal_places=2)
    currency: str = Field(default="INR", pattern=r"^[A-Z]{3}$")
    origin_channel: Literal["MOBILE", "INTERNET", "BRANCH", "ATM", "API"] = "MOBILE"
    rail: Literal["UPI", "IMPS", "NEFT", "RTGS", "SWIFT", "INTERNAL", "CASH"] = "UPI"
    transaction_scope: Literal["DOMESTIC", "INTERNATIONAL"] = "DOMESTIC"
    screening_result: Literal["NOT_STARTED", "PENDING", "CLEAR", "HIT"] | None = "CLEAR"
    new_payee: bool = False


def payment_id_for(bank_id, request_key):
    return "PAY-" + hashlib.sha256(f"{bank_id}:{request_key}".encode()).hexdigest()[:20].upper()


def load_baseline(path=BASELINE):
    return json.loads(Path(path).read_text())


GENESIS = "0" * 64
REFUSAL_KINDS, OBLIGATION_KINDS = ("REFUSAL_RECORDED", "REFUSAL_CLEARED"), ("OBLIGATION_RECORDED", "OBLIGATION_CLOSED")


def journal_hash(previous_hash, seq, kind, ref, body):
    return digest({"previous_hash": previous_hash, "seq": seq, "kind": kind, "ref": ref, "body": body})


def journal_rows(db, bank_id, instance_id):
    return db.execute("""SELECT seq, kind, ref, body, previous_hash, entry_hash FROM bank.enforcement_journal
                         WHERE bank_id=%s AND instance_id=%s ORDER BY seq""", (bank_id, instance_id)).fetchall()


def summarize(rows):
    """What the journal says the instance's state must account for, after verifying its hash links."""
    previous, problems = GENESIS, []
    enrolled = pending = None
    verified, refusals, obligations = False, {}, {}
    for number, row in enumerate(rows, 1):
        if (row["seq"] != number or row["previous_hash"] != previous
                or journal_hash(row["previous_hash"], row["seq"], row["kind"], row["ref"], row["body"]) != row["entry_hash"]):
            problems.append(f"entry {row['seq']} does not match its hash links")
        previous = row["entry_hash"]
        kind, ref, body = row["kind"], row["ref"], row["body"]
        if kind == "ENROLLED":
            enrolled = {**body, "seq": row["seq"]}
            verified = verified or body.get("mode") == "ARA_RECORD"
        elif kind == "RECOVERY_REQUIRED":
            pending = {**body, "nonce": ref, "seq": row["seq"]}
        elif kind == "RECOVERED":
            if pending and pending["nonce"] == ref:
                pending = None
            verified = True
        elif kind == "REFUSAL_RECORDED":
            refusals[ref] = body
        elif kind == "REFUSAL_CLEARED":
            refusals.pop(ref, None)
        elif kind == "OBLIGATION_RECORDED":
            obligations[ref] = body
        elif kind == "OBLIGATION_CLOSED":
            obligations.pop(ref, None)
    return {"enrolled": enrolled, "pending": pending, "verified": verified, "refusals": refusals,
            "obligations": obligations, "length": len(rows), "head": previous, "problem": "; ".join(problems) or None}


class Bank:
    def __init__(self, dsn, *, bank_id=BANK_ID, baseline=None, clock=time.time, tenant="demo",
                 instance_id="bank-main", public_key="", ara_url="http://127.0.0.1:8004", token="", release_id="",
                 http=None, engines=None):
        self.dsn, self.bank_id, self.clock, self.instance_id = dsn, bank_id, clock, instance_id
        self.baseline = baseline or load_baseline()
        self.bootstrap()
        with self.transaction() as db:
            row = db.execute("SELECT state FROM bank.enforcement_state WHERE bank_id=%s AND instance_id=%s",
                             (bank_id, instance_id)).fetchone()
            journal = summarize(journal_rows(db, bank_id, instance_id))
        saved = row and row["state"]
        self.crel = Enforcement(engines or bank_engines(), self.baseline["rules"], tenant=tenant,
                                instance_id=instance_id, public_key=public_key, fields=self.baseline["fields"],
                                clock=clock, saved=saved, journal=journal)
        self.crel.save, self.crel.bypass_check = self.save_crel, self.decided_outside_crel
        self.link = AraLink(self.crel, ara_url, token, ((saved or {}).get("link") or {}).get("release_id") or release_id,
                            http=http, on_release=self.save_release)
        recovery = self.crel.recovery
        if recovery and (journal["pending"] or {}).get("nonce") != recovery["nonce"]:
            self.save_crel(self.crel.state())  # the recovery is in the journal before any operation is decided

    @contextmanager
    def transaction(self):
        with psycopg.connect(self.dsn, row_factory=dict_row) as db:
            yield db

    def bootstrap(self):
        """The bank's clearing account and each account's opening balance (recorded once), so that
        balance = opening + sum(ledger) holds for every account from the first posting."""
        with self.transaction() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"{self.bank_id}:bootstrap",))
            db.execute("""INSERT INTO bank.customers(bank_id, customer_id, display_name, customer_type, segment,
                              kyc_status, pan_verified)
                          SELECT %s, 'BANK-SELF', 'Meridian Banyan (bank, synthetic)', 'COMPANY', 'SME', 'FULL', true
                          WHERE NOT EXISTS (SELECT FROM bank.customers WHERE bank_id=%s AND customer_id='BANK-SELF')""",
                       (self.bank_id, self.bank_id))
            db.execute("""INSERT INTO bank.accounts(bank_id, account_id, customer_id, product, balance_paise, frozen)
                          SELECT %s, %s, 'BANK-SELF', 'CURRENT', 0, false
                          WHERE NOT EXISTS (SELECT FROM bank.accounts WHERE bank_id=%s AND account_id=%s)""",
                       (self.bank_id, CLEARING, self.bank_id, CLEARING))
            db.execute("""INSERT INTO bank.account_openings(bank_id, account_id, opening_paise)
                          SELECT a.bank_id, a.account_id, a.balance_paise - COALESCE(
                              (SELECT sum(delta_paise) FROM bank.ledger_entries l
                               WHERE (l.bank_id, l.account_id) = (a.bank_id, a.account_id)), 0)
                          FROM bank.accounts a WHERE a.bank_id=%s AND NOT EXISTS (
                              SELECT FROM bank.account_openings o WHERE (o.bank_id, o.account_id) = (a.bank_id, a.account_id))""",
                       (self.bank_id,))

    # ---- persistence hooks (called without the enforcement lock held) ------------------------

    def save_crel(self, state):
        if self.crel.unenrolled or self.crel.journal_problem:
            return  # not enrolled (enroll() writes the first state), or a journal only an administrator can restore
        with self.transaction() as db:
            self._save(db, state)

    def _save(self, db, state):
        """Write the state and, in the same transaction, the journal entries for what it now holds or no longer
        holds. Nothing is closed while a recovery is pending or without the record that answered it."""
        state = {**state, "link": {"release_id": self.link.release_id if hasattr(self, "link") else None}}
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"{self.bank_id}:{self.instance_id}:crel",))
        journal = summarize(journal_rows(db, self.bank_id, self.instance_id))
        db.execute("""INSERT INTO bank.enforcement_state(bank_id, instance_id, state) VALUES (%s,%s,%s)
                      ON CONFLICT (bank_id, instance_id) DO UPDATE SET state=EXCLUDED.state, updated_at=now()""",
                   (self.bank_id, self.instance_id, Jsonb(state)))
        entries, recovery, pending = [], state.get("recovery"), journal["pending"]
        if recovery:
            if (pending or {}).get("nonce") != recovery["nonce"]:
                entries.append(("RECOVERY_REQUIRED", recovery["nonce"], {k: recovery[k] for k in (
                    "reason", "detected_at", "missing")}))
        elif not pending or (state.get("recovered") or {}).get("nonce") == pending["nonce"]:
            if pending:
                entries.append(("RECOVERED", pending["nonce"], state["recovered"]))
            held, basis = state["commitments"], state["basis"]
            for kinds, have, listed in ((REFUSAL_KINDS, held["refusals"], journal["refusals"]),
                                        (OBLIGATION_KINDS, held["obligations"], journal["obligations"])):
                entries += [(kinds[0], ref, have[ref]) for ref in sorted(set(have) - set(listed))]
                entries += [(kinds[1], ref, {"basis": basis, "recorded": listed[ref]})
                            for ref in sorted(set(listed) - set(have))]
        seq, previous = journal["length"], journal["head"]
        for kind, ref, body in entries:
            seq, body = seq + 1, json.loads(json.dumps(body))
            entry_hash = journal_hash(previous, seq, kind, ref, body)
            db.execute("""INSERT INTO bank.enforcement_journal(bank_id, instance_id, seq, kind, ref, body, previous_hash,
                          entry_hash) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                       (self.bank_id, self.instance_id, seq, kind, ref, Jsonb(body), previous, entry_hash))
            previous = entry_hash
        if entries:
            self.crel.journal = summarize(journal_rows(db, self.bank_id, self.instance_id))

    def journal(self):
        with self.transaction() as db:
            return journal_rows(db, self.bank_id, self.instance_id)

    def enroll(self, enrolled_by="local-operator"):
        """The explicit first-time enrollment of this bank instance (once; refused when already enrolled). With a
        pinned ARA key it requires ARA's fresh signed record of the instance and applies it, so an instance whose
        local records were lost cannot enroll as a fresh installation that forgot ARA's refusals or obligations.
        Without an ARA key the enrollment is STANDALONE (bank baseline only); pinning a key later requires ARA's
        record before any package is used."""
        with self.transaction() as db:
            journal = summarize(journal_rows(db, self.bank_id, self.instance_id))
            stored = db.execute("SELECT 1 FROM bank.enforcement_state WHERE bank_id=%s AND instance_id=%s",
                                (self.bank_id, self.instance_id)).fetchone()
        if journal["enrolled"] or journal["length"]:
            raise ValueError("This bank instance is already enrolled: lost or incomplete state is recovered from ARA's "
                             "signed record, never by enrolling again")
        if valid_key(self.crel.public_key):
            nonce, since = secrets.token_hex(16), self.clock()
            envelope = self.link.instance_record(nonce)
            applied = self.crel.enroll_from(envelope, nonce, since)
            body = {"mode": "ARA_RECORD", "record_sha256": applied["record_sha256"], "nonce": nonce,
                    "issued_at": applied["issued_at"], "accounted": applied["accounted"]["from_record"]}
        elif stored:
            raise ValueError("An enforcement-state row exists without an enrollment record: enrollment must be verified "
                             "against ARA's signed record (pin the ARA key)")
        elif self.link.token:
            # P7: an instance ARA manages (its ingestor credential is configured) never enrolls STANDALONE, which would
            # start from the bank baseline without ARA's record of its refusals and obligations.
            raise ValueError("This instance is managed by ARA (an ingestor credential is configured): pin ARA's signing "
                             "key so enrollment verifies ARA's signed record of the instance; standalone enrollment "
                             "would bypass recovery")
        else:
            body = {"mode": "STANDALONE", "record_sha256": None}
        body.update(enrolled_by=enrolled_by, enrolled_at=self.clock(), instance_id=self.instance_id)
        with self.transaction() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"{self.bank_id}:{self.instance_id}:crel",))
            if summarize(journal_rows(db, self.bank_id, self.instance_id))["length"]:
                raise ValueError("This bank instance was enrolled concurrently")
            body = json.loads(json.dumps(body))
            entry_hash = journal_hash(GENESIS, 1, "ENROLLED", self.instance_id, body)
            db.execute("""INSERT INTO bank.enforcement_journal(bank_id, instance_id, seq, kind, ref, body, previous_hash,
                          entry_hash) VALUES (%s,%s,1,'ENROLLED',%s,%s,%s,%s)""",
                       (self.bank_id, self.instance_id, self.instance_id, Jsonb(body), GENESIS, entry_hash))
            self.crel.journal = summarize(journal_rows(db, self.bank_id, self.instance_id))
            with self.crel.lock:
                self.crel.enrollment, self.crel.unenrolled = self.crel.journal["enrolled"], None
                state = self.crel.state()
            self._save(db, state)
        if body["mode"] == "ARA_RECORD" and not self.link.release_id and body["accounted"].get("follow"):
            self.link.set_release(body["accounted"]["follow"])
        return self.crel.journal["enrolled"]

    def save_release(self, release_id):
        self.save_crel(self.crel.state())

    def decided_outside_crel(self, since):
        """Payments created or settled since `since` without a decision of the enforcement layer that
        permits them: any is a bypass, reported to ARA as enforcement_unbypassable = false."""
        with self.transaction() as db:
            return db.execute("""
                SELECT count(*) AS n FROM bank.payments p
                WHERE p.bank_id=%s AND p.created_at >= to_timestamp(%s) AND (
                  NOT EXISTS (SELECT FROM bank.regulatory_decisions d WHERE (d.bank_id, d.operation, d.subject_id)
                              = (p.bank_id, 'payment.release', p.payment_id) AND (d.decision->>'crel')::boolean)
                  OR (p.status = 'SETTLED' AND NOT EXISTS (
                      SELECT FROM bank.regulatory_decisions d WHERE (d.bank_id, d.operation, d.subject_id)
                             = (p.bank_id, 'payment.release', p.payment_id) AND d.outcome IN ('ALLOW', 'ALERT'))))""",
                              (self.bank_id, since)).fetchone()["n"]

    # ---- payments -----------------------------------------------------------------------------

    def payment(self, request):
        request = request if isinstance(request, PaymentRequest) else PaymentRequest.model_validate(request)
        receipt = self._payment(request)
        self.crel.flush_mark()  # after the payment's transaction: clock rollback protection
        return receipt

    def _payment(self, r):
        values = r.model_dump(mode="json")
        # The customer's instruction; the screening result is enrichment that a retry may supply.
        fingerprint = digest({k: v for k, v in values.items() if k not in ("request_key", "screening_result")})
        payment_id, amount = payment_id_for(self.bank_id, r.request_key), int(r.amount_inr * 100)
        with self.transaction() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                       (f"{self.bank_id}:{OPERATION}:{r.request_key}",))
            old = db.execute("""SELECT * FROM bank.operation_requests WHERE bank_id=%s AND operation=%s
                                AND request_key=%s""", (self.bank_id, OPERATION, r.request_key)).fetchone()
            if old:
                if old["fingerprint"] != fingerprint:
                    raise ValueError("Idempotency key was already used for different payment details")
                if old["status"] in FINAL:
                    return {**self._receipt(db, r.request_key), "idempotent_replay": True}
            accounts = {a["account_id"]: a for a in db.execute(
                """SELECT a.*, c.segment, c.kyc_status, c.pan_verified FROM bank.accounts a JOIN bank.customers c
                   ON (c.bank_id, c.customer_id) = (a.bank_id, a.customer_id)
                   WHERE a.bank_id=%s AND a.account_id = ANY(%s) ORDER BY a.account_id FOR UPDATE OF a""",
                (self.bank_id, [r.debit_account_id, r.beneficiary]))}
            debit = accounts.get(r.debit_account_id)
            if debit is None or debit["account_id"] == CLEARING:
                raise ValueError("Unknown debit account")
            if r.beneficiary == r.debit_account_id:
                raise ValueError("Choose a different beneficiary")
            credit = accounts.get(r.beneficiary) or db.execute(
                "SELECT * FROM bank.accounts WHERE bank_id=%s AND account_id=%s FOR UPDATE",
                (self.bank_id, CLEARING)).fetchone()
            now = self.clock()
            complete = r.screening_result is not None
            if complete:
                exists = db.execute("SELECT 1 FROM bank.payments WHERE bank_id=%s AND payment_id=%s",
                                    (self.bank_id, payment_id)).fetchone()
                if exists:
                    db.execute("UPDATE bank.payments SET screening_result=%s WHERE bank_id=%s AND payment_id=%s",
                               (r.screening_result, self.bank_id, payment_id))
                else:
                    db.execute("""INSERT INTO bank.payments(bank_id, payment_id, request_key, debit_account_id,
                                      beneficiary, amount_paise, currency, origin_channel, rail, transaction_scope,
                                      screening_result, new_payee, status, created_at)
                                  VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'HELD',to_timestamp(%s))""",
                               (self.bank_id, payment_id, r.request_key, r.debit_account_id, r.beneficiary, amount,
                                r.currency, r.origin_channel, r.rail, r.transaction_scope, r.screening_result,
                                r.new_payee, now))
                record = db.execute(f"SELECT {FIELDS} {JOIN} WHERE p.bank_id=%s AND p.payment_id=%s",
                                    (self.bank_id, payment_id)).fetchone()
            else:
                record = {"payments.amount_inr": Decimal(amount) / 100, "payments.origin_channel": r.origin_channel,
                          "payments.transaction_scope": r.transaction_scope, "payments.screened": None,
                          "payments.screening_result": None, "payments.currency": r.currency,
                          "payments.rail": r.rail, "payments.new_payee": r.new_payee,
                          "customers.segment": debit["segment"], "customers.kyc_status": debit["kyc_status"],
                          "customers.pan_verified": debit["pan_verified"]}
            decision = self.crel.decide(OPERATION, dict(record), payment_id)
            status, bank_check = self._bank_checks(decision, debit, credit, amount)
            decision["bank_check"], decision["status"] = bank_check, status
            attempt = old["attempts"] + 1 if old else 1
            if old:
                db.execute("""UPDATE bank.operation_requests SET status=%s, attempts=%s, updated_at=to_timestamp(%s)
                              WHERE bank_id=%s AND operation=%s AND request_key=%s""",
                           (status, attempt, now, self.bank_id, OPERATION, r.request_key))
            else:
                db.execute("""INSERT INTO bank.operation_requests(bank_id, operation, request_key, fingerprint,
                                  subject_id, status, attempts, created_at, updated_at)
                              VALUES (%s,%s,%s,%s,%s,%s,1,to_timestamp(%s),to_timestamp(%s))""",
                           (self.bank_id, OPERATION, r.request_key, fingerprint, payment_id, status, now, now))
            hold = decision["hold"]
            db.execute("""INSERT INTO bank.regulatory_decisions(bank_id, operation, request_key, attempt, subject_id,
                              decided_at, outcome, enforced, engine, release_id, generation, hold_level, reason, decision)
                          VALUES (%s,%s,%s,%s,%s,to_timestamp(%s),%s,%s,%s,%s,%s,%s,%s,%s)""",
                       (self.bank_id, OPERATION, r.request_key, attempt, payment_id, now, decision["outcome"],
                        decision["enforced"], decision.get("engine"), decision["release_id"], decision["generation"],
                        hold and hold["level"], decision["reason"], Jsonb(decision)))
            for alert in decision["alerts"]:
                db.execute("""INSERT INTO bank.regulatory_alerts(bank_id, operation, request_key, rule_id, rule_version,
                                  action_index, attempt, action_type, parameters, raised_at)
                              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,to_timestamp(%s)) ON CONFLICT DO NOTHING""",
                           (self.bank_id, OPERATION, r.request_key, alert["rule_id"], alert["version"],
                            alert["action_index"], attempt, alert["action_type"], Jsonb(alert["parameters"]), now))
            if complete:
                db.execute("UPDATE bank.payments SET status=%s WHERE bank_id=%s AND payment_id=%s",
                           (status, self.bank_id, payment_id))
            if status == "SETTLED":
                db.execute("UPDATE bank.accounts SET balance_paise = balance_paise - %s WHERE bank_id=%s AND account_id=%s",
                           (amount, self.bank_id, debit["account_id"]))
                db.execute("UPDATE bank.accounts SET balance_paise = balance_paise + %s WHERE bank_id=%s AND account_id=%s",
                           (amount, self.bank_id, credit["account_id"]))
                db.execute("""INSERT INTO bank.ledger_entries(bank_id, payment_id, account_id, delta_paise)
                              VALUES (%s,%s,%s,%s), (%s,%s,%s,%s)""",
                           (self.bank_id, payment_id, debit["account_id"], -amount,
                            self.bank_id, payment_id, credit["account_id"], amount))
            return {**self._receipt(db, r.request_key), "idempotent_replay": False}

    @staticmethod
    def _bank_checks(decision, debit, credit, amount):
        """The bank's own checks run after every non-blocking regulatory outcome (ALERT authorizes nothing)."""
        if decision["outcome"] == "BLOCK":
            return "REJECTED_REGULATORY", None
        if decision["outcome"] == "HOLD":
            return "HELD", None
        if debit["frozen"] or credit["frozen"]:
            return "HELD", "Debit or beneficiary account is frozen (bank hold)"
        if debit["balance_paise"] < amount:
            return "DECLINED", "Insufficient available balance"
        return "SETTLED", None

    def _receipt(self, db, request_key):
        request = db.execute("""SELECT * FROM bank.operation_requests WHERE bank_id=%s AND operation=%s
                                AND request_key=%s""", (self.bank_id, OPERATION, request_key)).fetchone()
        decision = db.execute("""SELECT * FROM bank.regulatory_decisions WHERE bank_id=%s AND operation=%s
                                 AND request_key=%s ORDER BY attempt DESC LIMIT 1""",
                              (self.bank_id, OPERATION, request_key)).fetchone()
        d = decision["decision"]
        return {"payment_id": request["subject_id"], "request_key": request_key, "status": request["status"],
                "attempts": request["attempts"], "outcome": decision["outcome"], "enforced": decision["enforced"],
                "engine": decision["engine"], "release_id": decision["release_id"],
                "generation": decision["generation"], "hold": d["hold"], "reason": decision["reason"],
                "bank_check": d.get("bank_check"), "mode": d["mode"], "obligations": d.get("obligations", []),
                "rules": [{k: r[k] for k in ("rule_id", "version", "source")} for r in d["rules"]],
                "matched": [{"rule_id": m["rule_id"], "version": m["version"]} for m in d["matched"]],
                "alerts": [dict(a) for a in db.execute(
                    """SELECT rule_id, rule_version, action_index, action_type, parameters, attempt
                       FROM bank.regulatory_alerts WHERE bank_id=%s AND operation=%s AND request_key=%s
                       ORDER BY rule_id, rule_version, action_index""", (self.bank_id, OPERATION, request_key))],
                "ledger": [dict(e) for e in db.execute(
                    """SELECT account_id, delta_paise FROM bank.ledger_entries WHERE bank_id=%s AND payment_id=%s
                       ORDER BY entry_id""", (self.bank_id, request["subject_id"]))],
                "decided_at": decision["decided_at"].timestamp(),
                # P7: what the receipt displays besides the decision. The instruction (absent when it never reached
                # bank.payments: no screening result yet), the rules not enforced (shadow) and the incomplete inputs.
                "payment": self._instruction(db, request["subject_id"]), "required": d.get("required"),
                "release_state": d.get("release_state"), "shadow": d.get("shadow"),
                "incomplete_fields": d.get("incomplete_fields"), "created_at": request["created_at"].timestamp()}

    def _instruction(self, db, payment_id):
        row = db.execute("""SELECT p.debit_account_id, p.beneficiary, p.amount_paise, p.currency, p.origin_channel, p.rail,
                                   p.transaction_scope, p.screening_result, p.new_payee, c.display_name AS debit_name,
                                   b.display_name AS beneficiary_name
                            FROM bank.payments p
                            JOIN bank.accounts a ON (a.bank_id, a.account_id) = (p.bank_id, p.debit_account_id)
                            JOIN bank.customers c ON (c.bank_id, c.customer_id) = (a.bank_id, a.customer_id)
                            LEFT JOIN bank.accounts ba ON (ba.bank_id, ba.account_id) = (p.bank_id, p.beneficiary)
                            LEFT JOIN bank.customers b ON (b.bank_id, b.customer_id) = (ba.bank_id, ba.customer_id)
                            WHERE p.bank_id=%s AND p.payment_id=%s""", (self.bank_id, payment_id)).fetchone()
        return dict(row) if row else None

    def receipt(self, request_key):
        with self.transaction() as db:
            if not db.execute("""SELECT 1 FROM bank.operation_requests WHERE bank_id=%s AND operation=%s
                                 AND request_key=%s""", (self.bank_id, OPERATION, request_key)).fetchone():
                raise ValueError("Payment request not found")
            return self._receipt(db, request_key)

    def decisions(self, request_key):
        with self.transaction() as db:
            return [dict(r) for r in db.execute(
                """SELECT attempt, outcome, enforced, engine, release_id, generation, hold_level, reason
                   FROM bank.regulatory_decisions WHERE bank_id=%s AND operation=%s AND request_key=%s
                   ORDER BY attempt""", (self.bank_id, OPERATION, request_key))]

    # ---- bank-local regulatory operations ------------------------------------------------------

    def records(self, limit=5000):
        """Recorded payment.release inputs (all payments, newest first) for historical backtesting."""
        with self.transaction() as db:
            return [dict(r) for r in db.execute(
                f"SELECT {FIELDS} {JOIN} WHERE p.bank_id=%s ORDER BY p.created_at DESC LIMIT %s", (self.bank_id, limit))]

    def backtest(self, artifact=None):
        return self.crel.backtest(OPERATION, self.records(), artifact)

    def retire(self, artifact):
        return self.crel.retire(artifact)

    def adopt_baseline(self):
        """Explicit demo initialization: adopt the verified pending package's previous rules."""
        if not self.link.pending:
            raise ValueError("No verified package is waiting for baseline initialization; sync with ARA first")
        result = self.crel.adopt(self.link.pending)
        self.link.pending = None
        return result

    def set_fault(self, artifact, fault):
        engine = self.crel.engines.get(artifact)
        if not engine:
            raise ValueError("Unknown engine")
        engine.fault = fault
        return engine.describe()

    def regulatory(self):
        with self.transaction() as db:
            release = self.crel.package and self.crel.package["release_id"]
            by_engine = {r["engine"]: r["n"] for r in db.execute(
                """SELECT engine, count(*) AS n FROM bank.regulatory_decisions WHERE bank_id=%s AND release_id=%s
                   GROUP BY engine""", (self.bank_id, release))} if release else {}
            alerts = db.execute("SELECT count(*) AS n FROM bank.regulatory_alerts WHERE bank_id=%s",
                                (self.bank_id,)).fetchone()["n"]
        return {**self.crel.status(), "link": self.link.status(), "release_traffic": by_engine,
                "alerts_recorded": alerts, "rules": self.crel.rules(OPERATION)}

    # ---- P7: bank operations for the Demo Bank pages -----------------------------------------

    def set_frozen(self, account_id, frozen):
        """The bank's own account freeze: a frozen debit or beneficiary account holds its payments after any
        non-blocking regulatory outcome (a bank hold, retryable). Not a regulatory decision."""
        with self.transaction() as db:
            row = db.execute("""UPDATE bank.accounts SET frozen=%s WHERE bank_id=%s AND account_id=%s AND account_id <> %s
                                RETURNING account_id, frozen""", (frozen, self.bank_id, account_id, CLEARING)).fetchone()
        if not row:
            raise ValueError("Unknown account")
        return dict(row)

    def reset_demo(self, by="local-operator"):
        """The safe demo reset (docs/demo-bank-state-recovery.md, section 5). It restores every account to its opening
        balance with one labelled DEMO_RESET adjustment whose entries balance to zero (bank migration 007), clears the
        injected engine faults, the link's transient status and the pending unadopted package. It never deletes or
        edits anything: enrollment, the journal, the enforcement state (package, refusals, obligations, counters),
        decisions, alerts, request keys, payments and postings all stay. The caller stops live traffic first."""
        if not self.ledger_check()["balanced"]:
            raise ValueError("The ledger does not reconcile: a reset would hide the difference. Inspect it first")
        adjustment = "ADJ-" + secrets.token_hex(10).upper()
        with self.transaction() as db:
            # Same lock order as a payment (customer accounts by ID, then the clearing account): no deadlock.
            rows = db.execute("""SELECT a.account_id, a.balance_paise, o.opening_paise FROM bank.accounts a
                                 JOIN bank.account_openings o ON (o.bank_id, o.account_id) = (a.bank_id, a.account_id)
                                 WHERE a.bank_id=%s AND a.account_id <> %s ORDER BY a.account_id FOR UPDATE OF a""",
                              (self.bank_id, CLEARING)).fetchall()
            rows += db.execute("""SELECT a.account_id, a.balance_paise, o.opening_paise FROM bank.accounts a
                                  JOIN bank.account_openings o ON (o.bank_id, o.account_id) = (a.bank_id, a.account_id)
                                  WHERE a.bank_id=%s AND a.account_id=%s FOR UPDATE OF a""",
                               (self.bank_id, CLEARING)).fetchall()
            deltas = [(r["account_id"], r["opening_paise"] - r["balance_paise"]) for r in rows
                      if r["opening_paise"] != r["balance_paise"]]
            if sum(d for _, d in deltas):
                raise ValueError("Balances do not sum to their openings: nothing was reset")
            if deltas:
                db.execute("""INSERT INTO bank.ledger_adjustments(bank_id, adjustment_id, kind, label, created_by)
                              VALUES (%s,%s,'DEMO_RESET',%s,%s)""",
                           (self.bank_id, adjustment, "Demo reset: every account restored to its opening balance", by))
                for account_id, delta in deltas:
                    db.execute("""INSERT INTO bank.adjustment_entries(bank_id, adjustment_id, account_id, delta_paise)
                                  VALUES (%s,%s,%s,%s)""", (self.bank_id, adjustment, account_id, delta))
                    db.execute("UPDATE bank.accounts SET balance_paise = balance_paise + %s WHERE bank_id=%s AND account_id=%s",
                               (delta, self.bank_id, account_id))
        faults = [a for a, e in self.crel.engines.items() if e.fault]
        for engine in self.crel.engines.values():
            engine.fault = None
        cleared = self.link.reset_transient()
        return {"adjustment_id": adjustment if deltas else None, "accounts_restored": len(deltas),
                "moved_paise": sum(d for _, d in deltas if d > 0), "faults_cleared": faults, "link_cleared": cleared,
                "preserved": ["enrollment and enforcement journal", "enforcement state (package, refusals, obligations, "
                              "counters)", "decisions, alerts and request keys", "payments and ledger postings",
                              "ARA release history and reports"],
                "ledger": self.ledger_check()}

    def adjustments(self):
        with self.transaction() as db:
            return [{**dict(r), "created_at": r["created_at"].timestamp()} for r in db.execute(
                """SELECT j.adjustment_id, j.kind, j.label, j.created_by, j.created_at, count(e.*) AS entries,
                          COALESCE(sum(e.delta_paise) FILTER (WHERE e.delta_paise > 0), 0)::bigint AS moved_paise,
                          COALESCE(sum(e.delta_paise), 0)::bigint AS net_paise
                   FROM bank.ledger_adjustments j LEFT JOIN bank.adjustment_entries e USING (bank_id, adjustment_id)
                   WHERE j.bank_id=%s GROUP BY j.bank_id, j.adjustment_id ORDER BY j.created_at DESC""", (self.bank_id,))]

    TX = """SELECT q.request_key, q.subject_id AS payment_id, q.status, q.attempts, q.created_at, q.updated_at,
                   d.outcome, d.enforced, d.engine, d.release_id, d.generation, d.hold_level, d.reason,
                   d.decision->'matched' AS matched, d.decision->'shadow' AS shadow, d.decision->>'required' AS required,
                   d.decision->>'bank_check' AS bank_check, d.decision->'rules' AS rules,
                   p.amount_paise, p.origin_channel, p.rail, p.transaction_scope, p.screening_result,
                   p.debit_account_id, p.beneficiary, c.display_name AS debit_name
            FROM bank.operation_requests q
            JOIN bank.regulatory_decisions d
              ON (d.bank_id, d.operation, d.request_key, d.attempt) = (q.bank_id, q.operation, q.request_key, q.attempts)
            LEFT JOIN bank.payments p ON (p.bank_id, p.payment_id) = (q.bank_id, q.subject_id)
            LEFT JOIN bank.accounts a ON (a.bank_id, a.account_id) = (p.bank_id, p.debit_account_id)
            LEFT JOIN bank.customers c ON (c.bank_id, c.customer_id) = (a.bank_id, a.customer_id)"""

    @staticmethod
    def _tx(row):
        row = dict(row)
        row["rules"] = [{k: r[k] for k in ("rule_id", "version", "source")} for r in row["rules"] or []]
        row["matched"] = [{"rule_id": m["rule_id"], "version": m["version"]} for m in row["matched"] or []]
        for k in ("created_at", "updated_at"):
            row[k] = row[k].timestamp()
        return row

    def transactions(self, *, search="", status=None, outcome=None, engine=None, enforced=None, account=None,
                     page=1, limit=25):
        """Every payment request with its latest decision, newest first: search, filters and pages."""
        where, args = ["q.bank_id=%s", "q.operation=%s"], [self.bank_id, OPERATION]
        for column, value in (("q.status", status), ("d.outcome", outcome), ("d.engine", engine), ("d.enforced", enforced)):
            if value:
                where.append(f"{column}=%s")
                args.append(value)
        if account:
            where.append("(p.debit_account_id=%s OR p.beneficiary=%s)")
            args += [account, account]
        if search:
            pattern = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            where.append("(q.request_key ILIKE %s OR q.subject_id ILIKE %s OR p.beneficiary ILIKE %s "
                         "OR c.display_name ILIKE %s OR p.debit_account_id ILIKE %s)")
            args += [pattern] * 5
        clause = " WHERE " + " AND ".join(where)
        with self.transaction() as db:
            total = db.execute(f"SELECT count(*) AS n FROM ({self.TX}{clause}) x", args).fetchone()["n"]
            pages = max(1, -(-total // limit))
            page = min(page, pages)
            rows = db.execute(f"{self.TX}{clause} ORDER BY q.updated_at DESC, q.request_key LIMIT %s OFFSET %s",
                              args + [limit, (page - 1) * limit]).fetchall()
        return {"items": [self._tx(r) for r in rows], "total": total, "page": page, "pages": pages, "limit": limit}

    def export_rows(self):
        with self.transaction() as db:
            return [self._tx(r) for r in db.execute(
                f"{self.TX} WHERE q.bank_id=%s AND q.operation=%s ORDER BY q.updated_at DESC, q.request_key",
                (self.bank_id, OPERATION))]

    def live(self, seconds=60, items=35):
        """Measured live view for the operations page: every figure is counted from the bank's own records
        (bank.operation_requests, bank.regulatory_decisions, bank.payments); nothing is estimated."""
        now = self.clock()
        package = self.crel.package
        release, generation = (package["release_id"], package["generation"]) if package else (None, None)
        with self.transaction() as db:
            totals = {r["status"]: r["n"] for r in db.execute(
                "SELECT status, count(*) AS n FROM bank.operation_requests WHERE bank_id=%s AND operation=%s GROUP BY status",
                (self.bank_id, OPERATION))}
            pulse = [dict(r) for r in db.execute(
                """SELECT floor(extract(epoch FROM decided_at))::bigint AS second, count(*) AS count,
                          count(*) FILTER (WHERE outcome='BLOCK') AS blocked, count(*) FILTER (WHERE outcome='HOLD') AS held,
                          count(*) FILTER (WHERE decision->>'status'='SETTLED') AS settled,
                          count(*) FILTER (WHERE engine='engine-v1') AS engine_v1,
                          count(*) FILTER (WHERE engine='engine-v2') AS engine_v2
                   FROM bank.regulatory_decisions WHERE bank_id=%s AND operation=%s AND decided_at >= to_timestamp(%s)
                   GROUP BY 1 ORDER BY 1""", (self.bank_id, OPERATION, now - seconds))]
            channels = [dict(r) for r in db.execute(
                """SELECT origin_channel AS channel, count(*) AS count,
                          count(*) FILTER (WHERE status='REJECTED_REGULATORY') AS blocked
                   FROM bank.payments WHERE bank_id=%s GROUP BY 1 ORDER BY 2 DESC""", (self.bank_id,))]
            feed = [self._tx(r) for r in db.execute(
                f"{self.TX} WHERE q.bank_id=%s AND q.operation=%s ORDER BY q.updated_at DESC, q.request_key LIMIT %s",
                (self.bank_id, OPERATION, items))]
            canary = shadow = None
            if release:
                # The canary: every decision of the installed release, by the engine that ran it, the rule version it
                # enforced and the bank result; and per engine when it last enforced the previous rules and first
                # enforced the new ones (both engines switch at the effective time, whatever the routing).
                matrix = [dict(r) for r in db.execute(
                    """SELECT engine, enforced, decision->>'status' AS status, generation, count(*) AS n
                       FROM bank.regulatory_decisions WHERE bank_id=%s AND operation=%s AND release_id=%s
                       GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3, 4""", (self.bank_id, OPERATION, release))]
                switch = {r["engine"]: {"last_previous": r["last_previous"] and r["last_previous"].timestamp(),
                                        "first_candidate": r["first_candidate"] and r["first_candidate"].timestamp(),
                                        "decisions": r["n"]}
                          for r in db.execute(
                    """SELECT engine, max(decided_at) FILTER (WHERE enforced='PREVIOUS') AS last_previous,
                              min(decided_at) FILTER (WHERE enforced='CANDIDATE') AS first_candidate, count(*) AS n
                       FROM bank.regulatory_decisions WHERE bank_id=%s AND operation=%s AND release_id=%s
                         AND engine IS NOT NULL GROUP BY 1""", (self.bank_id, OPERATION, release))}
                series = [dict(r) for r in db.execute(
                    """SELECT floor(extract(epoch FROM decided_at))::bigint AS second, engine, enforced, count(*) AS n
                       FROM bank.regulatory_decisions WHERE bank_id=%s AND operation=%s AND release_id=%s
                         AND decided_at >= to_timestamp(%s) GROUP BY 1, 2, 3 ORDER BY 1""",
                    (self.bank_id, OPERATION, release, now - seconds))]
                canary = {"release_id": release, "generation": generation, "matrix": matrix, "switch": switch,
                          "series": series}
                # Shadow impact: the rule version not enforced ran beside every complete operation. What it would have
                # decided never changes settlement (the enforced version and the bank checks decide).
                s = db.execute(
                    """SELECT count(*) FILTER (WHERE decision->'shadow'->>'candidate_outcome' IS NOT NULL) AS samples,
                              count(*) FILTER (WHERE decision->'shadow'->>'previous_outcome'='BLOCK') AS previous_blocked,
                              count(*) FILTER (WHERE decision->'shadow'->>'candidate_outcome'='BLOCK') AS candidate_blocked,
                              count(*) FILTER (WHERE decision->'shadow'->>'previous_outcome' IS NOT NULL
                                  AND decision->'shadow'->>'candidate_outcome' <> decision->'shadow'->>'previous_outcome') AS changed,
                              count(*) FILTER (WHERE enforced='PREVIOUS' AND decision->'shadow'->>'candidate_outcome'='BLOCK'
                                  AND decision->>'status'='SETTLED') AS settled_despite_shadow_block,
                              count(*) FILTER (WHERE enforced='CANDIDATE') AS enforced_new,
                              count(*) FILTER (WHERE enforced='CANDIDATE' AND outcome='BLOCK'
                                  AND COALESCE(decision->'shadow'->>'previous_outcome', '') <> 'BLOCK') AS newly_blocked,
                              count(*) FILTER (WHERE outcome='HOLD') AS held_regulatory,
                              count(*) FILTER (WHERE decision->'shadow'->>'complete'='false') AS incomplete
                       FROM bank.regulatory_decisions WHERE bank_id=%s AND operation=%s AND release_id=%s""",
                    (self.bank_id, OPERATION, release)).fetchone()
                affected = [self._tx(r) for r in db.execute(
                    f"""{self.TX} WHERE q.bank_id=%s AND q.operation=%s AND d.release_id=%s AND (
                          (d.enforced='CANDIDATE' AND d.outcome='BLOCK'
                           AND COALESCE(d.decision->'shadow'->>'previous_outcome', '') <> 'BLOCK')
                          OR (d.enforced='PREVIOUS' AND d.decision->'shadow'->>'candidate_outcome'='BLOCK'))
                        ORDER BY q.updated_at DESC LIMIT 12""", (self.bank_id, OPERATION, release))]
                shadow = {**dict(s), "affected": affected}
        return {"at": now, "stream": None, "totals": totals, "pulse": pulse, "channels": channels, "items": feed,
                "canary": canary, "shadow_impact": shadow, "regulatory": self.crel.status(), "link": self.link.status()}

    def policy_export(self):
        """The rules this instance enforces now and the signed evidence they rest on (no customer data)."""
        status = self.crel.status()
        return {"bank_id": self.bank_id, "instance_id": self.instance_id, "exported_at": self.clock(),
                "enforcing": status["enforcing"], "release_id": status.get("release_id"),
                "generation": status.get("generation"), "in_force": status["in_force"],
                "established": status["established"], "rules": self.crel.rules(OPERATION),
                "enforcement_points": status["enforcement_points"], "open_decisions": status["open_decisions"]}

    # ---- views --------------------------------------------------------------------------------

    def accounts(self):
        with self.transaction() as db:
            return [dict(r) for r in db.execute(
                """SELECT a.account_id, a.customer_id, c.display_name, a.product, a.balance_paise, a.frozen,
                          c.segment, c.kyc_status, c.pan_verified
                   FROM bank.accounts a JOIN bank.customers c ON (c.bank_id, c.customer_id) = (a.bank_id, a.customer_id)
                   WHERE a.bank_id=%s AND a.account_id <> %s ORDER BY a.account_id""", (self.bank_id, CLEARING))]

    def payments(self, status=None, limit=50):
        with self.transaction() as db:
            return [dict(r) for r in db.execute(
                """SELECT q.request_key, q.subject_id AS payment_id, q.status, q.attempts, q.updated_at,
                          d.outcome, d.enforced, d.engine, d.release_id
                   FROM bank.operation_requests q JOIN bank.regulatory_decisions d
                     ON (d.bank_id, d.operation, d.request_key, d.attempt) = (q.bank_id, q.operation, q.request_key, q.attempts)
                   WHERE q.bank_id=%s AND (%s::text IS NULL OR q.status=%s)
                   ORDER BY q.updated_at DESC LIMIT %s""", (self.bank_id, status, status, limit))]

    def overview(self):
        with self.transaction() as db:
            totals = {r["status"]: r["n"] for r in db.execute(
                "SELECT status, count(*) AS n FROM bank.operation_requests WHERE bank_id=%s GROUP BY status",
                (self.bank_id,))}
            settled = db.execute("""SELECT COALESCE(sum(amount_paise), 0)::bigint AS v FROM bank.payments
                                    WHERE bank_id=%s AND status='SETTLED'""", (self.bank_id,)).fetchone()["v"]
        return {"totals": totals, "settled_paise": settled, "enforcing": self.crel.enforcing(operation=OPERATION),
                "ledger": self.ledger_check(), "synthetic": True}

    def ledger_check(self):
        """Reconciliation: every account equals its opening plus its postings; every settled payment has
        exactly one balanced two-leg posting; nothing else has any posting."""
        with self.transaction() as db:
            q = lambda sql: db.execute(sql, (self.bank_id,)).fetchone()["n"]
            mismatches = q("""SELECT count(*) AS n FROM (
                SELECT a.account_id FROM bank.accounts a
                LEFT JOIN bank.account_openings o ON (o.bank_id, o.account_id) = (a.bank_id, a.account_id)
                LEFT JOIN (SELECT bank_id, account_id, sum(delta_paise) AS v FROM bank.ledger_entries
                           GROUP BY bank_id, account_id) l ON (l.bank_id, l.account_id) = (a.bank_id, a.account_id)
                LEFT JOIN (SELECT bank_id, account_id, sum(delta_paise) AS v FROM bank.adjustment_entries
                           GROUP BY bank_id, account_id) j ON (j.bank_id, j.account_id) = (a.bank_id, a.account_id)
                WHERE a.bank_id=%s
                  AND (o.opening_paise IS NULL OR a.balance_paise <> o.opening_paise + COALESCE(l.v, 0) + COALESCE(j.v, 0))) x""")
            unbalanced_adjustments = q("""SELECT count(*) AS n FROM (SELECT adjustment_id FROM bank.adjustment_entries
                                          WHERE bank_id=%s GROUP BY adjustment_id HAVING sum(delta_paise) <> 0) x""")
            adjustments = q("SELECT count(*) AS n FROM bank.ledger_adjustments WHERE bank_id=%s")
            unbalanced = q("""SELECT count(*) AS n FROM (SELECT payment_id FROM bank.ledger_entries WHERE bank_id=%s
                              GROUP BY payment_id HAVING sum(delta_paise) <> 0 OR count(*) <> 2) x""")
            stray = q("""SELECT count(DISTINCT l.payment_id) AS n FROM bank.ledger_entries l JOIN bank.payments p
                         USING (bank_id, payment_id) WHERE l.bank_id=%s AND p.status <> 'SETTLED'""")
            unposted = q("""SELECT count(*) AS n FROM bank.payments p WHERE p.bank_id=%s AND p.status='SETTLED'
                            AND NOT EXISTS (SELECT FROM bank.ledger_entries l
                                            WHERE (l.bank_id, l.payment_id) = (p.bank_id, p.payment_id))""")
            diverged = q("""SELECT count(*) AS n FROM bank.operation_requests q JOIN bank.payments p
                            ON (p.bank_id, p.payment_id) = (q.bank_id, q.subject_id)
                            WHERE q.bank_id=%s AND p.status <> q.status""")
            total = db.execute("""SELECT COALESCE(sum(balance_paise), 0)::bigint AS balances,
                                         (SELECT COALESCE(sum(opening_paise), 0)::bigint FROM bank.account_openings
                                          WHERE bank_id=%s) AS openings
                                  FROM bank.accounts WHERE bank_id=%s""", (self.bank_id, self.bank_id)).fetchone()
        return {"balanced": not (mismatches or unbalanced or stray or unposted or diverged or unbalanced_adjustments)
                and total["balances"] == total["openings"],
                "unbalanced_adjustments": unbalanced_adjustments, "reset_adjustments": adjustments,
                "account_mismatches": mismatches, "unbalanced_payments": unbalanced, "postings_without_settlement": stray,
                "settled_without_postings": unposted, "status_divergence": diverged,
                "total_balance_paise": total["balances"], "total_opening_paise": total["openings"]}


class LiveTraffic:
    """Continuous synthetic payments through the real payment entry point (server-side, not a browser animation).
    Workload values are synthetic; every outcome comes from the bank's engines and checks."""

    AMOUNTS = ([Decimal(v) for v in ("199", "999", "2400", "7500", "18000", "49999.99", "74999.99", "75000",
                                     "75000.01", "90000", "100000", "100000.01")], [20, 20, 15, 15, 10, 3, 3, 3, 3, 4, 3, 1])

    def __init__(self, bank, rng=None):
        self.bank, self.rng = bank, rng or random.Random()
        self.task, self.rate, self.generated, self.error, self.cap, self.running = None, 3, 0, None, 100000, False
        self.lock = threading.Lock()

    def request(self):
        accounts = [a for a in self.bank.accounts() if not a["frozen"]]
        debit, other = self.rng.sample(accounts, 2)
        international = self.rng.random() < .15
        return PaymentRequest(
            request_key="tr-" + "%032x" % self.rng.getrandbits(128), debit_account_id=debit["account_id"],
            beneficiary=other["account_id"] if self.rng.random() < .4 else "ext:synthetic-payee",
            amount_inr=self.rng.choices(*self.AMOUNTS)[0], currency="USD" if international else "INR",
            origin_channel=self.rng.choices(["MOBILE", "INTERNET", "BRANCH", "API"], [60, 20, 15, 5])[0],
            rail="SWIFT" if international else self.rng.choice(["UPI", "IMPS", "NEFT"]),
            transaction_scope="INTERNATIONAL" if international else "DOMESTIC",
            screening_result=self.rng.choices(["CLEAR", "HIT", "PENDING", "NOT_STARTED"], [85, 3, 7, 5])[0],
            new_payee=self.rng.random() < .08)

    def tick(self, count=None):
        receipts = []
        with self.lock:
            for _ in range(count or self.rate):
                if self.generated >= self.cap:
                    self.running, self.error = False, "Session limit of 100,000 generated payments reached."
                    break
                receipts.append(self.bank.payment(self.request()))
                self.generated += 1
        return receipts

    async def start(self):
        self.task = asyncio.create_task(self.run())

    async def stop(self):
        if self.task:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task

    async def run(self):
        while True:
            started = time.monotonic()
            try:
                if self.running:
                    await asyncio.to_thread(self.tick)
            except Exception:
                self.error, self.running = "Traffic generation stopped after an error. Check the server log.", False
                log.exception("Synthetic traffic failed")
            await asyncio.sleep(max(.1, 1 - (time.monotonic() - started)))

    def control(self, running=None, rate=None):
        if running is not None:
            self.running = running
            if running:
                self.error = None
        if rate is not None:
            self.rate = rate
        return self.status()

    def status(self):
        return {"running": self.running, "rate": self.rate, "generated": self.generated, "error": self.error}
