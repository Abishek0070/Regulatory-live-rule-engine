# Verification · 30 November 2026

Existing Windows venv and Docker PostgreSQL/pgvector: two additive Alembic migrations applied; repeated synthetic seeding preserved counts. 13 pytest cases passed. Coverage includes foundational schema and health checks, tenant denial and no update privilege, exact history and checksum mismatch, ordered JSON arrays, nested comparison, review routing, output classification invariants, audit-chain changes and provisional transport replay/tamper rejection. pip check found no broken dependencies.

python -m scripts.evaluate: 60/60 labelled synthetic comparisons matched, including 10 FULL, 10 PARTIAL, 10 NEW and 30 NEEDS_REVIEW. Labels are fixture-authored independently of comparator execution. Data repeats six patterns; broader evaluation and retrieval Recall@5 remain open.

python -m scripts.index_kb: 170 new real vectors, then 0 on repeat. Live scripts.smoke_shared: tenant-scoped hybrid search returned RULE-CASH-1 version 2; hydrated checksum verified; Gemini selected a policy source; LangGraph classified FULL in one attempt. See data/sample_outputs/CMA_LIVE_SMOKE.json. Other sample outputs are contract fixtures. No team validator or final shared security SDK was supplied. Secure transport unit tests use local keys and test replay storage. Full HTTP lifecycle, durable replay, approval workflow and integrated dashboard remain incomplete.


## Permanent-connection contract check, 30 November
28 automated tests passed. These include schema omissions, types, classifications, processing errors, batch results, approval, tenant and checksum checks. FULL, PARTIAL and NEW live attempts via scripts.map_task each stopped at PostgreSQL password authentication for the configured postgres login. No generated output fixture was replaced. Existing verification tests use separate administrative setup credentials and cannot establish permanent reader connectivity. Independent inspection counted 80 rule versions, 36000 transactions and 170 indexed chunks. NEW sample input deliberately references a proposed CARD source absent from the seed; an authenticated run should escalate it until independently evidenced.


## Permanent reader and live verification
31 automated tests passed, including durable replay rejection, recorded review, idempotent retry after simulated failure, task content conflict, signed-approval verification and tenant isolation. Real PostgreSQL, pgvector, MiniLM, Gemini, LangGraph and deterministic comparison generated FULL, PARTIAL and NEW artifacts validated against the external JSON Schema. The insufficient clause and unsupported action cases stopped at evidence and requirement validation respectively. The secure ASGI smoke generated a live PARTIAL, retrieved its persisted artifact, rejected replay and passed its signed mock owner decision to mock REA. The Streamlit app test rendered seven tabs. Synthetic comparator score was 60/60 on six authored patterns. Retrieval Recall@5 was 6/6 with one independently specified target policy per query. These small fixture suites do not measure general regulatory performance.

Database totals after additive CARD provisioning: 11 documents, 41 clauses, 41 obligations, 41 policies, 41 sections, 80 rule versions, 36,000 transactions, 173 indexed chunks. CARD added three real vectors and zero rules. Permanent reader login saw only BANK-001. Password and database URL were excluded from logs and artifacts.



## 6 December 2026 - standalone normalization repair

The current all-review RBI/SEBI runs failed on Gemini `httpx2.ConnectError` (Windows socket error 10013); CMA caught only `httpx.RequestError` and showed a generic message. One RBI obligation normalized successfully outside the restricted network sandbox with the configured key/model. The provider helper now retries the correct transport exception three times and emits a safe network diagnostic. Strict source-bound fictional structured inputs bypass Gemini; unsupported source-grounding continues to human review. The separate approved RIA handoff feature was retired without deleting historical database tables or data.

RBI rerun: 6 received, 4 normalized, 1 eligible/compared, 1 PARTIAL, 5 HUMAN_REVIEW. SEBI rerun: 31 received/normalized, 6 eligible/compared, 1 FULL, 1 PARTIAL, 2 NEW, 27 HUMAN_REVIEW. Controlled synthetic: 4 received/normalized, 3 compared, one each FULL/PARTIAL/NEW/HUMAN_REVIEW. All reports validated against the generic CMA_RESULT schema and approval remained PENDING. Python 100 tests passed; React 5 tests, ESLint, TypeScript and production build passed. Chrome opened all six standalone pages with no page errors. Full diagnosis: docs/NORMALIZATION_FAILURE_REPORT.md.
