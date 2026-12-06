# PRISM — Master Project Context and CMA Implementation Specification

**Clarity in Every Clause.**  
Virtusa JATAYU Season 6 | Team CtrlCV | Use Case 2: Regulatory Circular to Live Rule Engine  
Round 2 development handoff | 29 November 2026

## 1. Instructions for the receiving AI / Codex

Act as a senior Python, Agentic AI, RAG, banking compliance and secure distributed systems engineer. Help the student implement Agent 2, the Compliance Mapping Agent (CMA), as an independently testable component of PRISM. Use this document as the project baseline. Inspect any supplied repository before changing code; preserve existing contracts and security modules. If no repository is supplied, build a standalone CMA with mock Orchestrator fixtures and clearly marked integration adapters. Do not claim to have run tests or implemented features unless actually done. Explain each implementation step, file location, command, expected output and test. Prefer small runnable increments over a large untested code dump. Never silently invent regulatory requirements, bank policies, API contracts or competition rules.

## 2. Competition and team

- Competition: Virtusa JATAYU Season 6; team: CtrlCV.
- Members: Abishek B, Bala Ashwath B, Sivapragasan V, Vignesh K.
- Product: PRISM (formerly Reg2Rule). A prism separates light into colours; PRISM separates complex circulars into clear obligations.
- Round 1: explain the proposed solution, architecture, feasibility, security and business impact. Team qualified for Round 2, as reported by the user and conversation log dated 23 November.
- Round 2: build each agent with a clear architecture and integrate them. The user's current assignment is Agent 2 CMA. Earlier Round 1 speaking assignments differ; the latest user assignment takes precedence.
- Key emphasis reported in the earlier log: agent-to-agent communication and secured data transfer. Exact Round 2 deadline, scoring rubric and submission format have not been supplied; obtain official instructions before treating any proposed deliverable as mandatory.

## 3. Problem statement and motivation

Banks and regulated financial institutions manually read RBI/SEBI circulars, identify obligations, map them to internal policies and controls, ask IT to implement changes, test them, obtain approval and deploy. This can take weeks, miss obligations, introduce inconsistent interpretations and cause incorrect rules to affect live transactions. PRISM proposes a controlled multi-agent workflow that converts regulatory requirements into traceable, tested, approved rules. It is not a system that automatically changes live banking rules on the authority of an LLM.

The supplied technical requirements specify: circular intake → obligation extraction → policy mapping → rule authoring → backtesting → impact analysis → validation → human approval → shadow deployment → rollout and monitoring. Specialized agents collaborate via A2A to interpret regulations, map policies, create rules, analyze impact and iteratively resolve issues. Data sources include circulars, internal policies, rule repositories, bank profiles, transaction data, backtest results, deployment metrics and approval history. Required capabilities include multi-agent orchestration, document retrieval, obligation registry, rule DSL, A2A messaging, sandbox engine, backtesting, version control, deployment APIs, monitoring and LLMs. Guardrails: draft-only changes, clause-level traceability, validation, mandatory human approval, controlled rollout, monitoring, rollback and rate limits. Expected enterprise benefits: faster implementation, fewer compliance gaps, less manual effort, better traceability and safer deployment.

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

## 9. Illustrative integration contracts — not finalized

Agree exact schemas with RIA, REA and Orchestrator before implementation. The examples below are plaintext payloads inside a secured envelope, not public network requests. Include schema version, message/correlation IDs and immutable artifact references in the shared protocol.

### CMA input payload

```json
{
  "workflow_id": "WF-001",
  "tenant_id": "BANK-001",
  "obligations": [{
    "obligation_id": "OBL-KYC-2.1",
    "regulator": "RBI",
    "circular_id": "SAMPLE-KYC-01",
    "clause": "2.1",
    "clause_text": "Synthetic example: block cash transactions of INR 50000 or above when PAN is not verified.",
    "conditions": {"channel": "CASH", "amount": {"operator": ">=", "value": 50000, "currency": "INR"}, "pan_verified": false},
    "action": "BLOCK",
    "change_type": "AMENDS"
  }]
}
```

