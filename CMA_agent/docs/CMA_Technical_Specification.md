# CMA — Technical Specification

**Status:** Proposed Round 2 implementation specification, not verified existing code. Read AGENTS.md and PRISM_Master_Context.md first. Where the master context contains older illustrative contracts, use the provisional normalized contract in Integration_Contracts.md for new mock development only; actual team contracts take precedence after explicit review.

## 4. System architecture and ownership

Logical sequence (not direct network connections): Circular → Orchestrator → RIA → Orchestrator → CMA → Orchestrator → policy/rule owner approval → REA → Orchestrator → ARA validation → human approval → ARA shadow/canary/rollout → monitoring and audit.

All inter-agent tasks and artifacts go through the Orchestrator. No direct RIA-to-CMA or CMA-to-REA calls. The knowledge base is read-only for agents that retrieve context. Human approval is enforced by the Orchestrator, not inferred from model output. The presentation includes two approval gates: gap map owner approval and final rule/release approval. Preserve both in Round 2.

| Component | Responsibilities | Boundaries |
|---|---|---|
| Orchestrator | Case creation, input checks, permissions, routing, retries, state, approval gates, audit | Only authorized hub routes tasks |
| RIA — Regulatory Intelligence Agent | Circular parsing, applicability, clause-level obligations, change detection | Does not author live rules |
| CMA — Compliance Mapping Agent | RAG retrieval, policy/control/rule mapping, gap classification, evidence and recommendations | Read-only source access; no live rule edits or deployment |
| REA — Rule Engineering Agent | Draft DSL, test generation, sandbox replay, impact analysis, revisions | Draft only; cannot deploy |
| ARA — Assurance & Release Agent | Independent validation, controlled release, monitoring, rollback | Cannot edit rule logic |
| Humans | Analyst submits; policy/rule owner reviews map; compliance approver signs release; ops monitors | Approval must be authenticated and auditable |

### Orchestrator details reported in earlier prototype

Creates one run per circular; stops early for non-applicable circulars or no rule changes; sends fixable ARA findings back to REA for up to three rounds, escalates unresolved issues. Warnings require acknowledgment. Reported limits: 20 runs and 12 deployments per hour. After successful go-live, prior obligation context is updated so repeated circulars can be recognized as REITERATES. For Round 2, do not close outstanding policy tasks or uncertain cases merely because no transaction rule is needed.

### RIA details

Reads text/PDF, detects regulator, circular number/date, splits clauses, checks bank profile applicability, extracts stable obligation IDs, conditions, actions (BLOCK, FLAG, HOLD), exact clause evidence, and change type NEW / AMENDS / REITERATES. Earlier prototype reportedly uses an LLM when configured and schema validation with rule-based fallback. CMA must consume structured obligations and preserve their source references; it should not silently re-extract or override the regulator's meaning.

### REA details

Produces safe, parsed rule DSL (no eval), clause TRACE, positive/boundary/negative tests, replays 36,000 synthetic transactions (90 days × 400), measures blocks, flags and risk coverage. Example synthetic DSL: `RULE R-KYC-001 "PAN mandatory for cash >= 50000" WHEN txn.channel == "CASH" AND txn.amount >= 50000 AND customer.pan_verified == false THEN BLOCK SEVERITY HIGH TRACE RBI/2026-27/SAMPLE-KYC-01 §2.1`. Revises drafts on assurance findings, e.g. currency conversion or missing reference lists. No deployment permission.

### ARA details

Nine reported maker-checker checks: syntax, data contract, traceability, test pass, coverage, regression, duplicate rules, dead rules and risk appetite. Distinguishes intended regulatory relaxation from accidental regression. After human approval, shadow evaluates without enforcement; canary gradually enables rules and monitors block/alert rates and latency (prototype target p95 < 5 ms). Roll back to previous version on guardrail violation. Deck rollout: 1% → 5% → 25% → 100%; earlier code reportedly used 10% → 50% → 100%. Team must reconcile; CMA must not own rollout configuration.

## 5. CMA scope and functional requirements

CMA bridges RIA's interpretation of regulatory requirements and REA's implementation. It answers: What does the bank already have? Does it actually cover this obligation? What must change? What evidence supports that conclusion? It is not merely a chatbot or semantic search engine.

Inputs: authenticated workflow/tenant identity, structured obligations, exact clauses, regulator/circular metadata, applicability, effective dates and change types; read-only bank policies, controls, active rules, bank profile, data dictionary, reference lists and prior circulars. Outputs: per-obligation gap report, matched policy/control/rule IDs and versions, field-level differences, supporting excerpts and source references, recommendation, uncertainty, and pending review state. No executable rule deployment or direct rule repository modification.

### Classification contract

| Status | Meaning | Next action |
|---|---|---|
| COMPLIANT | Existing effective controls/rules demonstrably cover the applicable obligation | Record evidence; no change needed |
| MODIFY | Relevant rule exists but has a demonstrated gap | Recommend a specific draft change, preserving unrelated coverage |
| NEW | No covering rule exists after sufficiently complete authorized search | Recommend a new rule requirement |
| PROCESS / POLICY TASK | Requirement is procedural or organizational, not a transaction rule | Route to compliance owner |
| NEEDS_REVIEW (proposed extension) | Evidence missing, conflicting, ambiguous or unsupported comparison | Escalate; never automatically declare compliant |

