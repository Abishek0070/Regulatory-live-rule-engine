# PRISM Compliance Mapping Agent implementation plan

**Decision requested · 29 November 2026** — Approve Phase 1 against the local mock contract below. This plan covers independent execution through a synthetic hub, followed by a separately verified team integration. All phases below are proposed.

## Round 2 objective and ownership

Team CtrlCV's Use Case 2 addresses the handoff from a regulatory circular to a change in bank operations. A missed exception can produce a rule that blocks legitimate transactions even when its wording resembles the circular. CMA must explain what the bank enforces today, which part of each obligation is uncovered and what the owner needs to review. The acceptance artifact is a reproducible decision tied to a clause and a dated bank snapshot.

| Stage | Authority and handoff |
|---|---|
| Intake and interpretation | Analyst submits to Orchestrator. RIA extracts clause text, applicability, change type and obligations and returns them to the hub. |
| Mapping | Hub authorizes a CMA task. CMA reads bank sources and returns a signed draft report to the hub. |
| Gap review | Authenticated policy/rule owner reviews the exact report version and hash at the hub. Open process tasks and uncertainties retain owners even when no transaction change proceeds. |
| Engineering | Hub sends only approved NEW/MODIFY requirements to REA for draft DSL, boundary tests, backtesting and impact analysis. |
| Assurance and release | Hub routes drafts to ARA for independent validation and routes revisions back to REA. Final human release approval precedes shadow evaluation, controlled rollout, monitoring and rollback. |

The PNG shows six processing boxes, KB inputs, security services and a human review step. The text assigns network routing and both approval gates to the hub. Implement deterministic comparison and evidence verification as observable stages inside the depicted mapping flow. Historical timings, security test counts, market savings and rollout percentages in the master context supply background only. The official rubric, deadline and submission format remain open.

## Runtime architecture

| Stage | Inputs → outputs and decision |
|---|---|
| Receive | SDK-verified envelope → immutable authorization context. Match tenant, workflow, task, logical origin, recipient, permission and workflow state. Strictly validate the payload. Claim the idempotency key. |
| Normalize | Preserve input bytes/hash and clause locator. Resolve dictionary field types, allowed values, units, decimal scale and profile scope at the circular effective date. Escalate disagreement with RIA or an unrepresentable exception. |
| Retrieve | Read one pinned authorized snapshot. Search policies, controls and rules separately using lexical search and embeddings. Fuse ranked lists with reciprocal rank fusion, deduplicate by version and section, supplement with structured inventory lookup. Record candidates, retrieval ranks, filters and manifest. |
| Map | Give a configured LLM the obligation and redacted, attributed excerpts. Require structured candidate IDs, cited spans and claim-to-field links. Reject invented fields and citations. Pin prompt, model and embedding revisions. |
| Compare | For typed conjunctions partition by categorical scope, exception and effective interval. Compare numeric intervals using Decimal, convert only with agreed dictionary semantics. Check whether the union of active compatible rules covers the required set. Check prohibited coverage for exemptions/relaxations and action priority. Return a proof over supported ranges or a concrete uncovered case. |
| Decide and verify | Classifier applies the table below. Verify every material claim against immutable source IDs, versions, hashes, exact excerpts and the authorized snapshot. A retry names the missing source/field. Stop on sufficient proof, no new evidence, deadline or three retrieval attempts per obligation. |
| Report | Aggregate one result per input obligation. Commit immutable report, counters, hash, task completion, audit reference and pending delivery atomically. An authorized retry can return the same report after a delivery failure. |

LangGraph state holds authenticated context, snapshot ID, original obligation, normalized fields, evidence IDs, model proposals, comparison, reason, attempts and deadline. The graph alone chooses allowlisted lookup/refinement transitions. The model has no write or routing capabilities. Persist per-obligation progress against the same snapshot so an interrupted batch can resume. A transport, database or provider outage after bounded operational retries fails the task with a retryable dependency error. A functioning provider returning unverifiable claims triggers evidence refinement and ultimately business review. Publish a completed report only when all input obligations have a recorded outcome.