### CMA output payload

```json
{
  "workflow_id": "WF-001",
  "tenant_id": "BANK-001",
  "agent": "CMA",
  "mapping_results": [{
    "obligation_id": "OBL-KYC-2.1",
    "matched_policy_id": "POL-KYC-001",
    "matched_rule_id": "R-LIVE-001",
    "status": "MODIFY",
    "gap": {"field": "amount", "existing_value": 100000, "required_value": 50000},
    "recommendation": "Reduce threshold subject to regression validation",
    "evidence": {"circular_clause": "2.1", "policy_reference": "POL-KYC-001", "rule_reference": "R-LIVE-001"},
    "approval_status": "PENDING"
  }]
}
```

Extend final contract to support multiple matched rules/policies, versions, exact evidence excerpts, applicability, exceptions, reason codes, retrieval completeness, validation state and review reason. Bind tenant and workflow to authenticated envelope, not caller-controlled payload. Approval should reference a report hash/version; modifications invalidate prior approval. Duplicate delivery should not create duplicate artifacts. Proposed API for local testing: health/readiness and an authenticated mapping task endpoint; production routes and envelope format must follow shared Orchestrator contract. Do not expose a plaintext bypass endpoint in production.

## 10. Secure A2A and data transfer

The submitted architecture specifies signed, encrypted A2A envelopes, zero-trust identity (mTLS/JWT), RBAC + ABAC, tenant-filtered PII-redacted RAG, isolated PostgreSQL/vector/artifact stores and immutable audit logs. Earlier prototype reportedly implements Ed25519 signatures, X25519 + HKDF per-pair key derivation, AES-256-GCM encryption, ACL, freshness/replay/rate checks and hash-chained audit. Reuse common security library rather than invent incompatible protocols. A2A here means the team's hub-routed messaging design; compliance with any external A2A standard is not established.

Envelope header described in deck: from, to, type, nonce, key ID; ciphertext contains payload and data; signature Ed25519. Earlier receiver checks: schema, identity, ACL, rate, freshness (±120 seconds), replay, signature, decrypt and integrity (SHA-256). Failed messages quarantined and logged. For implementation, authenticate header as associated data, use unique AES-GCM nonces per key, verify signature before trusting identity or mutating replay state, atomically record authenticated message IDs, and use managed keys/rotation. Never commit secrets. Shared library must define canonical serialization and key distribution.

Data protection: mask PAN, Aadhaar, phone, email and account numbers; keyed HMAC pseudonymization of customer IDs in sandbox. Tenant isolation must be enforced at retrieval and database layers. Restrict CMA to read-only source access; allow writes only to its own draft reports/audit interface. Prompt injection: ignore instructions embedded in circulars or policies; allowlisted tools, schema validation, evidence checks and no arbitrary execution. Audit records should include workflow, tenant, actor, event, timestamp, artifact version/hash, source references and decision; avoid sensitive plaintext. Hash chaining is tamper-evident, not inherently immutable; production needs protected append-only storage/checkpoints. Earlier web hardening: optional TLS 1.2+, HSTS, CSP, no-frames, nosniff, optional API key, 10 MB upload limit and rate limits. Production auth must not be optional.

Reported attack demonstrations: replay, tamper, impersonation, hub bypass, eavesdrop, stale message, misroute and downgrade; header tamper separately counted in some tests. PII leak attempt reportedly masked. Deck says 8/8 blocked; log reports 25 passing tests. These are historical claims, not independently verified results. Re-run against actual code before presenting.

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

## 13. Earlier prototype demo and business impact

The log reports a digital payments fraud sample run: REA initially proposed replacing three rules; ARA detected regression; REA preserved R-LIVE-004/007/005 to retain 18/5/1 alerts respectively. Reported second run: 15/15 tests, 36,000 transactions in 0.45 seconds, coverage 60% → 72%, two warnings (block/hold rate 1.55% → 2.79%, above 2% comfort limit; one channel up to 2.8% affected). Human acknowledgment required. These are synthetic historical demo figures, not verified current performance. Useful lesson for CMA: recommend changes without assuming replacement is safe.