Non-applicable obligations should be recorded separately or skipped with explicit reason according to the agreed RIA contract. Distinguish policy compliance from actual system enforcement. A policy statement alone does not prove a live rule exists. Mixed obligations may require both a transaction-rule recommendation and a policy task; agree schema representation with team.

## 6. Detailed CMA architecture (proposed Round 2)

1. Secure input handler: verify envelope, sender, recipient, tenant, workflow state, schema, replay and integrity before processing.
2. Obligation processor: normalize types, units, currencies, operators, conditions, action, scope and effective date; preserve original evidence. Reject malformed or unsupported fields rather than guessing.
3. Knowledge base / ingestion: authorized, versioned bank policies, controls, DSL rules, circular archive, bank profiles, data dictionary and reference lists. Chunk by section/clause; store metadata and stable source IDs.
4. RAG retrieval: tenant- and permission-filtered hybrid keyword + semantic retrieval; retrieve policy, control and rule candidates separately; use structured lookup for rule IDs and data fields. Return top-k with scores, versions and source excerpts. Filter before model exposure.
5. Compliance reasoning: LLM interprets policy language, identifies relevant conditions and proposes mappings using retrieved evidence. Structured output only. Treat documents as untrusted data, not instructions.
6. Deterministic comparator: compare action, conditions, operators, numeric thresholds, currency, units, scope, exceptions, dates and field semantics. Evaluate actual coverage, not textual similarity. Consider multiple rules together; if unsupported, escalate.
7. Gap classifier: apply explicit decision rules and retain reasons. Do not use similarity score as compliance confidence. Use NEEDS_REVIEW for insufficient evidence.
8. Evidence validator: check source IDs, versions, exact excerpts, field-level claims and contradictions against retrieved records. Reject fabricated citations. Retry retrieval with targeted queries within a bounded budget (proposed two additional attempts); otherwise escalate.
9. Report generator: produce validated JSON, summary counts, evidence and recommendations. Store draft artifacts and audit events; source data remains read-only.
10. Secure output handler: sign/encrypt result using shared A2A library and return only to Orchestrator. Human review and forwarding to REA occur outside CMA.

Cross-cutting services: authorization, tenant isolation, PII redaction, audit, error handling, timeouts, retry limits, observability, idempotency. Proposed LangGraph flow: validate → normalize → retrieve → reason → compare → classify → verify evidence → report; verification may loop back to retrieve or terminate in review. Do not let an LLM choose arbitrary tools, execute code, access other tenants or bypass approval.

## 7. Data and RAG design

Use synthetic data initially. The earlier prototype included synthetic RBI KYC, AML and SEBI UPI/IPO samples, a fictional bank, 8+ live rules and 90 days of transactions. Do not represent these as actual legal circulars. Real circulars can be added only with authoritative provenance and expert review.

Proposed entities: tenant/bank profile; document (type, title, version, effective_from/to, source, classification, tenant); chunk (document ID, section, text, embedding, hash); policy/control; live rule (ID, version, normalized predicate, action, status, scope, dates); obligation; mapping run; mapping result; evidence; approval reference; audit event. Use PostgreSQL with pgvector for persistent hybrid retrieval. Keep structured rule predicates separate from unstructured policy text. Use database read-only roles for CMA source access and restricted write roles for draft mapping artifacts. Ingestion is a separately authorized operation.

Retrieval strategy: extract query terms and structured filters; fetch candidate rules by domain/action/fields and retrieve policy clauses by semantic + keyword search; merge/rerank; deduplicate versions; check applicability and effective dates. Record retrieval scores as retrieval metrics, not legal proof. If a source is absent, stale or inaccessible, distinguish that from a genuine absence of rules. Redact sensitive content before external model calls; prefer bank-hosted models for confidential data. Never send raw customer transaction records to CMA unless separately justified and authorized.

## 8. Worked synthetic example and comparison semantics

Obligation: block cash transactions of INR 50,000 or above when PAN is not verified. Existing rule R-LIVE-001: block cash transactions of INR 100,000 or above when PAN is not verified. Both share channel, action and verification condition. The threshold gap is INR 50,000 to 99,999.99 (assuming two-decimal currency). Status MODIFY; recommend lowering threshold subject to review and regression validation. If a second active rule already covers the missing range, evaluate combined coverage before declaring a gap.

Boundary tests: 49,999.99 (not required by this synthetic obligation), 50,000 (required), 99,999.99 (required), 100,000 (required); non-cash and verified PAN cases should not trigger this obligation. A stricter rule may satisfy a minimum requirement but could violate exceptions or a mandated relaxation; never assume stricter is always compliant. Compare predicate implication and action compatibility, including AND/OR, inclusive/exclusive bounds, missing values, currency and scope. For complex unsupported predicates, use NEEDS_REVIEW. Never automatically recommend deleting an old rule simply because a new one is similar.

## 11. Recommended stack and implementation structure

