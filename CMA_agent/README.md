# PRISM CMA

The standalone normalization failure, provider network diagnosis and verified RBI/SEBI reruns are recorded in [the normalization failure report](docs/NORMALIZATION_FAILURE_REPORT.md). The separate Supabase RIA handoff feature has been retired; local JSON import remains available on Compliance Mapping.



Agent 02 automatically processes authorized Orchestrator tasks. Monitor the read-only inbox, execution, results and review queue at http://127.0.0.1:5173. Open Compliance Mapping and drop a provisional RIA JSON task to run an independent demonstration and inspect the result on the same page. See the [autonomous workspace guide](docs/REACT_FRONTEND_GUIDE.md).





**Terminal 1 - PostgreSQL and FastAPI** (start Docker Desktop first)



```powershell

Set-Location D:\CMA

docker compose up -d db

$env:GEMINI_MODEL = 'gemini-flash-lite-latest'

.\.venv\Scripts\python.exe -m scripts.local_console

```



**Terminal 2 - React**



```powershell

Set-Location D:\CMA\frontend

npm.cmd run dev

```



Open **http://localhost:5173** directly. The existing workspace already has its dependencies. On a fresh frontend checkout run `npm.cmd ci` once before starting Vite. Live mapping uses the existing Gemini configuration and requires network access.



For a separate local database, Compose exposes PostgreSQL on loopback port 55432 because the host PostgreSQL 17 service occupies 5432. Set POSTGRES_PASSWORD locally before running `docker compose up -d db`. The initial migration enables pgvector for a fresh volume. The administrator credential is for provisioning only.



See [development progress](docs/DEVELOPMENT_PROGRESS.md) for verified behavior and [the implementation plan](docs/IMPLEMENTATION_PLAN.md) for future phases.



## Generic RIA comparison checkpoint



The CMA-only structured coverage model is separate from the REA T06 DSL. Migration 006 adds tenant-scoped coverage. Migration 007 contains historical document trust records, which the current generic mapping eligibility path no longer consults. To add the two clearly marked synthetic CASH policy/control coverage records on an existing local database, run:



```powershell

Set-Location D:\CMA

.\.venv\Scripts\python.exe -m alembic upgrade head

.\.venv\Scripts\python.exe -m scripts.seed_development_coverage

```



The seed is additive and idempotent. Synthetic bank coverage may be used only in the loopback local demo with `CMA_DEVELOPMENT_EVIDENCE=1`; `scripts.local_console` enables this for that profile. Production modes still require authoritative coverage. A browser upload is labelled `LOCAL_DEMO`; it does not assert RIA verification. The index freshness check compares every source record with its expected MiniLM chunks before allowing an absence proof. The latest run and comparator limitations are recorded in [development progress](docs/DEVELOPMENT_PROGRESS.md).



### Fictional multi-domain development knowledge



This optional dataset has 50 fictional policies, 50 linked controls and 100 structured coverage assertions across ten domains. It does not add executable REA rules or establish completeness of an actual bank repository. Apply it to the existing database without resetting data:



```powershell

Set-Location D:\CMA

.\.venv\Scripts\python.exe -m alembic upgrade head

.\.venv\Scripts\python.exe -m scripts.seed_multidomain_knowledge --tenant BANK-001 --dry-run

.\.venv\Scripts\python.exe -m scripts.seed_multidomain_knowledge --tenant BANK-001 --apply

$env:HF_HUB_OFFLINE='1'

.\.venv\Scripts\python.exe -m scripts.index_kb

.\.venv\Scripts\python.exe -m scripts.reconcile_development_inventory --tenant BANK-001

```



The local fixture `data/ria_inputs/multidomain_synthetic_v3.json` can be uploaded on Compliance Mapping. Its four outcomes remain pending owner approval. Reconciliation proves only the named synthetic dataset, domain and source type; other bank records remain outside that completeness claim. The provider model configured in `.env` must be available for live normalization.



### Generic RIA and signed Orchestrator checks



