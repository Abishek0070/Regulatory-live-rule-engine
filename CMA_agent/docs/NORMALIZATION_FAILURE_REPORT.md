# CMA normalization failure and standalone verification

Verified 6 December 2026 in the existing `D:\CMA` workspace. Existing PostgreSQL data and Docker volume were preserved.

## Root cause

The latest failed RBI and SEBI task rows each recorded `NORMALIZATION_RUNTIME_CONNECTERROR` for every normalization. A direct call reproduced `httpx2.ConnectError` with Windows socket error 10013 before any Gemini response arrived. The active Google GenAI client uses `httpx2`, while CMA caught `httpx.RequestError`; these are different exception classes. Its generic catch converted the network failure into “Structured normalization invalid or unavailable.” The configured Gemini key and `gemini-flash-lite-latest` model were verified by successfully normalizing the same RBI obligation with network access outside the restricted execution sandbox. The problem was provider network access in that backend process plus misleading exception handling, not an invalid regulatory JSON or an exhausted quota.

The retry helper now handles `httpx2` network failures with three bounded attempts and returns a safe `PROVIDER_NETWORK_ERROR` diagnostic. Logs record the code/type without secrets or provider response bodies. Grounded, fully structured fictional obligations use a strictly validated source grammar, so their conditions, action, effective date and scope can be normalized without an LLM call. Other regulatory prose still goes through Gemini and remains reviewable when grounding fails. Ineligible reviews now carry a meaningful reason; the React report also translates the old persisted placeholder from its recorded blockers.

## Original inputs, before and after

| Input | Run | Received | Normalized | Eligible | Compared | FULL | PARTIAL | NEW | HUMAN_REVIEW |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| RBI C1 | User-reported failure | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 6 |
| RBI C1 | Verified rerun `af2a7abc-cab9-4d00-af53-7cb6dae65050` | 6 | 4 | 1 | 1 | 0 | 1 | 0 | 5 |
| SEBI schema 3.0 | User-reported failure | 31 | 0 | 0 | 0 | 0 | 0 | 0 | 31 |
| SEBI schema 3.0 | Verified rerun `d94c5bcc-7435-4f74-9520-7a20f3e7ea0b` | 31 | 31 | 6 | 6 | 1 | 1 | 2 | 27 |

RBI review blockers: two source-grounding normalization failures; one unsupported structured comparison plus unavailable executable proof; one unsupported normalization and requirement type; one unsupported requirement type. SEBI review blockers: 22 unsupported normalizations, including six that also lack executable proof and one with unsupported requirement type; three additional executable-proof blockers; two compared obligations with unproven inventory completeness. These counts are from persisted CMA_RESULT rows, not inferred from similarity. The original inputs were not changed. The task output files are `docs/verification/c1_cma_result.json` and `docs/verification/ria_v3_cma_result.json`.

## Controlled four-outcome test

The existing fictional `multidomain_synthetic_v3.json` went through the actual console → signed Orchestrator-compatible envelope → LangGraph → PostgreSQL/pgvector retrieval → deterministic comparison → persisted CMA_RESULT path. Task `cbccf1f3-f376-4c93-947e-fa275dd4a709` received and normalized four, compared three, and produced **1 FULL, 1 PARTIAL, 1 NEW, 1 HUMAN_REVIEW**. PARTIAL has a `VALUE_MISMATCH` gap, NEW has a scoped synthetic inventory proof, and the ambiguous review says its requirement cannot be grounded as a complete structured obligation. All four remain `PENDING` owner approval. The original signed simulation also passed replay rejection, idempotent retry, authenticated lookup and audit integrity.

The three persisted output files passed `app/schemas/ria_generic_result.json` validation. Python: 100 passed. React: 5 passed. ESLint, TypeScript and production build passed. Chrome rendered Overview, Compliance Mapping, Mapping History, Human Review, Audit Trail and Agent Status without page errors; no Agent Integration navigation remained. Vite reported its existing large-bundle advisory.

## RIA handoff removal

Removed the separate Supabase handoff consumer, poller, integration API route, React integration page/navigation, integration tests, environment placeholders and integration-only guides. Kept `app/ria_input.py` because it validates the existing standalone JSON import, including the original C1 and SEBI inputs. The applied Alembic revision ID `010_ria_handoff` remains as a historical no-op in `010_retired_integration.py` so the existing database head stays usable. The previously created database tables and records were **not deleted**; no active code reads or writes them.

## Remaining limits

- Actual RBI/SEBI classification still requires Gemini access for free-text interpretation. If the backend process has no outbound provider access, those obligations safely route to human review with a network diagnostic.
- The fictional BANK-001 knowledge base supports development comparison only. It does not prove authoritative bank coverage or regulatory source truth.
- The 27 SEBI and five RBI reviews reflect real grounding, comparison or evidence limits, not a stopped workflow. CMA never changes live rules or self-approves.
