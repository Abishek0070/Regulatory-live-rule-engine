# CMA — Development Roadmap

**Status:** Proposed Round 2 implementation specification, not verified existing code. Read AGENTS.md and PRISM_Master_Context.md first. Where the master context contains older illustrative contracts, use the provisional normalized contract in Integration_Contracts.md for new mock development only; actual team contracts take precedence after explicit review.

## Build order and phase gates

| Phase | Deliverable | Acceptance gate |
|---|---|---|
| 1 | Repo inspection, Python environment, FastAPI, schemas, mock hub | health endpoint and schema tests pass; team contract questions recorded |
| 2 | Synthetic bank fixtures and read-only repositories | two tenants, versioned policies/rules, data dictionary and complete inventory fixture |
| 3 | Deterministic comparator, classifier, report | threshold boundary, action mismatch, all statuses and unsupported logic tests pass |
| 4 | Ingestion and hybrid RAG | source metadata preserved; tenant filtering and labelled retrieval tests pass |
| 5 | LLM policy mapping | structured evidence-backed results; offline mock and provider failure tests |
| 6 | LangGraph | bounded retries, review routing and batch processing tested |
| 7 | Secure A2A | shared adapter or clearly marked mock; negative security tests and audit |
| 8 | Streamlit demo | submit synthetic task via authorized path; view evidence and export report |
| 9 | Evaluation | reproducible test command, actual metrics and limitations recorded |
| 10 | Team integration | real hub/RIA/REA contract tests and approval-gated end-to-end run |

After each phase update IMPLEMENTATION_PLAN.md, DEVELOPMENT_PROGRESS.md and ARCHITECTURE_DECISIONS.md. Record commands, actual test output, blockers and next steps. Do not mark untested work complete. Keep optional dependencies configurable. Prioritize a runnable offline deterministic path before adding external model calls.

## 12. Development roadmap and acceptance criteria

1. Inspect repo or create skeleton; confirm contracts and architecture with teammates.
2. Create environment, configuration, Pydantic models and deterministic sample fixtures.
3. Implement read-only knowledge base and ingestion with tenant/version metadata.
4. Implement hybrid retrieval and evaluate against labelled relevant sources.
5. Implement comparator, classifier and evidence validation; unit test before adding LLM.
6. Add LLM structured reasoning and bounded LangGraph workflow; mock model for tests.
7. Integrate shared secure A2A adapter, authorization, PII masking and audit.
8. Add FastAPI and optional demo dashboard showing obligation, evidence, gaps, status and approval pending. No production approval bypass.
9. Test end-to-end and document measured results.
10. Integrate Orchestrator/RIA/REA using agreed contracts; run team demo and regression tests.

Proposed evaluation targets (not achieved results): classification accuracy ≥95% on labelled cases, Recall@5 ≥95%, 100% traceability for accepted mappings, 100% valid accepted structured output, zero unauthorized rule changes/cross-tenant leakage/approval bypass in security tests. Report sample size, confusion matrix, per-class metrics, retrieval recall, abstention rate and latency. Include tests for all statuses, threshold boundaries, strict vs inclusive operators, action mismatch, combined rule coverage, policy-only tasks, contradictory or stale evidence, missing data, malformed schema, duplicate messages, tenant leakage, prompt injection, tampering, timeouts and LLM failure. No unsupported compliance claim may reach REA as approved. Test with synthetic fixtures and independently reviewed labels.

## 14. Demo narrative and deliverables

Demonstrate synthetic circular intake by RIA, secure Orchestrator handoff, CMA retrieving policy/rule evidence, deterministic comparison, classified gap report, human review, then REA handoff. Show at least one compliant, modify, new, policy task and uncertain case. Show a rejected tampered or cross-tenant message and audit trail. Explain why RAG similarity alone cannot establish compliance, why agentic retrieval loops are bounded, and why CMA is read-only. Use actual measured metrics, not aspirational numbers. Deliver runnable code, README/setup, sample fixtures, API/schema docs, architecture diagram, automated tests and integration instructions. Existing architecture image and narrated CMA video are presentation aids, not evidence of implemented functionality.

## 15. Known gaps and source provenance

The original source-code ZIP is not attached to this handoff. The prior log says an October 28 ZIP was archived and may lack the latest Secure A2A changes because the workspace was reset. Inspect it if supplied; do not assume current code matches the log. The exact DSL grammar, A2A schema, API paths, database schemas, LLM provider, deployment environment and Round 2 rules remain to be agreed. The official problem statement image is cropped to technical details; no unseen text has been reconstructed. Earlier log is partly reconstructed from session notes. No live regulatory or financial claims have been independently verified.

Sources: supplied technical-details image (image.png); PRISM_Final_Presentation.pptx, slides 1–2 (architecture, security, business, team); PRISM_Conversation_Log.pdf, pp. 1–10 (prototype history, agent roles, security, demo, business estimates, archive caveat); user and assistant CMA planning discussion dated 25 November 2026 (proposed architecture, stack, schemas, roadmap, evaluation targets). Additional implementation safeguards and detailed acceptance criteria in this document are recommendations, not existing verified features. Personal phone numbers and email addresses are intentionally omitted because they are unnecessary for coding.