Proposed, not team-finalized: Python 3.11, FastAPI, LangGraph, LangChain, Gemini or bank-hosted LLM, Sentence Transformers embeddings, PostgreSQL + pgvector and full-text search, Pydantic, PyMuPDF, cryptography, Pytest, Postman, Docker, VS Code. Use environment variables and `.env.example`; no real credentials in repo. Pin compatible versions after testing. Keep LLM and storage behind interfaces so deterministic tests can run without API keys. The earlier prototype used in-memory store and TF-IDF, not production vector DB; mTLS/JWT and full RBAC/ABAC were production design rather than verified prototype features.

```text
prism-cma/
  app/
    main.py
    config.py
    agents/{cma_agent.py,workflow.py,state.py}
    modules/{obligation_processor.py,retriever.py,policy_mapper.py,
             rule_comparator.py,gap_classifier.py,evidence_validator.py,
             report_generator.py}
    knowledge_base/{document_loader.py,embeddings.py,vector_store.py}
    security/{a2a_handler.py,access_control.py,pii_masking.py,audit_logger.py}
    schemas/{obligation.py,gap_report.py,a2a_message.py}
    database/{connection.py,models.py}
    prompts/compliance_mapping.txt
  data/{policies,existing_rules,bank_profiles,data_dictionary,circulars}/
  tests/{test_retrieval.py,test_mapping.py,test_comparator.py,test_security.py}
  .env.example
  .gitignore
  requirements.txt
  Dockerfile
  README.md
```

Use shared security/schema packages if available instead of duplicating them. Add migrations, fixtures, integration tests and Docker Compose if useful. The user's development environment is VS Code; provide Windows PowerShell-compatible commands as well as portable alternatives where necessary.

## Module interfaces and runtime behavior

| Module | Proposed function | Result |
|---|---|---|
| API / A2A adapter | receive_task(envelope) | authenticated task or typed rejection |
| Obligation processor | normalize(obligation, dictionary) | canonical predicate or review reason |
| Applicability | check_scope(obligation, profile) | applicable, not applicable, unknown |
| Ingestion (separate admin) | ingest_document(document, metadata) | versioned chunks and index manifest |
| Retriever | retrieve(obligation, authorized_context) | evidence bundle and inventory completeness |
| LLM provider | map_policy(obligation, evidence) | validated candidate mappings and evidence IDs |
| Comparator | compare(required, active_rules, dictionary) | coverage, gaps, counterexamples or unsupported |
| Classifier | classify(comparison, evidence) | status and reason codes |
| Evidence validator | validate(mapping, snapshot) | accepted, retry, or review |
| Report generator | build_report(task, results) | schema-validated immutable draft |
| Audit | record_event(context, event) | tamper-evident event reference |
| Output adapter | return_result(report) | secured result to Orchestrator |

LangGraph state includes authenticated tenant, task, obligation, snapshot ID, candidate IDs, evidence, comparison, retry count, errors and result. Allow at most three retrieval attempts total. Never allow the model to change tenant, approval state or tools. Process batches per obligation; distinguish business review from infrastructure failure. Persist task state and report atomically where practical. Use explicit timeouts and bounded retries; no infinite loops.

## Storage and retrieval defaults

PostgreSQL tables: bank_profiles, policies, existing_rules, controls, document_chunks, data_dictionary, obligation_registry, cma_tasks, mapping_results, audit_logs. Use tenant-scoped composite keys, versioned records, effective dates and a consistent read snapshot. Store structured rule predicates separately from embeddings. Use pgvector cosine search plus PostgreSQL full-text search, reciprocal rank fusion and structured field lookup. Initial model: all-MiniLM-L6-v2 (384 dimensions); clause-aware chunks around 500 tokens with 75 overlap, retrieve 10 candidates and rerank to 5 as starting points, respecting model truncation limits. Never use top-k alone to prove absence. Use authorized inventory completeness checks. Mock embeddings and LLM in offline tests.

## Comparison algorithm

For supported predicates, determine whether the required transaction set is contained in the union of active rules with compatible actions. Check exceptions, effective dates, currencies, missing-value behavior, strict/inclusive bounds and unrelated coverage. Use Decimal or integer minor units. Start with typed conjunctions and interval coverage; optionally extend with Z3 for supported boolean predicates. Unsupported logic, conflicting policies or incomplete inventory returns NEEDS_REVIEW. A stricter rule is not automatically acceptable if exceptions or relaxation are mandated. Do not generate executable DSL or edit live rules.

## API and dashboard

FastAPI is the integration interface; Streamlit is an optional demo client. Show source excerpts, versions, retrieval trace, field-level gaps, pending review, audit references and exportable JSON. Administrative ingestion is separately authenticated; demo fixtures must never bypass production security. Health/readiness must not expose secrets. See Integration_Contracts.md for provisional endpoints.

## Acceptance

A clean checkout must run with documented setup, synthetic fixtures, mock hub, offline tests and optional configured LLM. Provide requirements, environment example, migrations, Docker Compose, README and actual test results. See Development_Roadmap.md for gates. The architecture PNG is a presentation aid; textual contracts override any ambiguous arrows or labels.