The generic RIA path now records duty categories and distinct normalization failure codes. Grounded procedural policy/control duties may reach structured comparison without an invented predicate; threshold, deadline and conditional duties still require their material terms. Each generic result states provisional REA T06 representability separately from its compliance classification. No rule proposal, approval or direct REA handoff is created by this assessment.



To exercise the existing local Orchestrator-compatible signed boundary, run `.\.venv\Scripts\python.exe -m scripts.verify_orchestrator_simulation` while the loopback backend is running. It checks a fresh signed submission, replay rejection, idempotent retry, authenticated lookup, pending approval, the audit chain and the generic result schema. This is a local contract simulation, not a live team Orchestrator. Baseline per-obligation RIA blockers are in [RIA blocker diagnostics](docs/RIA_BLOCKER_DIAGNOSTICS.md); measured changes are in [development progress](docs/DEVELOPMENT_PROGRESS.md).



## Shared banking repository

Use the existing database on port 55432. See docs/Shared_Database_Schema.md, docs/Shared_Knowledge_Base.md and docs/REA_Integration_Guide.md. Run these modules from the workspace root with .venv/Scripts/python: -m alembic upgrade head, -m scripts.seed, -m scripts.index_kb, -m scripts.evaluate, -m pytest -q, and -m scripts.package_rea. For the live mapping smoke set GEMINI_MODEL to a supported model (gemini-2.5-flash was verified), then run -m scripts.smoke_shared. This smoke uses a temporary database role and rolls it back. The repository viewer requires a tenant-scoped reader DATABASE_URL; launch with -m streamlit run dashboard/shared.py. The viewer and API task lifecycle are separate at this checkpoint.



The latest permanent-reader setup, secured FastAPI launch and interactive dashboard instructions are in docs/REA_Integration_Guide.md. The 30 November permanent authentication checkpoint supersedes the earlier foundation-only status. To reproduce the CARD scenario on a new installation run scripts.seed_card after baseline seeding, then scripts.index_kb. Use scripts.verify_live for the five live cases and scripts.verify_secure for the signed hub smoke.




The same Compliance Mapping page accepts generic version 1.0 RIA JSON such as data/ria_inputs/c1.json. It preserves every obligation, runs actual normalization and tenant-scoped retrieval, and shows an explicit review result when upstream provenance or deterministic coverage proof is missing. This review result uses a provisional schema and awaits team approval. See docs/RIA_TO_CMA_MAPPING.md and docs/RIA_RESULT_CONTRACT_PROPOSAL.md.



The provisional signed Orchestrator assertion replacing CMA's duplicate PDF check is described in [RIA provenance contract](docs/RIA_PROVENANCE_CONTRACT.md). Local console uploads are labelled `LOCAL_DEMO`; they never assert upstream RIA verification.



### Original C1 and SEBI synthetic bank comparison



The unchanged `data/ria_inputs/c1.json` and `data/ria_inputs/ria_v3.json` can be uploaded through Compliance Mapping. The loopback backend attaches a fixed BANK-001 fictional bank dataset scope in its signed local Orchestrator envelope. The browser cannot select the dataset or an approval identity. This demonstrates synthetic policy/control comparison; it does not certify the regulator source or a real bank.



To provision the additive development records on an existing database:



```powershell

Set-Location D:\CMA

.\.venv\Scripts\python.exe -m scripts.seed_original_ria_coverage --tenant BANK-001 --dry-run

.\.venv\Scripts\python.exe -m scripts.seed_original_ria_coverage --tenant BANK-001 --apply

$env:HF_HUB_OFFLINE='1'

.\.venv\Scripts\python.exe -m scripts.index_kb

.\.venv\Scripts\python.exe -m scripts.reconcile_development_inventory --dataset original-ria --tenant BANK-001

```



Start Docker and the two-terminal app as described above. `scripts.local_console` supplies the fixed `DEV-CMA-ORIGINAL-RIA:1.0` scope only in loopback demo mode. See [the 37-obligation matrix](docs/ORIGINAL_C1_SEBI_CLASSIFICATION_MATRIX.md) for actual evidence, gaps, review blockers and the latest persisted results. The dataset adds no authoritative rules and cannot prove real-bank inventory completeness.


