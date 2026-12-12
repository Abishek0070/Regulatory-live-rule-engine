# Demo Bank: enrollment, lost enforcement state and the demo reset (P6 follow-up)

Local development only. Bank migration 006 is not applied to Supabase. It goes to Abhishek's separate review
with migration 005.

## 1. The problem this closes

The bank keeps its enforcement state in one updatable row, `bank.enforcement_state`. That row holds:
- the installed signed package;
- ARA's signed refusal;
- the outstanding obligations of cancelled releases;
- the established rules and their evidence;
- the counters.

Before this change, a missing row looked like a fresh installation. The bank started from its own baseline,
forgetting the refusal and the obligations until it reached ARA again.

## 2. The enforcement journal (bank migration 006)

`bank.enforcement_journal` is append-only and hash-linked, one chain per instance. The bank runtime
(`synthetic_bank_operator`) may only read and append to it. It cannot update the journal, delete from it, or
delete the state row. Discovery (`synthetic_bank_reader`) cannot see the journal.

| Entry | Written when |
|---|---|
| `ENROLLED` | The explicit first-time enrollment (at most one per instance). |
| `REFUSAL_RECORDED` / `REFUSAL_CLEARED` | The state starts or stops holding a verified signed refusal. A clearing entry cites the package or ARA record it rests on. |
| `OBLIGATION_RECORDED` / `OBLIGATION_CLOSED` | The state starts or stops holding an outstanding obligation. A closing entry cites its basis in the same way. |
| `RECOVERY_REQUIRED` | Lost or incomplete state was detected. The entry carries the recovery's nonce. |
| `RECOVERED` | ARA's signed record answering that nonce was applied. The entry records how each outstanding entry was accounted for. |

Journal entries are written in the same transaction as the state row, from the difference between what the
saved state holds and what the journal lists. Nothing is closed while a recovery is pending.

## 3. First-time enrollment

A bank instance with no `ENROLLED` entry is not enrolled. It holds every operation (INSTANCE level) and
writes no state.

Enrollment is explicit and happens once:
- `python -m demo_bank enroll`
- `POST /api/regulatory/enroll`
- `Bank.enroll()`

It is refused when the journal already has any entry.

| ARA key | What enrollment does |
|---|---|
| Pinned | Enrollment requires ARA's fresh signed record of the instance, bound to a nonce the bank generates, and applies it. ARA's record of a new instance is empty. An instance whose every local record was lost still cannot enroll as a fresh installation that forgot ARA's refusals or obligations: enrollment brings them back. |
| None | The enrollment is `STANDALONE`: the bank enforces its own baseline only. Pinning a key later requires ARA's record before any package is used. A state row without an enrollment entry can only enroll against ARA's record. |

## 4. Recovery

An enrolled instance enters **RECOVERY** when, at start:
- its state row is missing; or
- its stored state does not hold every outstanding refusal and obligation the journal lists. This also covers
  a stored refusal or obligation that no longer verifies.

In RECOVERY:
- every operation is held at INSTANCE level, and the receipt records zero ledger postings;
- no package is installed, adopted or refused.

None of the following ends RECOVERY:
- a restart: the pending recovery and its nonce are in the journal;
- a stored package, stale or current;
- ARA's record for another nonce, or one issued before the recovery began.

Recovery ends only when the bank applies ARA's signed instance record. The record comes from
`POST /ara/instances/{instance_id}/record`, which the bank's normal sync calls first. It must:
- verify with the pinned key;
- be for this tenant and instance;
- answer the recovery's nonce;
- be issued after the recovery began.

ARA computes the record from its verified release history, for the releases that register the instance
under this ingestor. It contains:

| Part | Contents | What the bank does with it |
|---|---|---|
| `releases`, `follow` | The release the bank should follow next | Follows it, if no release is configured |
| `in_force` | Per operation, ARA's `IN_FORCE_RECORDED` rules with their documents | Uses them as its established rules (evidence kind `RECORD`) |
| `refusals` | The original signed refusal of each running release refused more recently than its last package | Holds that release's operations (RELEASE level) until ARA issues a package after the refusal |
| `obligations` | Each outstanding obligation of a cancelled release, with a freshly signed package of that release | Holds the operation from the deadline unless it is satisfied or replaced, exactly as before the loss |
| `reports` | ARA's last accepted report per release | Continues the counters from it, so sequence numbers never regress |

