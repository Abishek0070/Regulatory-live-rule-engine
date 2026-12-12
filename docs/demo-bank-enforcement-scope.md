# Demo Bank: enforcement scope and HOLD semantics (P6 follow-up)

Local Demo Bank (`demo_bank/`) on the P3 bank schema, deploying ARA's signed packages (schema 5). All data
is synthetic. Nothing described here touches Supabase.

## 1. Which operations are enforced

The bank contract (`bank_assurance.operations`, migration 004) defines seven operations. Only one has an
enforcement point in the Demo Bank. `Enforcement.status()["enforcement_points"]` reports these, and
`tests/test_demo_bank_holds.py::test_the_declared_hold_scope_is_every_payment_release_operation` checks
them against the database.

| Operation | Kind | Status | What exists |
|---|---|---|---|
| `payment.release` | payment | **ACTIVE** | `Bank.payment` calls CREL `decide()` before any posting; signed packages can bind it |
| `loan.disbursement` | loan | DATABASE_ONLY | tables, field contract and controls in the bank DB; no service runs it through CREL |
| `loan.prepayment_charge` | loan | DATABASE_ONLY | as above |
| `payment.reversal_sla` | SLA monitor | DATABASE_ONLY | view `bank.payment_reversal_sla` and field contract; no scheduled monitor runs it through CREL |
| `dispute.ack_sla` | SLA monitor | DATABASE_ONLY | as above |
| `grievance.sla` | SLA monitor | DATABASE_ONLY | view `bank.grievance_sla` and field contract |
| `liquidity.daily_review` | scheduled review | DATABASE_ONLY | field contract; no monitor runs it through CREL |

A package that binds a DATABASE_ONLY operation is refused at `verify()` with "Package binds …, which this
bank cannot enforce". A release can therefore never appear to be enforced at an operation the bank does
not run.

## 2. Why the domestic payment was held in the no-authorization test

The approved HOLD scope was **every `payment.release` operation**, not only international payments.

