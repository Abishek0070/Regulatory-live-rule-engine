# Demo Bank quick start

The Demo Bank is a synthetic bank (fictional customers, nothing real) that enforces regulatory rules locally. It runs on
its own; it does not need ARA, RIA, CMA or REA installed, and it never needs an administrator database credential.

## 1. Install (fresh clone)

```sh
git clone https://github.com/Abishek0070/Regulatory-live-rule-engine.git && cd Regulatory-live-rule-engine
git switch feature/demo-bank-only        # until the pull request is merged
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt python-dotenv pytest
```

`python-dotenv` lets the helper scripts read a `.env` file; without it they read environment variables only.
`pytest` is for the tests (section 5). Embedding search (`fastembed`) is a CMA/REA concern and is not needed here.

## 2. Connect to the already-provisioned database (no migrations, no seeds)

The shared Supabase project (Prism-DemoBank) is already provisioned: migrations 001-010, the nine controls (all
`PENDING`), the 24-customer seed, the 100-customer / 150-account population and the sealed 36,000-row historical dataset.
**Do not run migrations, seeds or `provision_pooler.py` against it.** You need only:

1. A restricted login from the database owner. For the app that is `bank_runtime`; the helper scripts can also use
   `bank_cma_rea` (read-only). Passwords are shared privately and never committed.
2. The Supabase root CA certificate (dashboard > Database > SSL configuration > download). Keep it outside the repo.
3. The Session Pooler URL: user `<role>.<project-ref>`, host `aws-0-ap-southeast-1.pooler.supabase.com`, port `5432`,
   database `postgres`, `sslmode=verify-full` and `sslrootcert` set. Percent-encode special characters in passwords.

```sh
cp demo_bank/.env.example demo_bank/.env      # fill in the placeholders; never commit demo_bank/.env
```

## 3. Start the Demo Bank

```sh
set -a; source demo_bank/.env; set +a
python -m demo_bank                            # http://127.0.0.1:8100/  (change with DEMO_BANK_PORT)
```

Open **http://127.0.0.1:8100/**. Accounts shows 150 accounts for 100 customers; Live operations has the traffic generator.

A new instance id is *unenrolled* and holds every payment. `python -m demo_bank enroll` enrolls it once as STANDALONE
(the bank's own baseline only) when no ARA key or token is set. That is permanent for that instance id, so use your own
`DEMO_BANK_INSTANCE_ID` (`bank-main` is kept unenrolled for ARA's signed enrollment). Without enrolling you can still
browse accounts, transactions and reconciliation.

## 4. Check the connection (restricted logins only)

```sh
set -a; source demo_bank/.env; set +a
python deploy/bank/expand_population.py plan      # offline: the population plan and its checksum
python deploy/bank/expand_population.py verify    # read-only: live bank matches the plan, ledger reconciles
python deploy/bank/provision_pooler.py verify-history   # read-only: sealed dataset checksum (needs PRISM_NEW_BANK_ARA_URL)
python deploy/bank/smoke_runtime.py               # read-only startup and restart check as bank_runtime
```

These use the project identity check and `verify-full` TLS. `provision_pooler.py` is pinned to one project and its other
actions (migrations, creating logins, loading data) need the administrator login: provisioning only, not for teammates.
If a restricted login lacks a privilege an operation needs, the operation reports it; do not ask for wider grants.
For your own separate bank project use the psql steps in `deploy/bank/README.md` instead.

## 5. Disposable local database tests (separate from the shared database)

Tests never touch the shared project. They need a **local, disposable** PostgreSQL 16 with the `vector` extension and a
superuser URL (for example `docker run --rm -e POSTGRES_PASSWORD=<pw> -p 55444:5432 pgvector/pgvector:pg16`):

```sh
export PRISM_BANK_TEST_ADMIN_URL=postgresql://postgres:<pw>@127.0.0.1:55444/postgres
python -m pytest -q tests/test_bank_contract.py tests/test_bank_clean_migration.py tests/test_historical_samples.py \
  tests/test_population_expansion.py tests/test_demo_bank_service.py tests/test_demo_bank_engines.py \
  tests/test_bank_export_verifier.py tests/test_provision_pooler.py tests/test_prism_rules_analysis.py \
  tests/test_prism_rules_differential.py
```

Use a clean cluster: the tests create and drop their own databases and roles, and refuse a cluster that already has them.
The ARA-dependent Demo Bank tests (rollout, holds, outage, recovery) live on the full integration branch.