| Outcome | Minimum evidence and consequence |
|---|---|
| NOT_APPLICABLE | RIA scope and pinned bank profile substantiate exclusion. Record reason and sources. |
| PROCESS_TASK | Clause establishes a procedural duty. Record owner role and task description for hub assignment. |
| NEEDS_REVIEW | Unknown applicability, stale/incomplete inventory for a rule decision, contradictory evidence, unsupported semantics or missing proof. Include reason and evidence needed. Mixed obligation defaults here pending an agreed split. |
| COMPLIANT | Verified active rule coverage across required scope, dates and action, compatible policy/control evidence and no unresolved exception or contradiction. |
| MODIFY | Relevant existing rule, demonstrated gap after union check, versioned target and preservation constraints. Record uncovered condition and any parallel policy update. |
| NEW | Complete authoritative, permission-scoped inventory for the full obligation domain and date, no relevant covering or amendable rule, verified clause and proposed conditions. An empty retrieval list cannot satisfy this gate. |

**Synthetic acceptance case.** Cash, unverified PAN, block from INR 50,000 inclusive. A matching active rule starting at 100,000 leaves the interval [50,000, 100,000) uncovered. Expect MODIFY, cite both thresholds, preserve non-cash coverage and refer the change to the owner. Add a second compatible rule covering the entire interval and expect COMPLIANT if all other checks pass. Hide inventory provenance and expect NEEDS_REVIEW. Changing the fixture must change the result through the normal API.

## Knowledge base and storage design

Use PostgreSQL with pgvector, PostgreSQL full-text search and a separately authorized ingestion job. Every source, artifact key and foreign key includes tenant_id. Use versioned, append-only source snapshots and effective intervals [from,to), including open-ended end dates. Pin the inventory as known at intake separately from the obligation's effective date. A scheduled rule counts only with confirmed activation semantics for that date. Ambiguous timing routes to review.

| Tables | Keys, relationships and important columns |
|---|---|
| tenants, bank_profiles, data_dictionary, reference_lists | Tenant key, versioned profile scope, products and jurisdictions. Versioned field definitions, type, scale, null semantics, enumerations and list members. |
| documents, document_chunks | Document ID/version, type, source URI, classification, ACL, content hash, effective interval. Chunk FK to document, section/page, offsets, redacted text, hash, tsvector, vector(384), embedding revision. Circulars and prior circulars retain clause locators. |
| policies, controls, existing_rules | Tenant + stable ID + version. Section references and explicit many-to-many policy/control/rule links. Rule stores source DSL, parsed typed predicate, action, priority, status, scope and effective interval. Preserve originals for quote validation. |
| snapshots, snapshot_members, inventory_manifests | Immutable source/version membership, tenant/domain, as-of time, source owner, expected vs loaded count and digest, freshness and authorization coverage. Only an authoritative full export can attest completeness. Filtered counts alone cannot. |
| cma_tasks, obligation_registry | Unique tenant/task, authenticated workflow, payload digest, snapshot, state, lease/attempt and correlation ID. Obligation key includes task and original obligation ID. Persist original and normalized representations separately. |
| reports, mapping_results, evidence, retrieval_attempts | Unique tenant/report/version, hash and draft bytes. Results reference report and obligation. Evidence links result/field to a pinned member, section/offset and excerpt. Attempts retain queries, ranks and validation reasons. |
| audit_logs, outbound_deliveries | Append-only event references including actor, workflow, timestamp, event, previous hash and artifact hash. Delivery key references immutable report and destination hub. Hub owns approval record referencing that hash. |

Use composite B-tree keys for tenant/domain/status/as-of lookups, GIN for text and cosine vector search within authorized partitions. Begin with exact vector search on the small corpus. Evaluate recall before enabling approximate indexes. Enforce row-level security on source and artifact access and tenant-scoped queries before retrieval or model exposure. Runtime roles cannot own tables or bypass row security. Separate ingestion/migration credentials from source reader, draft writer and audit append interface.