- The operator confirmed the release's operation scope as whole operations (D6): `operations:
  ["payment.release"]` and plan `scope: "operations in request"`, with `hold_permitted: true`. Both are
  approval-bound.
- Schema-5 packages now declare this explicitly in the signed binding:
  `binding.hold_scope = {"operations": ["payment.release"], "narrower_predicate": null,
  "basis": "operations in request"}`. The bank refuses any other declaration, including a narrower predicate
  such as "international only" or an empty scope. It cannot enforce a narrower HOLD exactly as approved.
- The obligation's interpretation (international and unscreened) defines what the rules block. It is not a
  HOLD predicate. At the effective time without activation authorization, the bank cannot enforce the
  required rules for the operation, so it holds the whole declared scope.

So the domestic, screened payment was held because of the declared scope, not because a rule matched it.
Its receipt shows:
- `matched: []`
- `hold.level = RELEASE`
- `hold.scope = {covers: DECLARED_RELEASE_HOLD_SCOPE, operations: ["payment.release"], narrower_predicate:
  null, basis: "operations in request", declared_by: {release_id, generation, package_sha256}}`

This is tested in `test_effective_time_without_authorization_holds_both_engines` and
`test_the_declared_hold_scope_is_every_payment_release_operation`.

A narrower HOLD scope, such as holding only the operations the obligation concerns, would need a new
approved design decision. It would also need a signed predicate in the binding. Nothing narrower is
implemented.

## 3. HOLD levels

| Level | Covers | Raised by |
|---|---|---|
| OPERATION | this operation instance | incomplete or invalid input (D2); an engine failing on this record |
| RELEASE | the declared release HOLD scope (whole operations) | suspended release; deadline without authorization; offline grace expired; signed ARA refusal; refused package whose previous rules differ (baseline mismatch); a cancelled release's due obligation that nothing in force meets |
| INSTANCE | every operation this instance enforces | stored state that fails verification (deployment, established rules, outstanding obligations, refusal); clock moved backwards |

## 4. Cancellation is separate from the obligation deadline

When a release is cancelled before its effective time, it never takes effect. Its obligation stays due.
Every package lists, per obligation:
- the operation
- the interpretation (ID, version, hash)
- the deadline (the interpretation's effective time)
- the required actions
- `previous_satisfies`: ARA's exact analysis of whether the rules in force already meet the obligation

`previous_satisfies` is HOLDS when, for every required action, every record the interpretation calls a
violation is matched by a previous rule carrying exactly that action. Otherwise it is FAILS or
ANALYSIS_LIMIT.

The bank keeps the obligations of cancelled packages, stores the signed package as evidence and re-verifies
it on restart. From each deadline it decides in this order:

1. **REPLACEMENT_ACTIVE.** A verified package of another release binds a rule to the same obligation and
   enforces its candidate rules. Its rules apply. When it goes LIVE, the obligation is closed.
2. **SATISFIED_BY_ESTABLISHED_RULES.** ARA's analysis says HOLDS, and every rule it analysed is still in
   force. Adding rules never removes a match. The established rules continue.
3. **HOLD** at RELEASE level otherwise. No offline grace applies, because nothing more is needed from ARA.

Every decision records the evidence it used: the cancelled package's SHA-256, which matches ARA's
`DEPLOYMENT_PACKAGE_ISSUED` history, plus release, generation, interpretation, deadline and analysis. When a
replacement is active, the decision also records the replacement package's hash. Tests:
`tests/test_demo_bank_obligations.py`. Both cases run with ARA offline across the deadline.

## 5. Rules in force are separate from IMPLEMENTED

When a release goes LIVE, ARA requires every instance to report its in-force rule-set hash. The hash is
SHA-256 over the sorted `[operation, rule_id, version, sha256]`. ARA records it as `IN_FORCE_RECORDED` in its
hash-linked history.

The next release is assessed against that record, which its approval binds (`ReleaseBundle.in_force`), so
its package's `previous` rules are exactly the rules the first release put in force. ARA refuses to start a
release whose pinned record is no longer current.

Whether a control is IMPLEMENTED stays a governance decision in the bank's implementation registry, made
with its own evidence. ARA's release detail shows the two separately (`in_force` and `implemented`).

The bank binds its established rules to the signed LIVE package (release and activation evidence) and
re-verifies that binding on restart. Altered stored rules are discarded and rebuilt from that evidence, and
the instance is held until a fresh verified package arrives. Tests: `tests/test_demo_bank_second_release.py`.

## 6. ARA refusals and offline grace

Only a refusal ARA signs ends the offline grace. The refusal must name the installed release, this tenant
and this instance's principal, and must be verified with the pinned key. Authorization then ends at the
refusal's time. The refusal is stored, re-verified on restart and cleared only by a package ARA issued after
it.

An unsigned or unverifiable 4xx answer is handled like an outage, still bounded by the signed grace. This
includes a 401 for a disabled ingestor identity, which ARA cannot sign for an unknown caller.

ARA's release detail reports, per instance:
- `last_contact_at`
- `lease_expires_at`
- `offline_grace_seconds`
- `offline_until` (lease plus grace, or the refusal time)
- `refusal`
- status: CONNECTED, OFFLINE_GRACE, OFFLINE_EXPIRED, REFUSED or NEVER_CONNECTED

Tests: `tests/test_demo_bank_refusal.py`, over the bank's normal HTTP connection to ARA under uvicorn on
127.0.0.1.

A lost or incomplete state row no longer forgets a refusal or an outstanding obligation. The instance
enters RECOVERY until ARA's fresh signed instance record accounts for them. See
`docs/demo-bank-state-recovery.md` (bank migration 006), which also says what the future demo reset may
clear.

## 7. Decisions

- Open: C02 (automated ARA to REA correction), D12 (which mobile cap binds), D15 (meaning of REA priority).
  Confirmed by the REA owner on 2026-12-12, without closing them: REA has no inbound ARA feedback mechanism
  (C02), and REA implements no precedence for priority (D15), so priority cannot settle D12 either.
- D3 and D4: approved design decisions. Their verification is outstanding and is tracked separately.
- D10: approved and retired. `tests/test_ara_d10_retired.py` guards it.