Business estimates from Round 1 (INR crore per year across target segments):

| Segment | Count | Manual cost | With PRISM | Savings | PRISM revenue | Gross profit | One-time setup revenue |
|---|---:|---:|---:|---:|---:|---:|---:|
| Large banks | 22 | 277 | 182 | 96 | 35 | 27 | 26 |
| Mid banks | 32 | 133 | 83 | 50 | 19 | 15 | 13 |
| Small banks | 67 | 85 | 52 | 34 | 17 | 13 | 13 |
| NBFCs | 508 | 648 | 394 | 254 | 127 | 99 | 102 |
| Total | 629 | 1143 | 710 | 434 | 198 | 155 | 156 |

Deck estimates INR 10 lakh and 4–10 weeks per circular today, approximately one week with PRISM, 78% gross margin, 3–5 month setup payback and roughly INR 20 crore annual revenue at 10% adoption. The log clarifies 629 is a proposed target market, not the total number of RBI-regulated entities; smaller institutions were excluded on affordability and need assumptions. At 10% adoption the log estimates INR 19.8 crore revenue and INR 43.4 crore savings. All figures are planning estimates, not validated market research or achieved results; rounded totals differ slightly (1143 − 710 = 433 vs stated 434). Validate underlying market counts and assumptions before making external claims.

## 14. Demo narrative and deliverables

Demonstrate synthetic circular intake by RIA, secure Orchestrator handoff, CMA retrieving policy/rule evidence, deterministic comparison, classified gap report, human review, then REA handoff. Show at least one compliant, modify, new, policy task and uncertain case. Show a rejected tampered or cross-tenant message and audit trail. Explain why RAG similarity alone cannot establish compliance, why agentic retrieval loops are bounded, and why CMA is read-only. Use actual measured metrics, not aspirational numbers. Deliver runnable code, README/setup, sample fixtures, API/schema docs, architecture diagram, automated tests and integration instructions. Existing architecture image and narrated CMA video are presentation aids, not evidence of implemented functionality.

## 15. Known gaps and source provenance

The original source-code ZIP is not attached to this handoff. The prior log says an October 28 ZIP was archived and may lack the latest Secure A2A changes because the workspace was reset. Inspect it if supplied; do not assume current code matches the log. The exact DSL grammar, A2A schema, API paths, database schemas, LLM provider, deployment environment and Round 2 rules remain to be agreed. The official problem statement image is cropped to technical details; no unseen text has been reconstructed. Earlier log is partly reconstructed from session notes. No live regulatory or financial claims have been independently verified.

Sources: supplied technical-details image (image.png); PRISM_Final_Presentation.pptx, slides 1–2 (architecture, security, business, team); PRISM_Conversation_Log.pdf, pp. 1–10 (prototype history, agent roles, security, demo, business estimates, archive caveat); user and assistant CMA planning discussion dated 25 November 2026 (proposed architecture, stack, schemas, roadmap, evaluation targets). Additional implementation safeguards and detailed acceptance criteria in this document are recommendations, not existing verified features. Personal phone numbers and email addresses are intentionally omitted because they are unnecessary for coding.

## 16. First prompt to use with this document

Read this entire document as the project context. My assigned module is Agent 2, CMA. First inspect the repository if available, identify existing contracts and security modules, and explain the CMA architecture and integration boundaries. If the repo is absent, propose a standalone runnable MVP using synthetic bank policies and rules, with mock Orchestrator input/output. Then implement the agent in incremental phases, starting with schemas, fixtures and deterministic comparison tests, followed by RAG, LLM reasoning, evidence validation, secure A2A and integration. Give exact file paths, complete code, dependency installation commands and tests. Do not alter other agents or claim compliance based only on similarity. Clearly identify assumptions and unresolved team decisions. Run tests when tools allow and report actual results. Maintain the read-only CMA boundary and mandatory human approval throughout.
