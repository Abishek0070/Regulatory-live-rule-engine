# PRISM CMA autonomous workspace

## Run on Windows 11

Start Docker Desktop. In the first PowerShell terminal:

```powershell
Set-Location D:\CMA
docker compose up -d db
.\.venv\Scripts\python.exe -m scripts.local_console
```

In the second terminal:

```powershell
Set-Location D:\CMA\frontend
npm.cmd run dev
```

Open http://127.0.0.1:5173 at normal browser zoom. The existing workspace needs no installation or sign-in. For a fresh developer checkout run Alembic upgrade head with the venv interpreter and npm.cmd ci in frontend. The server uses the configured Gemini account and local embedding cache.

## Follow an incoming task

RIA extracts obligations. The Orchestrator signs and encrypts the task for CMA. CMA validates the sender, tenant, replay ID, workflow and task schema, then commits the intake record before mapping. A PostgreSQL advisory lock serializes duplicates. The browser never drives graph steps. Refreshing a page only reads state.

| Page | Purpose |
|---|---|
| Overview | Workflow ownership, coverage, task activity and review counts |
| Compliance Mapping | Receive obligations, follow actual graph stages, compare rules, inspect evidence and export results in one workspace |
| Mapping History | Search previous assessments and review their reports |
| Human Review | Investigate the recorded reason and original input where available |
| Audit Trail | Inspect recorded outcomes and verify the hash chain |
| Agent Status | Inspect operational, configured, simulated and unverified components |

**Independent test.** Open Compliance Mapping. Drop a provisional RIA task from data/sample_inputs onto Local demonstration input, or choose the file using the keyboard. A valid file starts the signed mock Orchestrator submission automatically. Use the incoming task selector to follow other Orchestrator submissions. The importer is restricted to loopback-demo mode. Reusing a task ID and identical body returns its committed result. For a deliberately new run, use new workflow and task IDs. The fixture name does not determine classification. Another browser tab can observe the inbox and execution without affecting processing.

The output is returned to the Orchestrator; owner approval and subsequent REA delivery are downstream. A pending CMA draft is not proof of approval or delivery. Team RIA schema, T06 validator, final security SDK and REA interoperability are pending.

## Implementation and limits

FastAPI authorizes console reads using the BANK-001 runtime identity. React queries /api/console/overview, /tasks, /tasks/{id}, /progress/{id}, /audit, /integrity and /status. Console POST /tasks signs a demo submission server-side; the real inbound route is /api/v1/a2a/tasks. Node durations are measured inside LangGraph. Older reports can lack captured inputs, receipt times and node-level telemetry. Received-obligation totals start at migration 004_inbox. Recent traces are bounded to 256 runs in the current process. Inbox and final outcomes persist. An interrupted received task requires legitimate hub redelivery; the prototype has no independent background dispatch queue.

The presentation uses a 16px root, light/dark palettes and responsive navigation. Operate the local demo on loopback only. The developer UI cannot approve or deploy rules. A production deployment requires managed identity and the agreed team security adapter.

Run python -m pytest -q with the project interpreter. In frontend run npm.cmd test, npm.cmd run lint and npm.cmd run build (includes TypeScript). With the servers running, node tests/live.mjs tests real mappings and captures screenshots. Quota or provider failures remain operational failures. Recognized transient failures have a three-attempt ceiling; daily or unspecified quota exhaustion stops immediately.

## Verified on 2 December 2026

The live signed submission path completed FULL, PARTIAL, NEW and a two-obligation batch. Insufficient evidence and unsupported requirements entered human review. The browser check compared the exported JSON with the stored result and verified pending approval. Python passed 35 tests and React passed 4. TypeScript, ESLint and the production build passed. Vite reported a bundle-size warning. The browser check covered six viewport widths from 390 to 1920 pixels.

The existing configured model returned HTTP 404. In the backend PowerShell terminal, set the following before starting FastAPI to use the model alias verified in this run. This affects only that terminal and its child processes.

```powershell
$env:GEMINI_MODEL = 'gemini-flash-lite-latest'
```

See the [desktop overview](screenshots/autonomous/overview-1440.png), [mobile overview](screenshots/autonomous/overview-390.png), [agent execution](screenshots/autonomous/execution.png), [mapping report](screenshots/autonomous/report.png) and [human review queue](screenshots/autonomous/review.png).

## RIA input and review trace

The Compliance Mapping workspace accepts the teammate's version 1.0 RIA JSON directly. After submission, the incoming panel shows the job, regulator, document reference, original statements and citations. The result panel shows each obligation's normalized facts when available, actual retrieval candidates, registry assessment, review reason, JSON export and pending owner approval. Candidate excerpts are discovery results, not verified compliance matches. Actual LangGraph events appear in the execution timeline. The signed local mock Orchestrator supplies task identity.

Generic RIA review output uses a provisional version 2 result described in RIA_RESULT_CONTRACT_PROPOSAL.md. The existing version 1 executable mapping report is unchanged. Production classification requires a task-bound RIA verification assertion from the authenticated Orchestrator and deterministic bank coverage proof. Local uploads are explicitly marked demonstrations.