Ingestion validates provenance, extracts clause-aware sections (PyMuPDF for PDF), masks sensitive fields and publishes a complete manifest only after index and reference validation. Keep a roughly 500-token parent for evidence and overlapping smaller embedding windows within the tokenizer limit. The proposed MiniLM model produces 384 dimensions and truncates beyond 256 word pieces by default. Start with up to 75 tokens overlap subject to window length, retrieve 10 per channel and fuse to 5 per source family, then measure. Resolve a quote back to its parent. Pin the model revision and reindex under a new namespace when it changes. [Model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) · [pgvector](https://github.com/pgvector/pgvector)

## Integration and security

Proposed local addresses are hub 8000, RIA 8001, CMA 8002, REA 8003, ARA 8004, optional dashboard 8501 and PostgreSQL 5432. Bind local services to loopback. Mock RIA fixtures and a mock REA consumer can run within the mock hub. The CMA executable uses only the hub adapter.

| Method and route | Proposed behavior |
|---|---|
| GET /health and /ready | Minimal liveness and configured dependency readiness respectively. Return 503 if required dependencies are unavailable. |
| GET /api/v1/agent/info | Advertise supported business schema, task type and mode to authorized hub. |
| POST /api/v1/a2a/tasks | Secure envelope. Small mock batch returns secured result synchronously (200). Negotiate async acceptance and polling before team integration. |
| GET /api/v1/tasks/{id} and /api/v1/reports/{id} | Authorized hub lookup within tenant and workflow. Return task state or immutable report respectively. Avoid disclosing another tenant's IDs. |

Use team SDK for authenticated encryption and signing. The handoff describes Ed25519, X25519 + HKDF and AES-256-GCM, authenticated header data, sender/recipient, message ID, nonce and key ID. SDK owner defines canonical bytes, signed fields, nonce uniqueness, key distribution/rotation, mTLS/JWT trust and version negotiation. Validate size and rate before expensive operations. Verify signature and authenticated header, freshness, recipient, ACL and decryption/integrity before admitting work. Atomically reserve authenticated message ID within its replay window and validate ABAC against trusted tenant/workflow state. Quarantine sanitized rejections. The historical ±120 s window is a candidate pending SDK agreement.

A duplicate message is a replay. A fresh authenticated envelope carrying identical task content returns the original result or in-progress state. Same tenant/task with changed workflow or payload conflicts. Unique DB constraint plus transactional claim, expiring worker lease and idempotent delivery prevent concurrent duplicate reports. Proposed sanitized error body has exactly code (enum below), correlation_id (nonempty string) and retryable (boolean). Transport representation requires team agreement. INVALID_SCHEMA→422, UNAUTHORIZED→401, FORBIDDEN→403, REPLAY/CONFLICT→409, STALE_MESSAGE→400, DEPENDENCY_UNAVAILABLE→503, INTERNAL_ERROR→500. Only transient operational errors are retryable with a fresh envelope. Rate/size rejection may occur at gateway (429/413).

Mask PAN, Aadhaar, phone, email and account numbers before embedding, prompts, telemetry or export. Use keyed pseudonyms where synthetic customer joins are needed. Validate exact excerpts against the authorized redacted source representation and retain its version/hash. No raw transaction data needed. Treat retrieved text as data, allowlist source lookups, bind context outside prompts, validate model output and reject instructions embedded in sources. Configure keys via secrets outside repo. Audit hashes permit tamper detection; protected append-only checkpoints require a separately operated store. Integrated mode fails startup without SDK, identity and trust configuration. Local in-process transport uses synthetic identities, explicit mock mode and a distinct entry point. Cryptographic assurance is gated on real SDK tests.

## Provisional business schemas

The two JSON Schema Draft 2020-12 documents below define the proposed local task and completed report **inside** the envelope. Validate date formats explicitly, reject duplicate JSON keys and preserve decimal precision. The normalized example in Integration_Contracts.md is the baseline. Additional result fields close omissions in its abbreviated example. Retain 1.0 only within the mock profile. The hub must explicitly negotiate a team version before integration.

### Task payload

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema_version",
    "workflow_id",
    "task_id",
    "tenant_id",
    "source_agent",
    "target_agent",
    "task_type",
    "payload"
  ],
  "properties": {
    "schema_version": {"const":"1.0"},
    "workflow_id": {"type":"string","minLength":1},
    "task_id": {"type":"string","minLength":1},
    "tenant_id": {"type":"string","minLength":1},
    "source_agent": {"const":"RIA"},
    "target_agent": {"const":"CMA"},
    "task_type": {"const":"COMPLIANCE_MAPPING"},
    "payload": {
      "type": "object",
      "additionalProperties": false,
      "required": ["circular_id","regulator","effective_date","obligations"],
      "properties": {
        "circular_id": {"type":"string","minLength":1},
        "regulator": {"type":"string","minLength":1},
        "effective_date": {"type":"string","format":"date"},
        "obligations": {"type":"array","items":{"$ref":"#/$defs/obligation"},"minItems":1}
      }
    }
  },
  "$defs": {
    "condition": {
      "type": "object",
      "additionalProperties": false,
      "required": ["field","operator","value"],
      "properties": {
        "field": {"type":"string","minLength":1},
        "operator": {"enum":["EQ","NE","GT","GTE","LT","LTE","IN"]},
        "value": {
          "anyOf": [
            {"type":["string","number","boolean"]},
            {"type":"array","items":{"type":["string","number","boolean"]},"minItems":1}
          ]
        },
        "currency": {"type":"string","pattern":"^[A-Z]{3}$"},
        "unit": {"type":"string","minLength":1}
      }
    },
    "obligation": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "obligation_id",
        "clause_id",
        "obligation_type",
        "description",
        "applicability",
        "change_type",
        "conditions",
        "condition_logic",
        "required_action",
        "severity",
        "source_evidence"
      ],
      "properties": {
        "obligation_id": {"type":"string","minLength":1},
        "clause_id": {"type":"string","minLength":1},
        "obligation_type": {"enum":["TRANSACTION_RULE","PROCESS_TASK","MIXED"]},
        "description": {"type":"string","minLength":1},
        "applicability": {"enum":["APPLICABLE","NOT_APPLICABLE","UNKNOWN"]},
        "change_type": {"enum":["NEW","AMENDS","REITERATES"]},
        "conditions": {"type":"array","items":{"$ref":"#/$defs/condition"},"minItems":0},
        "condition_logic": {"enum":["AND","OR"]},
        "required_action": {"anyOf":[{"enum":["BLOCK","FLAG","HOLD"]},{"type":"null"}]},
        "severity": {"enum":["LOW","MEDIUM","HIGH","CRITICAL"]},
        "source_evidence": {
          "type": "object",
          "additionalProperties": false,
          "required": ["page","clause","quote"],
          "properties": {
            "page": {"type":"integer","minimum":1},
            "clause": {"type":"string","minLength":1},
            "quote": {"type":"string","minLength":1}
          }
        }
      }
    }
  }
}
```

### Completed draft report

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema_version",
    "workflow_id",
    "task_id",
    "tenant_id",
    "source_agent",
    "message_type",
    "processing_status",
    "report_id",
    "report_version",
    "approval_status",
    "snapshot_id",
    "report_hash",
    "summary",
    "mapping_results"
  ],
  "properties": {
    "schema_version": {"const":"1.0"},
    "workflow_id": {"type":"string","minLength":1},
    "task_id": {"type":"string","minLength":1},
    "tenant_id": {"type":"string","minLength":1},
    "source_agent": {"const":"CMA"},
    "message_type": {"const":"RESULT"},
    "processing_status": {"const":"COMPLETED"},
    "report_id": {"type":"string","minLength":1},
    "report_version": {"type":"integer","minimum":1},
    "approval_status": {"const":"PENDING"},
    "snapshot_id": {"type":"string","minLength":1},
    "report_hash": {"type":"string","pattern":"^[0-9a-f]{64}$"},
    "summary": {
      "type": "object",
      "additionalProperties": false,
      "required": ["total_obligations","compliant","modify","new","process_task","needs_review","not_applicable"],
      "properties": {
        "total_obligations": {"type":"integer","minimum":0},
        "compliant": {"type":"integer","minimum":0},
        "modify": {"type":"integer","minimum":0},
        "new": {"type":"integer","minimum":0},
        "process_task": {"type":"integer","minimum":0},
        "needs_review": {"type":"integer","minimum":0},
        "not_applicable": {"type":"integer","minimum":0}
      }
    },
    "mapping_results": {"type":"array","items":{"$ref":"#/$defs/result"},"minItems":1}
  },
  "$defs": {
    "condition": {
      "type": "object",
      "additionalProperties": false,
      "required": ["field","operator","value"],
      "properties": {
        "field": {"type":"string","minLength":1},
        "operator": {"enum":["EQ","NE","GT","GTE","LT","LTE","IN"]},
        "value": {
          "anyOf": [
            {"type":["string","number","boolean"]},
            {"type":"array","items":{"type":["string","number","boolean"]},"minItems":1}
          ]
        },
        "currency": {"type":"string","pattern":"^[A-Z]{3}$"},
        "unit": {"type":"string","minLength":1}
      }
    },
    "evidence": {
      "type": "object",
      "additionalProperties": false,
      "required": ["source_id","version","section","quote","source_kind","source_hash"],
      "properties": {
        "source_id": {"type":"string","minLength":1},
        "version": {"type":"string","minLength":1},
        "section": {"type":"string","minLength":1},
        "quote": {"type":"string","minLength":1},
        "source_kind": {"enum":["CIRCULAR","POLICY","CONTROL","RULE","PROFILE","INVENTORY","DICTIONARY","REFERENCE"]},
        "source_hash": {"type":"string","pattern":"^[0-9a-f]{64}$"}
      }
    },
    "result": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "obligation_id",
        "circular_id",
        "clause_id",
        "status",
        "reason",
        "matched_policies",
        "matched_controls",
        "matched_rules",
        "identified_gaps",
        "recommendation",
        "rule_requirements",
        "process_task",
        "evidence",
        "inventory_state",
        "missing_evidence",
        "policy_change_required",
        "human_review_required"
      ],
      "properties": {
        "obligation_id": {"type":"string","minLength":1},
        "circular_id": {"type":"string","minLength":1},
        "clause_id": {"type":"string","minLength":1},
        "status": {"enum":["COMPLIANT","MODIFY","NEW","PROCESS_TASK","NEEDS_REVIEW","NOT_APPLICABLE"]},
        "reason": {"type":"string","minLength":1},
        "matched_policies": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": ["policy_id","version","section"],
            "properties": {
              "policy_id": {"type":"string","minLength":1},
              "version": {"type":"string","minLength":1},
              "section": {"type":"string","minLength":1}
            }
          },
          "minItems": 0
        },
        "matched_controls": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": ["control_id","version"],
            "properties": {"control_id":{"type":"string","minLength":1},"version":{"type":"string","minLength":1}}
          },
          "minItems": 0
        },
        "matched_rules": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": ["rule_id","version"],
            "properties": {"rule_id":{"type":"string","minLength":1},"version":{"type":"integer","minimum":1}}
          },
          "minItems": 0
        },
        "identified_gaps": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": ["field","operator","existing_value","required_value","gap_type"],
            "properties": {
              "field": {"type":"string","minLength":1},
              "operator": {"type":"string","minLength":1},
              "existing_value": {
                "anyOf": [
                  {
                    "anyOf": [
                      {"type":["string","number","boolean"]},
                      {"type":"array","items":{"type":["string","number","boolean"]},"minItems":1}
                    ]
                  },
                  {"type":"null"}
                ]
              },
              "required_value": {
                "anyOf": [
                  {
                    "anyOf": [
                      {"type":["string","number","boolean"]},
                      {"type":"array","items":{"type":["string","number","boolean"]},"minItems":1}
                    ]
                  },
                  {"type":"null"}
                ]
              },
              "currency": {"type":"string","minLength":1},
              "gap_type": {"type":"string","minLength":1}
            }
          },
          "minItems": 0
        },
        "recommendation": {
          "type": "object",
          "additionalProperties": false,
          "required": ["action","description"],
          "properties": {
            "action": {"enum":["RECORD","MODIFY_RULE","CREATE_RULE","ASSIGN_TASK","ESCALATE"]},
            "target_rule_id": {"type":"string","minLength":1},
            "description": {"type":"string","minLength":1}
          }
        },
        "rule_requirements": {
          "anyOf": [
            {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "conditions",
                "condition_logic",
                "required_action",
                "severity",
                "effective_date",
                "preservation_constraints"
              ],
              "properties": {
                "conditions": {"type":"array","items":{"$ref":"#/$defs/condition"},"minItems":0},
                "condition_logic": {"enum":["AND","OR"]},
                "required_action": {"anyOf":[{"enum":["BLOCK","FLAG","HOLD"]},{"type":"null"}]},
                "severity": {"enum":["LOW","MEDIUM","HIGH","CRITICAL"]},
                "effective_date": {"type":"string","format":"date"},
                "preservation_constraints": {"type":"array","items":{"type":"string","minLength":1},"minItems":0}
              }
            },
            {"type":"null"}
          ]
        },
        "process_task": {
          "anyOf": [
            {
              "type": "object",
              "additionalProperties": false,
              "required": ["owner_role","description"],
              "properties": {"owner_role":{"type":"string","minLength":1},"description":{"type":"string","minLength":1}}
            },
            {"type":"null"}
          ]
        },
        "evidence": {"type":"array","items":{"$ref":"#/$defs/evidence"},"minItems":0},
        "inventory_state": {"enum":["COMPLETE","INCOMPLETE","UNKNOWN"]},
        "missing_evidence": {"type":"array","items":{"type":"string","minLength":1},"minItems":0},
        "policy_change_required": {"anyOf":[{"type":"boolean"},{"type":"null"}]},
        "human_review_required": {"const":true}
      }
    }
  }
}
```