ARA appends `INSTANCE_RECORD_ISSUED` to its history, with the record hash, nonce, refusal hashes, obligation
IDs and in-force hashes. Each fresh cancelled-release package also gets a `DEPLOYMENT_PACKAGE_ISSUED` entry
with `purpose: INSTANCE_RECORD`.

A journal that fails its hash-link check holds every operation and stops all writes. Only an administrator
can restore it.

Tests: `tests/test_demo_bank_lost_state.py`, over the bank's normal HTTP connection to ARA under uvicorn on
127.0.0.1, through the real payment entry point.

## 5. The demo reset (implemented in P7)

The reset restarts the demonstration. It is not a way to forget regulatory state.

**It must preserve:**
- **The enrollment and the whole enforcement journal** (`bank.enforcement_journal`): never deleted or rewritten.
- **The enforcement-state row** (`bank.enforcement_state`). This keeps:
  - the installed package;
  - the outstanding refusal;
  - outstanding obligations;
  - established rules and their evidence;
  - counters and the clock mark.

  Deleting the row now triggers RECOVERY. It is still never part of a reset.
- **ARA's release history and evidence:** `regulatory.ara_release_events`, `regulatory.ara_instance_reports`,
  releases, approvals, interpretations and contexts.
- **The bank's decision audit:** `bank.regulatory_decisions`, `bank.regulatory_alerts` and
  `bank.operation_requests`. The idempotency of a used request key stays.
- **The money ledger** (`bank.ledger_entries`) and `bank.account_openings`.

**It may clear or reset:**
- The live synthetic traffic generator: stop, restart or change its rate.
- Injected engine faults (`/api/engines/fault`).
- The link's transient status: last error, waiting release, last refusal status.
- The pending, unadopted package. It is re-fetched and re-verified on the next sync.
- Browser-side state in P7.

**Fresh demo balances** come from one labelled, balanced adjustment (bank migration 007). The reset never
deletes or edits postings.
- **Tables.** `bank.ledger_adjustments` holds one row per reset: `ADJ-` plus 20 hex digits, kind `DEMO_RESET`,
  a label and the operator. `bank.adjustment_entries` holds one non-zero delta per account.
- **Permissions.** The bank runtime may only SELECT and INSERT these tables. The synthetic reader cannot read
  them.
- **Reconciliation.** It now reads: balance = opening + payment postings + adjustment entries. Each adjustment
  must sum to zero. `/api/ledger/check` reports `unbalanced_adjustments` and `reset_adjustments`.
- **No bypass.** The adjustment creates no payment and no `bank.ledger_entries` row. The "decided outside the
  enforcement layer" check therefore stays unchanged and enforcement stays unbypassable.

**Implementation** (`Bank.reset_demo`, `POST /api/demo/reset`):
1. Stop the traffic generator.
2. Refuse unless the ledger already reconciles.
3. Lock the customer accounts by ID, then `BANK-CLEARING`.
4. Write one `DEMO_RESET` adjustment that returns every account to its opening balance. The clearing account
   takes the opposite side.
5. Clear injected engine faults.
6. Call `AraLink.reset_transient()`. This clears the last error, waiting release, last refusal status and
   pending package.

The response lists what was preserved and includes the ledger check. `tests/test_demo_bank_p7.py` checks
that every preserved table's row count and the enforcement-state keys are unchanged. Browser verification
checked the same: the enforced release, in-force hash, obligations and refusals were identical after the
reset, and the ledger reconciled with one reset adjustment.

**Standalone enrollment (P7).** An instance configured with an ARA ingestor credential is ARA-managed. It
refuses STANDALONE enrollment, so a lost state row can only be recovered from ARA's signed record.

A fresh demonstration that needs no history uses a new bank database or a new instance ID, which enrolls
explicitly. Clearing the existing instance is not that.

## 6. Remaining limitations

- **Losing the journal and the state row together locally.** An administrator could delete both. The
  instance then holds as not enrolled, and with a pinned key its enrollment must use ARA's signed record.
  That record restores refusals and obligations ARA knows of. Without a key, a STANDALONE re-enrollment
  relies on database permissions.
- **Removing the newest journal entries.** The hash chain cannot detect it locally. ARA's record still
  carries every refusal and obligation ARA holds.
- **Adopted baselines.** If an operator adopted a package's previous rules for an operation that never went
  LIVE, recovery falls back to the bank's own baseline for that operation. A later package that expects the
  adopted rules is then refused until it is adopted again.
