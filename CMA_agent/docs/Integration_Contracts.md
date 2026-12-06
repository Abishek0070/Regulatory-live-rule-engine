# CMA — Integration Contracts

**Status:** Proposed Round 2 implementation specification, not verified existing code. Read AGENTS.md and PRISM_Master_Context.md first. Where the master context contains older illustrative contracts, use the provisional normalized contract in Integration_Contracts.md for new mock development only; actual team contracts take precedence after explicit review.

## Routing and ownership

RIA → Orchestrator → CMA → Orchestrator → authenticated policy/rule owner approval → REA. CMA accepts only the hub as transport sender; RIA is the logical origin. CMA cannot approve or forward directly. The shared security envelope is separate from the plaintext business payload below. Agree canonical serialization, identities, versioning, error codes and approval semantics with teammates before real integration.

## Provisional local API

| Method | Path | Purpose |
|---|---|---|
| GET | /health | liveness |
| GET | /ready | dependencies |
| GET | /api/v1/agent/info | capabilities and schema versions |
| POST | /api/v1/a2a/tasks | authenticated secure task submission |
| GET | /api/v1/tasks/{id} | authorized task status |
| GET | /api/v1/reports/{id} | authorized immutable report |

Local ports: hub 8000, RIA 8001, CMA 8002, REA 8003, ARA 8004, dashboard 8501, PostgreSQL 5432. Proposed synchronous result for small mock batches; negotiate async acceptance/polling for larger tasks. Never expose a plaintext production endpoint.

## Example input (synthetic, plaintext inside envelope)

```json
{
  "schema_version": "1.0",
  "workflow_id": "WF-001",
  "task_id": "TASK-CMA-001",
  "tenant_id": "BANK-001",
  "source_agent": "RIA",
  "target_agent": "CMA",
  "task_type": "COMPLIANCE_MAPPING",
  "payload": {
    "circular_id": "SAMPLE-KYC-01",
    "regulator": "RBI",
    "effective_date": "2027-01-01",
    "obligations": [{
      "obligation_id": "OBL-KYC-001",
      "clause_id": "2.1",
      "obligation_type": "TRANSACTION_RULE",
      "description": "Synthetic cash PAN verification requirement",
      "applicability": "APPLICABLE",
      "change_type": "AMENDS",
      "conditions": [
        {"field": "txn.channel", "operator": "EQ", "value": "CASH"},
        {"field": "txn.amount", "operator": "GTE", "value": 50000, "currency": "INR"},
        {"field": "customer.pan_verified", "operator": "EQ", "value": false}
      ],
      "condition_logic": "AND",
      "required_action": "BLOCK",
      "severity": "HIGH",
      "source_evidence": {"page": 2, "clause": "2.1", "quote": "Block cash transactions of INR 50000 or above when PAN is not verified."}
    }]
  }
}
```

## Example output (synthetic)

```json
{
  "schema_version": "1.0",
  "workflow_id": "WF-001",
  "task_id": "TASK-CMA-001",
  "tenant_id": "BANK-001",
  "source_agent": "CMA",
  "message_type": "RESULT",
  "processing_status": "COMPLETED",
  "report_id": "REPORT-001",
  "report_version": 1,
  "approval_status": "PENDING",
  "summary": {"total_obligations": 1, "modify": 1, "compliant": 0, "new": 0, "process_task": 0, "needs_review": 0, "not_applicable": 0},
  "mapping_results": [{
    "obligation_id": "OBL-KYC-001",
    "circular_id": "SAMPLE-KYC-01",
    "clause_id": "2.1",
    "status": "MODIFY",
    "matched_policies": [{"policy_id": "POL-KYC-001", "version": "2.0", "section": "4.2"}],
    "matched_rules": [{"rule_id": "R-LIVE-001", "version": 1}],
    "identified_gaps": [{"field": "txn.amount", "operator": "GTE", "existing_value": 100000, "required_value": 50000, "currency": "INR", "gap_type": "THRESHOLD_MISMATCH"}],
    "recommendation": {"action": "MODIFY_RULE", "target_rule_id": "R-LIVE-001", "description": "Reduce threshold subject to regression validation"},
    "rule_requirements": {
      "conditions": [
        {"field": "txn.channel", "operator": "EQ", "value": "CASH"},
        {"field": "txn.amount", "operator": "GTE", "value": 50000, "currency": "INR"},
        {"field": "customer.pan_verified", "operator": "EQ", "value": false}
      ],
      "condition_logic": "AND", "required_action": "BLOCK", "severity": "HIGH", "effective_date": "2027-01-01"
    },
    "evidence": [{"source_id": "POL-KYC-001", "version": "2.0", "section": "4.2", "quote": "Cash transactions equal to or exceeding INR 100000 shall be blocked when the customer's PAN verification status is false."}],
    "policy_change_required": true,
    "human_review_required": true
  }]
}
```