## Versioned RIA uploads

The local importer accepts both the earlier 1.0 RIA output and the 3.0 artifact format. It picks a backend-generated JSON Schema by `schema_version`. Version 3.0 does not require a `model` field. The 3.0 intake view shows its job ID, regulator, document URL, version, obligation count and source semantic classifications. Citations are shown where supplied. Both versions use the signed mock Orchestrator path and the same generic per-obligation graph.

## Comparison visibility, 5 December 2026

The Compliance Mapping page reports comparison eligible, compared, skipped and inconclusive obligations from persisted LangGraph events. Open the reason summary to inspect blocker counts. Open a result card for input provenance, retrieval completeness, structured coverage references, comparison outcome and gaps. Review completion is labelled as an assessment requiring review. Result JSON remains copyable and downloadable; approval stays pending.

The generic graph now contains eligibility, comparison and classification nodes after assessment. Its CMA predicate model is separate from the REA executable DSL. Tenant-scoped structured coverage comes from `banking.cma_coverage`; source IDs are rechecked against the corresponding bank record. `banking.cma_document_trust` records provenance. An absent trust decision is UNVERIFIED. Synthetic development trust requires an explicit loopback-only `CMA_DEVELOPMENT_EVIDENCE=1` flag, and is shown as `DEVELOPMENT_TRUSTED`.

The local SEBI 3.0 upload carries a server-created `LOCAL_DEMO` marker; CMA does not claim RIA verified that file. The read-only index check verifies the current source snapshot against expected MiniLM chunks and revision. NEW also requires structured coverage for every relevant policy/control/rule source; the two-row development dataset is incomplete for BANK-001. This checkpoint does not establish REA interoperability or a live NEW result for the SEBI upload.

The Orchestrator-signed body may carry a provisional `upstream_provenance` assertion bound to the exact RIA artifact hash and job ID. `RIA_VERIFIED` is accepted only with source agent RIA and verification status VERIFIED. Missing or mismatched assertions route to review. The loopback console creates `LOCAL_DEMO` server-side with verification status NOT_ASSERTED. CMA retains the source URL, citation and claimed hash for traceability, but no longer downloads or independently validates the regulator's original PDF.
# Fictional multi-domain demo

After the additive seed, MiniLM index and reconciliation commands in the README, open Compliance Mapping and upload `data/ria_inputs/multidomain_synthetic_v3.json`. The four obligations exercise live FULL, PARTIAL, NEW and HUMAN_REVIEW decisions through the signed local Orchestrator path. Expand each obligation to inspect normalized interpretation, candidate retrieval, structured comparison evidence, material gaps and the declared completeness scope. A visible **Synthetic Development Knowledge Base** label distinguishes these fictional bank records from authoritative bank evidence. Copy and Download export the persisted provisional CMA_RESULT JSON. Owner approval remains PENDING; REA delivery is unconfirmed.

The default loopback backend port is 8002. For an isolated second local backend, set `$env:CMA_PORT='8003'` before `python -m scripts.local_console`; this remains restricted to loopback. Vite's default proxy continues to target 8002. The Gemini model in `.env` must be available to the provider for live normalization.

The expanded obligation detail now distinguishes classification from REA compatibility. The compatibility line reports whether an executable rule is established as needed, whether the current provisional T06 fields/operators/action can represent it, and that no rule proposal or approval has been generated. It is explanatory only; owner approval remains PENDING and CMA does not contact REA directly. Persisted C1 and SEBI results may show HUMAN_REVIEW when source terms, executable proof or real-bank inventory are incomplete.

## Compliance Mapping layout - 6 December 2026

The Compliance Mapping page now places a single compact assessment header above five classification cards (TOTAL, FULL, PARTIAL, NEW, HUMAN REVIEW). Counts come from the persisted CMA_RESULT obligations, while progress and duration come from the existing task progress endpoint. An unfinished assessment shows pending counts rather than invented classifications. Local JSON import is a compact accordion when an assessment is selected.

Each obligation is a keyboard-accessible expandable card. Its summary gives the obligation number, a short preview, classification and reason. Opening it reveals the full statement, matched policy/control/rule references, existing or required rule information when available, source citations and retrieved evidence, structured comparison evidence, gaps, review blockers and PENDING owner approval. The real LangGraph event sequence, timing and diagnostics remain in the collapsed **Technical Processing Details** accordion. Task, workflow, message and source identifiers, original input and copy/download CMA_RESULT JSON remain in the collapsed **Technical Metadata** accordion.

The old standalone report and mapping history pages remain available. The synthetic bank evidence label remains visible outside the technical accordions. Browser checks at 1440, 768 and 390 pixels confirmed the counts for the persisted RBI, SEBI and four-obligation synthetic reports, no horizontal overflow, keyboard expansion, JSON download and light/dark rendering.
