# Bank migration pack P3: operational data, field contract and control registry

**For:** the bank project's database reviewer (Abhishek), before anything is applied to the live bank.
**Status:** tested on disposable local PostgreSQL 16.2 with pgvector 0.6.2 only. Nothing has been applied to Supabase.
**Updated 2026-12-12** with the bank owner's confirmed facts (section 10), least-privilege migration 008, the
deployment pack `deploy/bank/` and the export verifier `deploy/bank/verify_export.py`. The full bank deployment
order, including 005-008, is in `deploy/README.md`.

## 1. What this pack changes

Every change is additive. Migration `001.sql`, every control-library table, row and constraint, and every
existing grant are unchanged. Only one privilege is added on the library:
`bank_controls_admin` may `SELECT` from `bank.rules` and `bank.rule_clauses`. The test compares rows,
constraints and privileges before and after the migrations.

| Order | File | Kind | Applied by | Purpose |
|---|---|---|---|---|
| 1 | `migrations/002_operational.sql` | migration | migration admin | 14 tables in `bank`: calendar, customers, accounts, payments, ledger, reversals, disputes, grievances, liquidity reviews, loan products, facilities, disbursements, prepayments, disclosures |
| 2 | `migrations/003_derived_views.sql` | migration | migration admin | `bank.business_days_after()`, `bank.local_date()` and 6 views that derive rule fields |
| 3 | `migrations/004_assurance_contract.sql` | migration | migration admin | schema `bank_assurance` (operations, field contract, control registry); roles `synthetic_bank_operator`, `bank_controls_admin`, `bank_assurance_reader`; grants |
| 4 | `contract/control_registry.sql` | governed data | a login holding `bank_controls_admin` | the nine existing controls, all `PENDING` |
| 5 | `seeds/operational_synthetic.sql` | synthetic data | migration admin, or `demo_bank_teammate` after 008 | local and staging banks only |
| later | `migrations/005`-`007` | migration | migration admin | Demo Bank enforcement records, journal, reset adjustments (P6, P7) |
| later | `migrations/008_operational_access.sql` | migration (privileges only) | migration admin | narrows `synthetic_bank_operator`; adds `synthetic_bank_seeder` |

- **Guards:** each migration refuses to run out of order or twice. The seed refuses to run before the
  `meridian-demo` profile exists, and refuses a second run. The registry fails with a foreign-key error if
  any rule version it names is absent, so it cannot silently register the wrong version.
- **`migrate()`:** `bank_repository.connection.migrate()` still applies only `001.sql`. Files 002–004
  are applied with `psql` (commands in section 8). Changing `migrate()` would change code CMA depends on,
  so it is left for your decision.

## 2. The nine existing controls

The library predicate is a compliance condition. A rule engine enforces its violation, scoped to the
decision point. Each library field name is reused verbatim as the operational column name; only the
table prefix is new.