### Semantic checks across fields and documents

- Input IDs are unique per task for obligations. Envelope context must match task identity. Source clause must equal clause_id. Verify page/quote against circular_id in the snapshot. Resolve the circular version uniquely or request review. For transaction rules require a nonempty predicate and action. For procedural duties allow an empty conditions array and null action. Enforce dictionary types without coercion, homogeneous nonempty arrays for IN and scalar values for all other operators. Monetary fields require matching currency and scale. Structural errors reject the task. Well-formed OR, mixed, missing exception semantics or unknown dictionary field can be retained and escalated. An unsupported schema version or operator token fails schema validation.
- One result per input ID, preserving circular/clause IDs and order. Summary is the histogram plus total. Evidence sections identify page/clause for regulatory quotes. Each matched version resolves within snapshot_id. Rule versions are positive integers in matched_rules and use the equivalent decimal text in evidence. Include a verified circular excerpt for each accepted decision, rule evidence for enforcement claims and manifest evidence for completeness. For review, retain available evidence and enumerate missing items.
- Each status selects its action in order: COMPLIANT→RECORD, MODIFY→MODIFY_RULE, NEW→CREATE_RULE, PROCESS_TASK→ASSIGN_TASK, NEEDS_REVIEW→ESCALATE, NOT_APPLICABLE→RECORD. MODIFY must identify a matched target version via target_rule_id and include at least one field gap. MODIFY and NEW require non-null rule_requirements with supported predicate, action, effective date and preservation constraints. Other results carry null rule_requirements. PROCESS_TASK requires process_task. A separate policy update can accompany an actionable result. Unknown policy impact is null. NEEDS_REVIEW requires nonempty missing_evidence describing the outstanding question. All rule decisions require COMPLETE inventory.
- Proposed local hash is SHA-256 of the canonical UTF-8 report excluding report_hash. Use one documented canonicalization profile, agreed numeric range/decimal encoding and cross-language byte fixtures before hashing for integration. For the mock profile use sorted keys by Unicode code point, compact UTF-8 JSON, unescaped non-ASCII, JSON control-character escapes, exact base-10 numbers in plain notation with trailing fractional zeros removed and negative zero normalized to zero. Freeze serialized report bytes at commit. Route any changed report as a new version requiring fresh hub approval.
- Hub binds authenticated approval to tenant, workflow, report ID/version/hash, approver identity, timestamp and approved obligation IDs. Its REA projection contains the approved actionable subset, target ID/version for modifications, requirements, evidence and preservation constraints. PROCESS_TASK and NEEDS_REVIEW stay on the owner queue. Review mixed obligations until RIA supplies separate linked IDs or a dual-output contract is agreed.

