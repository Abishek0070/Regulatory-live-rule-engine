# Prism-DemoBank (synthetic Demo Bank database)

Project `eyvdemzaiaqxlanjmmas`, Singapore, Session Pooler, `verify-full`. Not Abhishek's projects. CMA and REA still use
their existing `BANK_*` settings; only `PRISM_NEW_BANK_*` variables are used here.

## State (provisioned and smoke-tested)

- Migrations: 001, then 002–008, 009 (library provenance, additive). Memberships (30) ran **before** the registry.
- Library: 9 rules from the bank's export. Definitions, versions and canonical hashes match the registry. All 9 `PENDING`.
- Provenance (`bank_assurance.library_provenance`, 009): 9 `EXPORT_VERIFIED` rules, 9 `SYNTHETIC_PLACEHOLDER` records
  (4 systems, 3 document versions, 2 parent clauses), 1 `REPOSITORY_FIXTURE_UNCONFIRMED` (TRANSFER v2 `scope`).
  Library rows are not edited.
- Logins (no administrator attributes): `demo_bank_teammate`, `bank_ingest`, `bank_cma_rea`, `bank_runtime`,
  `bank_controls`, `bank_ara`. Settings: `PRISM_NEW_BANK_{ADMIN,INGEST,TEAMMATE,READER,RUNTIME,CONTROLS,ARA}_URL`.
- Demo Bank: `python deploy/bank/smoke_runtime.py [--pay N]` starts the unchanged `Bank` as `bank_runtime`. Its startup
  records the clearing account and 25 opening balances. `bank-main` is deliberately unenrolled (ARA's signed record
  enrolls it later). The smoke test enrolls its own instance, `bank-smoke`, STANDALONE (permanent for that instance).

## Deployment-order correction

`30_memberships.sql` runs before `control_registry.sql`, which needs a login that already holds `bank_controls_admin`.
`deploy/README.md` now shows this order.

## 90-day historical sample set (implemented, loaded 2026-12-12)

Dataset `HIST-90D-20261130-S20261130`: 36,000 synthetic `payment.release` inputs, 90 days (2026-09-02 to 2026-11-30 IST),
seed 20261130, reference date 2026-11-30, generator v1, sha256 `83308680d14bbae8b0220163ec299bde98073481cacef6b003a1c24242bf5c3b`.

- **Tables** (migration `010_historical_samples.sql`): `bank.historical_datasets` (provenance, parameters, date range, row
  count, checksum) and `bank.historical_samples`. No link to payments, accounts or the ledger; append-only (update, delete
  and truncate refused for every role); a deferred trigger seals each dataset at commit (row count, numbering, date range).
- **Generator** `deploy/bank/historical_samples.py`: hash-derived draws, no RNG library; same seed gives the same bytes.
  Covers MOBILE/INTERNET/BRANCH/ATM/API, UPI/IMPS/NEFT/RTGS/SWIFT/INTERNAL/CASH (domestic and international), all four
  screening states, verified/unverified PAN and KYC states, and 1,440 boundary rows (240 each at INR 74,999.99, 75,000.00,
  75,000.01, 99,999.99, 100,000.00, 100,000.01).
- **Access:** ARA's login (`bank_ara`) holds `bank_history_reader` (script `31_history_access.sql`): SELECT on the definer
  view `bank.historical_payment_release_inputs` (contracted fields only) and the datasets table. It still cannot read
  payments, accounts, ledger or the samples table. Other logins have no access; CMA/REA discovery is unchanged.
- **ARA:** `agents/ara_agent/historical.py` re-verifies row count and checksum, then yields `context.history` for the
  independent backtest. Historical backtesting (this), live shadow testing and enforcement stay separate; the Demo Bank's
  `records()` and enforcement still use only `bank.payments`.
- **Load / verify:** `provision_pooler.py load-history` and `verify-history` (writes need `--confirm-project`). Loading left
  the operational fingerprint (payments, ledger, balances, decisions) identical.

## Bounded retrieval and the restricted reader (verified 2026-12-12)

- **Batching:** a governed context may name a sealed dataset (`GovernedContext.history_sources`: dataset id, sha256, row count,
  dates) instead of carrying its records. ARA's backtest then reads it as `bank_ara` in keyset batches of
  `contracts.HISTORY_BATCH` (2,000) ordered by `sample_no`, re-computes the checksum as it goes and fails
  (`HistoryIntegrityError`) if the count or checksum differs from the pinned one. Every record is evaluated; figures are
  sums or first-seen, so any batch size gives identical results, and equal to the inline replay of the same 36,000 rows.
  The report carries `history_source` (identity, checksum, batches, verified). Conflict findings over a sealed dataset list
  the first 20 differing records plus the exact count. ARA's connection: `ARA_BANK_HISTORY_URL` and
  `ARA_BANK_HISTORY_PROJECT_REF` (checked by the unchanged `verify_dsn`), or `historical.configure(...)`.
- **Tests:** `tests/test_ara_historical_live.py` (bank_ara, live) and `tests/test_bank_reader_live.py` (CMA and REA with
  temporary `BANK_*` overrides; the originals are asserted unchanged).

## Expanded population (applied 2026-12-12): 100 customers, 150 accounts

`deploy/bank/expand_population.py` (`plan`, `apply --confirm-project`, `verify`). Seed 20261201, version 1, plan checksum
`8dc8ee9bc7d48b3cee0e534a814610f7d1926e8dc491b5d7fc2774d359276e03`. It adds DEMO-C025..C100 (76 customers) and DEMO-025..150
(126 accounts) and never touches the seeded 24 + 24. Rows are inserted by `demo_bank_teammate` (INSERT-only); the Demo Bank's
own startup (`bank_runtime`) then records each opening balance, so balance = opening + postings holds with no extra ledger
entry (postings belong to payments). Re-running adds nothing and stops if an existing row differs from the plan.
Mix of the new customers: 58 individuals and 18 businesses (8 sole proprietors, 4 partnerships, 6 companies); KYC 60 FULL,
7 MINIMUM, 5 PENDING, 4 EXPIRED; PAN unverified for 14; accounts per customer 34 / 34 / 8 for one / two / three; opening
balances INR 14,004.96 to 2,26,85,175.36; 3 frozen. `LiveTraffic` already draws from every unfrozen account in `bank.accounts`.