| Rule, version | Source | Linked clause | Operation | Field REA will discover | PostgreSQL type | Runtime type (psycopg) | Units | Source or derivation | Missing data | Verification |
|---|---|---|---|---|---|---|---|---|---|---|
| `ack-days` v1: ack_days ≤ 2 | repository fixture | DISPUTE v1 `ack` | `dispute.ack_sla` | `card_dispute_sla.ack_days` | integer | int | business days | `card_disputes.opened_at` to `acknowledged_at` (today while open), bank calendar | NULL = unknown (calendar gap) | hash `03a80033…3c7a`; **verified against the live export** |
| `channel-cap` v1: amount_inr ≤ 75000 | repository fixture | CHANNEL-SOP v1 `cap` | `payment.release` | `payments.amount_inr` (scope: `origin_channel`, `transaction_scope`) | numeric(18,2) | Decimal | INR | generated: `amount_paise / 100` | never null | hash `926c05a2…5ed2`; **verified** |
| `mobile-cap` v1: amount_inr ≤ 100000 | repository fixture | TRANSFER v2 `limits` (parent `scope`) | `payment.release` | `payments.amount_inr` (scope: `customers.segment`, `origin_channel`, `transaction_scope`) | numeric(18,2) | Decimal | INR | generated: `amount_paise / 100` | never null | hash `f2102510…688b`; **verified** |
| `pre-release` v1: screened = true | repository fixture | SCREEN v1 `check` | `payment.release` | `payments.screened` (scope: `transaction_scope`) | boolean | bool | — | generated: `screening_result IN (CLEAR, HIT)` | never null; `screening_result` separates NOT_STARTED from PENDING | hash `c5776701…84b4`; **verified** |
| `grievance-ack`: ack_business_days ≤ 1 | **live export** (GRIEVANCE v1 `ack`, parent `scope`, from 2025-07-01) | see `docs/bank-rules-export-verification.md` | `grievance.sla` | `grievance_sla.ack_business_days` (scope: `customer_segment`) | integer | int | business days | `grievances.received_at` to `acknowledged_at`, bank calendar | NULL = unknown | hash `f5f8c8d0…ec59`; **verified** |
| `grievance-escalation`: escalation_business_days ≤ 2 | **live export** (GRIEVANCE v1 `escalation`, parent `scope`) | see `docs/bank-rules-export-verification.md` | `grievance.sla` | `grievance_sla.escalation_business_days` (flag `escalation_applicable`) | integer | int | business days | HIGH only: to the earlier of escalation and resolution | NULL = not applicable when flag false, else unknown | hash `fbe003b4…2ad9`; **verified**; escalation target not modelled |
| `liquidity-reviewed`: reviewed_same_business_day = true | **live export** (LIQUIDITY v1 `review`, system `liquidity`) | see `docs/bank-rules-export-verification.md` | `liquidity.daily_review` | `liquidity_review_status.reviewed_same_business_day` | boolean | bool | — | review date (Asia/Kolkata) = business date | NULL = unknown while the date is open | hash `51443a36…fe52`; **verified**; buffer-calculation condition differs from the view |
| `prepayment-charge-block`: eligible_…_charge_inr = 0 | **live export** (PREPAY-DEMO v1 `fee-block`, from 2026-01-01) | see `docs/bank-rules-export-verification.md` | `loan.prepayment_charge` | `prepayment_charge_check.eligible_personal_floating_rate_prepayment_charge_inr` (flag `charge_rule_applicable`) | numeric(18,2) | Decimal | INR | `charge_paise / 100` when individual, non-business, floating, personal | NULL = not applicable (inputs are NOT NULL) | hash `c139ce0e…8bb8`; **verified**; sanction-or-renewal date condition missing from the view |
| `prepayment-disclosure-check`: …disclosed… = true | **live export** (PREPAY-DEMO v1 `disclosure`, from 2026-01-01) | see `docs/bank-rules-export-verification.md` | `loan.disbursement` | `loan_disclosure_status.prepayment_terms_disclosed_in_sanction_and_agreement` | boolean | bool | — | sanction letter and agreement both include prepayment terms | never null; a missing document is FALSE | hash `57265466…40ab`; **verified** |

- **The four fixture controls** come from `bank_repository/demo.json`. Their hashes are REA's parent
  checksum, `sha256(canonical(definition))`, and the tests show they equal REA's `digest()` of the stored
  `bank.rules.definition`.
- **The five formerly user-reported controls** now come from the bank's live export (2026-12-12). Their conditions
  equal the DBeaver listing. `tests/fixtures/bank_reported_controls.json` is generated from the export, with
  the metadata the export lacks marked as labelled placeholders.
- **What closes the gap:** the read-only live export. Compare each live definition's hash with the
  registry, and register the true versions. `deploy/bank/verify_export.py EXPORT.json` does this offline: it
  computes REA's `digest()` of every definition, checks the four fixture hashes, the versions, the linked
  clauses with their conditions and exceptions, and the field contract, and writes a proposed registry (all
  `PENDING`, source `LIVE_EXPORT`) and a replacement test fixture to new files. The export has not been
  received yet (2026-12-12).

## 3. Field contract (`bank_assurance.field_contract`, version 1)

27 fields over 7 operations. A field that is not listed is not rule-eligible: ARA's data-contract check
(P4) fails it. This includes every control-library column REA can also discover. Each row records its
justification: an existing control, or a regulatory scenario. No field exists only for a synthetic REA
fixture.