## Proposed project layout

Paths below describe future implementation. The three planning documents and supplied references live in docs/.

```text
D:/CMA/
  AGENTS.md
  README.md                        Windows setup, modes, demo, integration
  .gitignore  .env.example          configuration names and safe defaults
  pyproject.toml  requirements.lock tested dependency set
  Dockerfile  compose.yaml          CMA and pgvector local services
  alembic.ini  migrations/versions/
  app/
    main.py  config.py             service entry point and validated settings
    api/                           task, report, health and capability routes
    schemas/                       strict task, result, error, evidence models
    workflow/                      graph, typed state, retry and deadline policy
    mapping/                       normalize, scope, compare, classify, verify, report
    retrieval/                     lexical, vector, structured lookup, fusion
    providers/                     embeddings and structured LLM adapters
    prompts/                       versioned policy-mapping template
    db/                            tenant context, source reads, tasks, artifact writes
    security/                      shared SDK adapter, authorization, DLP, audit
  ingestion/                       separate CLI, loaders, chunking, manifest publication
  mocks/                           local hub, RIA fixture sender, REA consumer, test identity
  fixtures/synthetic/              two tenants, circulars, rules, policies, controls,
                                   profiles, dictionary, reference lists, manifests
  evaluation/                      reviewed labels, corpus splits, metric runner
  demo/                            optional Streamlit hub client
  tests/{unit,contract,integration,security,e2e}/
  docs/                            sources, plan, decisions, progress and future API export
```

