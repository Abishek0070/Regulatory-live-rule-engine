# Demo Bank deployment pack (bank project)

Bank-only extract of the deployment notes. Migrations 002-010 are bank migrations; the PRISM-side packs (PRISM migrations 010-012) are not part of this branch. Table-name note: the Session Pooler utility is pinned to the Prism-DemoBank project; the population expansion script is deploy/bank/expand_population.py (see docs/prism-demobank.md).

## Steps

| Step | File | Writes? | Run as |
|---|---|---|---|
| 1 | `deploy/bank/00_preflight.sql` | no (read-only transaction) | migration administrator |
| 2 | `bank_repository/migrations/002`, `003`, `004` | yes | migration administrator |
| 3 | `bank_repository/migrations/005`, `006`, `007`, `008`, `009` (009: library provenance, additive), then `010_historical_samples` and `deploy/bank/31_history_access.sql` (backtesting samples; ARA read-only) | yes | migration administrator |
| 4 | `deploy/bank/30_memberships.sql`: role memberships (**before** the registry: the registry maintainer login must hold `bank_controls_admin`) | memberships only | migration administrator |
| 5 | `bank_repository/contract/control_registry.sql`: the nine controls, verified against the bank's export | registry rows, all `PENDING` | login holding `bank_controls_admin` |
| 6 | `bank_repository/seeds/operational_synthetic.sql` | synthetic rows | `demo_bank_teammate` (after step 4) or the administrator |
| 7 | `deploy/bank/90_verify.sql` | no (read-only transaction) | migration administrator |

```sh
psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -v bank_project_ref=<bank project ref> -f deploy/bank/00_preflight.sql
for m in 002_operational 003_derived_views 004_assurance_contract; do
  psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/migrations/$m.sql; done
python deploy/bank/verify_export.py bank_repository/contract/demo-bank-rules-export.json   # VERIFIED, offline
for m in 005_enforcement 006_enforcement_journal 007_ledger_adjustments 008_operational_access 009_library_provenance 010_historical_samples; do
  psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/migrations/$m.sql; done
psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -v runtime_login=<..> -v controls_login=<..> \
  -v ara_bank_login=<..> -f deploy/bank/30_memberships.sql
psql "$BANK_CONTROLS_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/contract/control_registry.sql
psql "$BANK_TEAMMATE_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/seeds/operational_synthetic.sql   # synthetic bank only
psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -f deploy/bank/90_verify.sql
```

**Session Pooler provisioning (no IPv4 add-on).** `deploy/bank/provision_pooler.py` applies migration 001, creates the
restricted logins, ingests the control library and runs the pack files through the Session Pooler, reusing
`bank_repository`'s own `verify_dsn` guard, migration and ingestion unchanged (verify-full TLS, project identity,
project `eyvdemzaiaqxlanjmmas` only). `deploy/bank/smoke_runtime.py` starts the Demo Bank as the restricted runtime login.
See `docs/prism-demobank.md`.

**D8, as confirmed.** `demo_bank_teammate` inherits `synthetic_bank_ingestor`, which reads and inserts on the
granted ingestion tables. Migrations 002-007 give neither role anything on the new tables. The additional
operational permissions are designed here, for review:

| Role or login | Operational rows | Writes | Never |
|---|---|---|---|
| `synthetic_bank_reader` (existing CMA/REA login) | none | none | changed: it keeps column `REFERENCES` on the 27 contracted fields only |
| `synthetic_bank_seeder` (new in 008), granted to `demo_bank_teammate` | read | `INSERT` on the 12 operational tables, calendar, loan products | `UPDATE`, `DELETE`, control library, `bank_assurance`, enforcement and journal tables |
| `synthetic_bank_operator` (004, narrowed by 008), granted to a new runtime login | read | `INSERT` on customers, accounts, payments, ledger entries and the enforcement records; `UPDATE` only on `payments(status, screening_result)`, `accounts(balance_paise, frozen)` and the 004/005 state columns | `DELETE`; writes to the eight tables behind DATABASE_ONLY operations; registry; library |
| `bank_controls_admin`, granted to a registry maintainer login | none | the implementation registry | operational rows; deletes |
| `bank_assurance_reader` + `synthetic_bank_reader`, granted to ARA's bank login | none | none | operational rows |

`30_memberships.sql` refuses the grants unless the teammate, runtime, controls and ARA logins are four
different plain logins. So the teammate cannot run payments or mark a control IMPLEMENTED, and the runtime
cannot change the registry. No login receives administrator attributes, and the existing reader account is
untouched.

**D9.** The bank has no business-day calendar (confirmed). Migration 002 creates `bank.business_calendar`
empty, and only the synthetic seed fills it (2025-2027, provisional). The bank must supply its real holiday list
before a business-day control is enforced.

**Registry requirements are unchanged:**
- every control stays `PENDING`;
- the `CHECK` constraint still refuses `IMPLEMENTED` without a matching hash, confirmed scope, bank execution
  evidence and independent verification.

The registry now holds all nine controls as `LIVE_EXPORT`, with the hash REA computes from the exported
definition. A stored definition is not an enforced one:
- **IMPLEMENTED** needs the evidence above;
- **IN_FORCE** is only what ARA put in force on a bank instance through a signed release.

The registry records neither for these nine, so all stay `PENDING`.