| Operation | Permitted actions | Fields |
|---|---|---|
| `payment.release` | BLOCK, ALERT, GENERATE_ALERT | `payments.amount_inr`, `currency`, `origin_channel`, `rail`, `transaction_scope`, `screened`, `screening_result`, `new_payee`; `customers.segment`, `kyc_status`, `pan_verified` |
| `loan.disbursement` | BLOCK, ALERT, GENERATE_ALERT | `loan_disclosure_status.prepayment_terms_disclosed_in_sanction_and_agreement`, `kfs_required`, `kfs_provided` |
| `loan.prepayment_charge` | BLOCK, ALERT, GENERATE_ALERT | `prepayment_charge_check.charge_rule_applicable`, `eligible_personal_floating_rate_prepayment_charge_inr` |
| `dispute.ack_sla` | ALERT, GENERATE_ALERT | `card_dispute_sla.ack_days`, `acknowledged` |
| `grievance.sla` | ALERT, GENERATE_ALERT | `grievance_sla.ack_business_days`, `customer_segment`, `priority`, `escalation_applicable`, `escalation_business_days` |
| `liquidity.daily_review` | ALERT, GENERATE_ALERT | `liquidity_review_status.reviewed_same_business_day` |
| `payment.reversal_sla` | ALERT, GENERATE_ALERT | `payment_reversal_sla.reversal_business_days`, `reversed`, `compensation_paid_inr` |

- **Types:** every field has a PostgreSQL type that REA discovers: text, boolean, integer, or
  numeric with scale 2. Its psycopg type is str, bool, int or Decimal respectively.
- **Money:** money is stored as integer paise, and INR columns are exact `numeric(18,2)`. The money
  test follows paise to an exact INR value and into both evaluators:

  | Stored paise | INR value | Channel-cap trigger (`amount_inr GT 75000`) |
  |---|---|---|
  | 7499999 | `Decimal('74999.99')` | NO_MATCH |
  | 7500000 | `Decimal('75000.00')` | NO_MATCH |
  | 7500001 | `Decimal('75000.01')` | MATCH |

  REA's evaluator and `prism_rules` agree on all three.
- **Exact analysis needs the scale:** P2's analysis proves `GT 75000` ≡ `GTE 75000.01` only with
  scale 2. Without a scale it finds the counterexample 75000.005. The analysis must therefore take each
  scale from this contract.
- **Backup Demo Bank:** it sent rules `amount / 100` as a binary float. This contract replaces that.
- **`amount_paise` is always the INR debit amount.** `currency` is what the beneficiary receives (INR
  when DOMESTIC), so `amount_inr` is always INR.

### What NULL means, and what enforcement will do (D2, implemented in P6)

| `null_meaning` | When NULL occurs | Live enforcement | Shadow evaluation |
|---|---|---|---|
| `NEVER_NULL` | Invalid input (the column is NOT NULL or derived from NOT NULL inputs) | HOLD the operation | `shadow_incomplete` |
| `UNKNOWN` | Not known: a calendar gap, or today's liquidity date still open | HOLD the operation | `shadow_incomplete` |
| `NOT_APPLICABLE` | Its applicability flag is FALSE: the control does not apply | Evaluate with REA semantics (the condition is false) | Compare normally |
| `NOT_APPLICABLE` with the flag TRUE | Unknown | HOLD | `shadow_incomplete` |

- **NULL is never zero or false.** A not-applicable prepayment is NULL; an eligible one with no
  charge is `0.00`. A screening that hasn't started is `NOT_STARTED`, not `false`.
- **Missing documents are false, not NULL.** `bank.loan_disclosures` is the system of record, so a
  document with no row is a known FALSE.

## 4. Business days (D9: the bank has no calendar; this one is provisional)

The bank owner confirmed (2026-12-12) that the bank has **no existing business-day calendar**. Migration 002
creates `bank.business_calendar` empty, and only the synthetic seed fills it. The bank must therefore supply
and approve its holiday list and counting convention before any business-day control is enforced. Until then
every business-day field below is computed from the synthetic calendar only.

- **Calendar:** `bank.business_calendar`, one row per date per bank. The seed covers 2025–2027.
  Saturdays, Sundays and three synthetic national holidays a year (Republic Day, Independence Day,
  Gandhi Jayanti) are not business days.
- **Time zone:** Asia/Kolkata, applied inside the views, whatever the session or server time zone. The
  tests read in a UTC session. A review at 23:30 IST (18:00 UTC) still counts on its business date.
- **Counting:** the count is the business days *d* with start < *d* ≤ end. The start day is not counted;
  the end day is. There is no intra-day cut-off. An open item is counted to today.
  - Fri 6 Nov to Tue 10 Nov 2026 = 2.
  - Thu 1 Oct to Mon 5 Oct 2026 = 1, because Gandhi Jayanti and the weekend are skipped.
- **Calendar gaps:** if any date in the range is missing from the calendar, the count is NULL (unknown).
  It never falls back to a weekday guess. The calendar must therefore be extended before 2028.
- **Liquidity:** `liquidity.daily_review` is evaluated after the business date closes, at midnight
  Asia/Kolkata. Before that, an unreviewed date is NULL.