## Build order and acceptance gates

| Phase | Work and evidence required to pass |
|---|---|
| 1 · Contract and local shell | Python 3.11 environment, config, FastAPI/Pydantic models, mock hub. Health responds; configured readiness reflects dependencies. Validate normalized example, complete report and error fixtures. Reject unknown fields, duplicate obligations and identity mismatches. Export schema snapshots and document differences. |
| 2 · Data | Migrate PostgreSQL, seed two synthetic tenants including colliding IDs, versioned inventory, policy/control links and dictionary. Verify as-of snapshot, completeness flags, cross-tenant isolation, runtime denial of source writes and separate ingestion rights. |
| 3 · Comparison and report | Offline deterministic fixture path, all six outcomes and clause/field evidence. Check 49,999.99, 50,000, 99,999.99, 100,000, non-cash, PAN verified, disjoint/adjacent coverage, wrong action, equality boundary, unknown FX, nulls, exceptions and conflicting versions. Summary balances; policy-only text cannot prove enforcement. |
| 4 · Actual RAG | Ingest synthetic documents, compute real local embeddings, query PostgreSQL full-text/vector indexes plus scoped inventory and inspect trace. Held-out labelled clauses retrieve correct version; wrong-tenant candidates never appear; stale/inaccessible inventory leads to review. Measure Recall@5. |
| 5 · LLM | Configure real bank-hosted/local or approved external model. Demonstrate structured mappings on unseen synthetic phrasing and verify citations against the KB. Offline doubles test malformed output, fabrication, timeout and prompt injection. Record model revision, redacted request metadata and measured provider run. |
| 6 · Agent workflow | LangGraph processes batches with targeted retrieval, early termination and maximum three attempts. Demonstrate one recovered evidence gap and one exhausted review. Test deadline, crash/resume, concurrent duplicate tasks and dependency failure without partial completed report. |
| 7 · Secure transport | Exercise mock hub routing and local authorization. With SDK, run real signed/encrypted round trip and rejection tests for tamper, wrong sender/recipient/key, stale/replayed messages, tenant mismatch, downgrade and bypass. Verify legitimate retries, DLP, audit continuity and unavailable SDK startup failure. Record mock and SDK results separately. |
| 8 · Demonstration | CLI or optional Streamlit submits via hub, presents clause, retrieved versions, gap, reason and pending owner action and exports the exact JSON. Show secure rejection and audit reference using available adapter, label mode. Change a bank rule fixture, re-ingest, rerun and show changed coverage. |
| 9 · Evaluation | Independent reviewer labels withheld synthetic KYC, AML and UPI/IPO variants across statuses. Freeze corpus, split by circular family, record seeds, model versions and sample counts. Report per-class precision/recall, confusion matrix, abstentions, p50/p95 latency and failures by stage. Reproduce on clean Windows setup. |
| 10 · Team integration | Replace mock adapter with team SDK, negotiate schema and errors, use actual RIA artifact through real hub. Owner approves exact hash; REA accepts only approved changes, altered hash and stale approval rejected. Verify open policy/review tasks survive hub early-stop logic and release approval remains independent. Record artifacts and team sign-off. |