## Validation and handoff

Use strict Pydantic models, reject unknown schema versions, validate field types/operators against dictionary, preserve original clause evidence, enforce unique obligation IDs, and check summary counts. Proposed operators EQ, NE, GT, GTE, LT, LTE, IN; unsupported logic is review, not guessed. Record non-applicable separately. Include exact regulatory evidence and rule snapshot references in final report schema; example above is abbreviated. For NEW require verified inventory completeness; for PROCESS_TASK provide owner and task description, not DSL. For NEEDS_REVIEW provide reason and missing evidence. Infrastructure failures must not masquerade as NEW or COMPLIANT.

Authenticated tenant/workflow/task must match payload. Idempotency key scoped to tenant and task; same task and same payload returns existing result, changed payload conflicts. Transport replay rejection is separate from legitimate retry with fresh message ID. Proposed errors: INVALID_SCHEMA, UNAUTHORIZED, FORBIDDEN, REPLAY, STALE_MESSAGE, CONFLICT, DEPENDENCY_UNAVAILABLE, INTERNAL_ERROR. Return sanitized details and correlation ID. Agree HTTP mappings with hub.

REA receives only approved actionable NEW/MODIFY requirements with report ID/version/hash, approval reference, target rule/version, predicate, action, effective date, evidence and preservation constraints. Approval must be issued by hub, not CMA. Any report change invalidates approval. Contract tests must verify actual team schemas; mocks are not proof of compatibility.

## Teammate CMA_RESULT proposal
CMA targets ORCHESTRATOR with pending approval. COMPLIANT maps to FULL, MODIFY to PARTIAL and verified absence to NEW. Non-rule, uncertain and unrepresentable results remain internal. T06 DSL and signed-envelope compatibility require teammate fixtures.

## RIA v2 review result proposal

Raw RIA version 1.0 payloads enter through the authorized Orchestrator. The local browser upload uses the existing server-side signed mock Orchestrator. The generic adapter retains the source object and obtains tenant, workflow, task and correlation scope from that trusted context. Review-capable output is described in RIA_RESULT_CONTRACT_PROPOSAL.md and generated as app/schemas/ria_review_result.json. The existing version 1 CMA_RESULT remains the REA-compatible executable result. Team confirmation is required before treating the provisional review output as an external contract.

## RIA input versions 1.0 and 3.0

The CMA boundary dispatches on `schema_version` using separate Pydantic models. Version 1.0 requires producer `model`, `sha256`, `scanner`, citation and potential-change fields. Version 3.0 requires `artifact_version`, `validation_status`, document, job ID and a nonempty obligation list, and permits nullable classification metadata. Version 3.0 has no required `model` field. The original source is retained inside a canonical Orchestrator-scoped task. Team confirmation of the complete 3.0 extension vocabulary remains provisional. The review-capable output extension is documented in RIA_RESULT_CONTRACT_PROPOSAL.md.

## Implemented local-secure A2A adapter (6 December 2026)

The actual prototype exposes `POST /api/v1/a2a/tasks` and `POST /api/v1/a2a/lookup`. Both require an authenticated, encrypted local Orchestrator envelope; the lookup is a signed POST because the prototype does not yet offer an authenticated GET status route. `GET /health` and `GET /ready` are dependency checks. `/api/console/*` is a separate loopback-only LOCAL_DEMO interface and is not a production RIA intake.

For RIA JSON, the Orchestrator adapter preserves schema 1.0 or 3.0 input inside the canonical task and supplies tenant, workflow, task and correlation IDs. The signed body includes the **provisional** `upstream_provenance` assertion binding the exact RIA artifact digest and job ID. The transport rejects replayed message IDs; a fresh envelope with the same task body returns the persisted result, while changed content with the same task ID conflicts. The response is a signed/encrypted CMA-to-Orchestrator envelope with `CMA_RESULT`, PENDING approval and one result per input obligation. The generic result is `2.0-provisional`; the transaction result remains `1.0`.

The optional generic `rea_compatibility` field reports rule need, provisional T06 representability and proposal status separately from FULL/PARTIAL/NEW. It never authorizes a rule or sends directly to REA. The shared team security SDK, final provenance assertion, asynchronous status protocol, generic result extension and REA T06 schema remain integration dependencies. The local signed simulation in `scripts.verify_orchestrator_simulation` proves only this repository's provisional adapter.