## 5. Roles and grants

| Role | Kind | Grants added by 004 | Can read operational rows |
|---|---|---|---|
| `synthetic_bank_reader` (existing; CMA and REA runtime login) | existing | column `REFERENCES` on the 27 contracted fields only, generated from the contract | **No.** Every new table and view refuses `SELECT`. Columns are visible in `information_schema` (D8). |
| `synthetic_bank_ingestor` (existing) | existing | none | No |
| `demo_bank_teammate` (existing login) | existing; inherits `synthetic_bank_ingestor` (confirmed) | none from 002-007; `synthetic_bank_seeder` only through `deploy/bank/30_memberships.sql`, after review | Only through the seeder role (`SELECT, INSERT`) |
| `synthetic_bank_operator` | new, NOLOGIN | `USAGE` on `bank`; `SELECT, INSERT, UPDATE` on the 12 operational tables; `SELECT` on calendar, loan products and the 6 views; `EXECUTE` on the 2 functions. No `DELETE`, no library, no `bank_assurance`. **008 narrows it** to what the Demo Bank executes: `INSERT` on customers, accounts, payments and ledger entries; `UPDATE` only on `payments(status, screening_result)` and `accounts(balance_paise, frozen)`; read-only on the eight tables behind DATABASE_ONLY operations | Yes |
| `synthetic_bank_seeder` | new in 008, NOLOGIN | `SELECT, INSERT` on the 12 operational tables, calendar and loan products. No `UPDATE`, `DELETE`, library, `bank_assurance` or enforcement tables | Yes |
| `bank_controls_admin` | new, NOLOGIN | `SELECT` on `bank.rules`, `bank.rule_clauses` and the contract; `SELECT, INSERT, UPDATE` on `bank_assurance.control_implementations` | No |
| `bank_assurance_reader` | new, NOLOGIN | `SELECT` on `bank_assurance` (for ARA's bank login in P4) | No |

- **No login was created or changed.** `bank_cma_reader` gains nothing.
- **Function `EXECUTE` is revoked from PUBLIC.** `bank_assurance` is revoked from PUBLIC, `anon` and
  `authenticated`.

## 6. Control registry: when a control may be IMPLEMENTED

A `CHECK` constraint refuses `IMPLEMENTED` or `PARTIALLY_IMPLEMENTED` unless all of the following hold:

1. **Matching rule version and hash:** the definition is not `USER_REPORTED`, and `definition_sha256`
   is present (REA's parent checksum format). The tests compare it with the stored definition.
2. **Confirmed operation scope:** `scope_confirmed_by` and `scope_approved_by` are present and are
   different people.
3. **Bank execution evidence:** `baseline_rule_id`, `baseline_version`, `baseline_sha256` and
   `bank_test_report_sha256` are present (P4 baseline, P6 execution).
4. **Independent verification:** `verified_by` is present and differs from `baseline_author`.

All nine controls are registered `PENDING` with a reason. The tests confirm five premature transitions
are refused.

- **Both mobile caps are kept as separate rows, with their own scopes:**
  - `mobile-cap`: retail domestic mobile, ≤ 100,000.
  - `channel-cap`: the channel processor, all domestic mobile, ≤ 75,000.
- **A ₹90,000 domestic mobile transfer** violates `channel-cap` and satisfies `mobile-cap`. The same
  amount from a branch matches neither, because branch transfers use separate controls. Which cap binds
  stays a bank decision (D12).

## 7. Findings for the reviewer

1. **REA sees the new tables' foreign-key definitions.** REA's `bank_context()` lists foreign keys from
   `pg_constraint`, which privileges don't filter. It therefore also receives the 16 foreign-key
   definitions of the new tables, which name uncontracted key columns such as `debit_account_id`. These
   are names, not rows. ARA's data contract refuses those columns as rule fields.
2. **REA discovers 60 library columns, as before.** They include `rules.id`, `clauses.body` and
   `versions.version`, and are unchanged by this pack. REA may draft on them; the field contract (P4)
   refuses them.
3. **CMA's library `Predicate.evaluate` mishandles Decimal values from the database:**
   - `lte` and `gte` return `None`, as if the value were missing;
   - `eq 0` against `Decimal('0.00')` returns `False`.

   CMA evaluates JSON scenario facts today, so its behaviour does not change. Anyone wiring database
   values into it must convert them first. CMA is unchanged.
4. **Visibility through REFERENCES works locally on tables and views.** Confirm it on the live project
   before relying on it (D8). The bank owner confirmed the existing role layout (2026-12-12):
   `demo_bank_teammate` inherits `synthetic_bank_ingestor`, which reads and inserts on the granted ingestion
   tables. Neither role is given anything on the new operational tables by 002-007. The extra operational
   permissions are designed in 008 and `deploy/bank/30_memberships.sql`, for review.

## 8. Commands

Local verification uses a disposable cluster only. The database URL is a superuser on that cluster; the
password comes from a pgpass file.

```sh
initdb -D /path/to/bank-review -U bank_review_admin -A scram-sha-256 -E UTF8 --locale=C --pwfile=<file>
pg_ctl -D /path/to/bank-review -o "-c listen_addresses=127.0.0.1 -c port=55444 -c unix_socket_directories=''" -w start
PRISM_BANK_TEST_ADMIN_URL=postgresql://bank_review_admin@127.0.0.1:55444/postgres \
  python -m pytest tests/test_bank_clean_migration.py tests/test_bank_contract.py -q
```

The tests create their own databases and bank roles and drop them afterwards. They refuse a cluster
that already has bank roles.

Applying to a bank project, after approval:

```sh
psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/migrations/002_operational.sql
psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/migrations/003_derived_views.sql
psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/migrations/004_assurance_contract.sql
# after confirming every rule version named in it, as a login holding bank_controls_admin:
psql "$BANK_CONTROLS_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/contract/control_registry.sql
# synthetic bank only:
psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/seeds/operational_synthetic.sql
```

Read-only checks afterwards, run as the CMA and REA runtime login:

```sql
SELECT table_name || '.' || column_name AS field, data_type FROM information_schema.columns
WHERE table_schema = 'bank' AND table_name IN ('payments','customers','card_dispute_sla','grievance_sla',
  'liquidity_review_status','prepayment_charge_check','loan_disclosure_status','payment_reversal_sla')
ORDER BY 1;  -- expect exactly the 27 contracted fields
SELECT 1 FROM bank.payments LIMIT 1;  -- expect: permission denied
```

## 9. To confirm before any live deployment

- **The live control library:** the true versions, clauses, systems and effective dates of all nine
  controls; whether the four fixture controls match their hashes; and the definitions of the five
  user-reported controls (the read-only export).
- **The live `postgres` role:** it can create roles and grant on schema `bank`. Locally, a superuser
  applied the migrations.
- **Default privileges:** schema `bank` has no default privileges that would grant `anon`,
  `authenticated` or `service_role` access to new tables (`\ddp`).
- **D8 on the live project:** column `REFERENCES` makes fields visible without row access
  (`deploy/bank/90_verify.sql` checks the grants; visibility itself must be tried as the reader login).
- **PostgreSQL version:** 15 or later, for `security_invoker` views, with Asia/Kolkata time-zone data
  (`deploy/bank/00_preflight.sql` checks both).
- **D9:** the bank has no calendar (confirmed). It must supply the real holiday list and approve the counting
  convention.
- **Logins for 30_memberships.sql:** a dedicated Demo Bank runtime login, a registry maintainer login and an
  ARA bank login, all plain logins, all different from `demo_bank_teammate` and from the existing reader.
- **The prepayment control:** its exact applicability conditions.
- **The scopes of the two mobile caps,** and which one binds (D12).

## 10. Confirmed by the bank owner (2026-12-12)

| Fact | Effect on this pack |
|---|---|
| The bank project ref is confirmed and separate from PRISM's | `deploy/bank/00_preflight.sql` refuses any database whose `bank.repository_identity` names another project, or that has PRISM's `regulatory` schema |
| `demo_bank_teammate` inherits `synthetic_bank_ingestor`: read and insert on the granted ingestion tables | Preflight checks it. 002-007 grant neither role anything on the new tables |
| Additional operational permissions must be designed and reviewed | Migration 008 (operator narrowed, seeder role added) and `deploy/bank/30_memberships.sql` (four separate logins), both for review; `deploy/bank/90_verify.sql` checks the result |
| The bank has no business-day calendar | D9 stays provisional: the synthetic seed's calendar is the only one, and the bank must supply its own |
| The nine-rule export | Received and **verified** (`docs/bank-rules-export-verification.md`). The registry holds all nine as `LIVE_EXPORT` with REA hashes, all `PENDING`. Two clause conditions differ from the P3 views (reported, not resolved), and document, system and parent-clause metadata are missing from the export |