Proposed Phase 9 targets from the roadmap are ≥95% classification accuracy across all labelled outcomes (count unexpected abstentions as errors), ≥95% Recall@5 (relevant retrieved sources divided by labelled relevant sources per query, then macro-average), 100% schema validity and verified traceability for accepted mappings, and zero observed unauthorized writes, tenant leaks or approval bypass in the test suite. Include denominator and per-family results. Measure rankings on a declared five-result list per evaluated source family. Use separate operational/security pass criteria so availability failures cannot improve accuracy by dropping examples.

After each phase record commands, fixture versions, expected/actual outcome, test totals, failures and unresolved dependencies in DEVELOPMENT_PROGRESS.md. Update decisions and the plan when scope or the contract changes. Mock-only phases can proceed following user approval; actual security and integration gates remain open until their evidence exists.

## Windows 11 setup proposal

Required for the proposed local path: Windows PowerShell, 64-bit Python 3.11 with launcher and venv, and PostgreSQL with pgvector. Use Git for the implementation checkout. The selected DB setup uses Docker Desktop with Compose, WSL 2 and virtualization enabled. An accessible team-managed PostgreSQL/pgvector instance can replace local Docker. VS Code with Python extension and Postman are optional. CPU embeddings are sufficient for the initial corpus. A real LLM endpoint or local inference service and a cached embedding model are dependencies for the full demonstration. Confirm egress, permitted provider and hardware before choosing a local LLM size.

Install WSL in elevated PowerShell if needed, restart, then check the distro version. Install Docker Desktop with Linux containers and start its engine. Confirm Windows build, hardware and organizational license eligibility against the vendor requirements. [Microsoft WSL installation](https://learn.microsoft.com/en-us/windows/wsl/install) · [Docker Desktop for Windows](https://docs.docker.com/desktop/setup/install/windows-install/)

```powershell
wsl --install
# After restart
wsl --update
wsl --list --verbose
git --version
py -3.11 --version
docker version
docker compose version
```

Planned commands from the workspace once their phase deliverables exist. Use the venv interpreter directly, avoiding PowerShell activation-policy changes. Supply local secrets outside source control. Install only tested dependency pins (FastAPI/Uvicorn, Pydantic, SQLAlchemy/psycopg, Alembic, pgvector, Sentence Transformers, LangGraph, chosen provider SDK and pytest/httpx). Use LangChain only for a needed provider integration, PyMuPDF for PDF fixtures and Streamlit for the optional viewer. Use the shared SDK for crypto operations.

```powershell
Set-Location D:\CMA
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
Copy-Item .env.example .env
docker compose up -d db
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m ingestion --fixture fixtures/synthetic
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m mocks.hub --start-cma --port 8000
# From a second PowerShell session
Invoke-RestMethod http://127.0.0.1:8002/ready
.\.venv\Scripts\python.exe -m demo.submit --case cash-pan
```

The planned mock launcher starts the CMA subprocess on 8002 using development configuration. The submission CLI calls the local hub. Success means readiness, a fresh task ID and a retrievable PENDING report with matching evidence and counts. Integrated launch instead loads the real SDK and configured hub identity. Lock dependencies, model revision and container digest after testing on the selected workstation.

## Decisions needed from the team

| Owner | Question and affected gate | Independent-development default |
|---|---|---|
| Orchestrator and security | Where are the current repo, shared SDK, conformance fixtures and trust configuration? Confirm transport sender, logical origin, canonicalization, replay store/window, role claims, payload limits, retries and sync/async behavior before phases 7/10. | Mock hub, fresh transport IDs, local synchronous batches, isolated development identity. |
| RIA | How are mixed obligations, scope, exceptions, effective windows, missing values and change lineage encoded? Is the circular version/hash supplied out of band? | Preserve clause and snapshot. Route unrepresentable or conflicting meaning to review. |
| Bank KB / REA | Who attests complete inventory and its freshness? Supply actual DSL, field dictionary, action precedence, versions, target identifiers and approved handoff examples. | Synthetic authoritative manifests and typed conjunctions. Unsupported comparisons escalate. |
| Orchestrator / owners | How are per-obligation approvals, edits, outstanding policy tasks and approval invalidation tracked? | Pending immutable report; mock hub owns approval simulation and approved subset. |
| Team lead | Which model, hosting, credentials, egress and audit-retention rules apply? Who reviews labels? What are the official deadline, rubric and required demo artifacts? | Synthetic corpus, configurable model, offline test doubles and local demo. |
| Release owner | Which rollout schedule applies? Deck and historical log differ. | ARA/Orchestrator own rollout; CMA produces requirement-level preservation constraints. |

## Shared repository upgrade, 30 November
The existing database has pgvector 0.8.7 and no visible public application tables. Add a versioned shared banking schema, synthetic baseline, restricted reader grants, and separately validated CMA_RESULT projection. Preserve the original internal report. Verify exact references and approvals before enabling handoff. Real hybrid retrieval, workflow and dashboard must be built from the foundation.
