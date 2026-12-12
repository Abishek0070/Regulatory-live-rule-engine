# Rule Engineering Agent

The local workspace runs REA through the orchestrator after explicit approval of the exact completed CMA result. Start it from the REA tab. Events use the existing workflow SSE stream. RIA and CMA continue to run independently.

## Phase-2 draft lifecycle

### Audit-fix configuration

`max_internal_repairs` defaults to 5: one initial generation plus at most five repairs (six draft-generation calls). `repair_attempts` remains a JSON compatibility alias; `REA_MAX_INTERNAL_REPAIRS` takes precedence over the legacy `REA_REPAIR_RETRIES`. Human rejection limit remains 3 by default. `structured_output_retries` is independent: each generation permits one initial output plus that many validation/repair retries, and only exhaustion becomes a failure. With defaults, six draft generations can therefore make up to twelve HTTP generation attempts; assessment and independent test generation have their own structured-output budgets.

HTTP adapters support OpenAI-compatible, OpenAI, Azure OpenAI-compatible, Anthropic Messages, Gemini generateContent and Ollama/local OpenAI-compatible endpoints. Configure the full endpoint including deployment/model path where required. API versions, output token limit and request timeout are typed provider settings in `REA_SETTINGS_JSON`. Ollama/local do not require keys. No SDK dependencies were added.

Set `retrieval.semantic` to `bank-local` and/or `retrieval.reranker` to `local-cosine` to activate local stages in lifecycle execution. They reuse the bank's local feature-hash embedding or cached BGE model; BGE loading disallows model downloads. Unsupported remote providers or missing local dependencies/models fall back deterministically. Feature-hash vectors are a lightweight lexical approximation, not a dense semantic model. NEW does not invoke either stage. Reports record actual fusion/reranking behavior and versioned evidence IDs.

`output_bucket` / `REA_OUTPUT_BUCKET` controls REA output storage; the typed compatibility default is `ara-handoff`. Existing CMA/RIA storage contracts are unchanged. Storage and provider timeouts are configured independently. Prompt versions use safe identifiers resolving only to JSON files inside the REA prompts directory; absent versions fail closed. `v1` remains the default.

History mappings default to `source_kind: synthetic_demo`; only a genuinely historical configured source should use `real_historical`. Repository snapshots declare that no expected labels are supplied. No accuracy labels are fabricated.

Apply [migration 011](../../migrations/011_rea_draft_lifecycle.sql) after 001–010. This adds REA-only lifecycle storage; it does not modify bank data. The new lifecycle replaces aggregate artifact publication. Terminal successful status is `HUMAN_APPROVED_DRAFT`, with exactly `<obligation_id>.dsl` and `<obligation_id>.json` primary artifacts. Candidates remain disabled.

The runtime verifies canonical CMA/RIA lineage, applies the verification gate, selects versioned exact-evidence bank rules, generates independent tests before drafting, validates and interprets bounded PRISM, evaluates typed test acceptance, replays read-only historical fixtures, and enters final human review only after acceptance. Failed attempts use frozen tests. Rejection retains the rejected draft, feedback and prior attempts; redrafting reuses the same frozen suite. Limits produce `REVIEW_REQUIRED`.

`REA_SETTINGS_JSON` accepts the complete typed `ReaSettings` object for retrieval, security, sandbox, test/backtest acceptance, provider and retry settings. It takes precedence over legacy individual environment variables. Configure `REA_HISTORY_MAPPING` with a server-owned JSON object containing `table`, `order_column`, `bank_column`, `fields` (PRISM field to physical column), and optional `version`. History is queried from the bank schema with a bank-ID filter and bounded limit inside a read-only transaction. No historical data is sent to the provider. Without a valid mapping and sufficient historical records, final approval is unavailable.

Retrieval is restricted to exact CMA rule IDs/versions. Lexical reciprocal-rank fusion is deterministic; semantic and reranking callbacks are optional extension points and cannot introduce unrelated lineage. No external retrieval is performed. Versioned prompts reside in [prompts/v1.json](prompts/v1.json). The OpenAI-compatible transport serves remote endpoints and Ollama; validation is performed by the core provider wrapper. Additional adapters can register without engineering changes.

Final review APIs expose the stored package and require its checksum. Approval also checks disabled state and both acceptance decisions. Reports contain evidence, context, explanation, DSL, tests, coverage, backtest metadata/behavioral metrics, history, redaction metadata and provider/prompt identity. Labelled accuracy is reported only when labels are supplied by a data source.

## Runtime setup

Apply migrations/009_rea_registry.sql and migrations/010_rea_verification_gate.sql to the agent project using a migration identity. The synthetic bank connection only needs its existing read permissions. Settings are validated centrally by `agents.rea_agent.config.ReaSettings`; environment settings include REA_LLM_PROVIDER, REA_LLM_ENDPOINT, REA_LLM_MODEL, REA_LLM_KEY, REA_WORKERS, REA_REPAIR_RETRIES, REA_STRUCTURED_OUTPUT_RETRIES, REA_HUMAN_REJECTION_LIMIT, REA_MAX_TEST_CASES, REA_CONTEXT_CHARACTER_BUDGET, and REA_PROMPT_VERSION. The current provider factory implements the OpenAI-compatible wire protocol (also usable with local Ollama-compatible endpoints); a key is optional for the `ollama` adapter and required by the `openai` adapter. Azure OpenAI, Anthropic and Gemini adapters are also available; see the audit-fix configuration above.

The reader verifies CMA's storage digest and joins the result to the approved RIA handoff and original audit artifact. Physical catalogue columns are exposed by qualified name. The engine uses existing bank rules as evidence. Unsupported temporal, aggregation, or qualitative requirements require review. Independently generated tests are frozen before drafting. Per-attempt coverage requires both decision outcomes, each leaf true and false, matching ordered actions, and numeric boundary evidence. A tested candidate is always disabled. Registry rows and content-addressed artifacts are published as drafts.

All CMA tags remain visible to the REA route. COVERED and PARTIAL decisions are stored in `rea_gate_decisions` and bound to the checksum of the exact CMA handoff. Gate APIs resolve canonical tags and statements. COVERED supports REFINE_EXISTING or STOP; PARTIAL supports GAP_ONLY or COMPLETE_RULE. NEW bypasses the gate and has no existing-rule generation basis. Final review is separate from this gate.

Before provider calls, `context_security.build_model_context` uses a default-deny field allowlist, configurable sensitive fields, and composable entity detectors. It redacts credential-like values and serializes supplied content as untrusted evidence rather than instructions. Redaction counts are persisted as security metadata. Policy owners must configure entity detectors for their bank's additional sensitive formats; deterministic detection is not a general-purpose PII classifier.

Live database/provider integration and the frontend build require their respective external environments. Unit tests do not establish live database privilege enforcement or provider quality. The PRISM deadline is checked around bounded interpretation, not implemented as an operating-system process kill.

## Provenance

The prism package adapts the project owner's authorized sivapragasan26/REA-agent source at e95e00c647a6d1c3834cf81ee73eb8d56ae00d74. It includes the PRISM models, registries, validator, evaluator and serializer. The catalogue replaces upstream example fields. Fixture expectations come from independent source-based tests. Upstream specification-oracle expectations depend on the candidate implementation and therefore cannot establish regulatory correctness independently.

## Verification

Run python -m pytest tests/test_rea_intake.py tests/test_rea_prism.py from the repository root. These tests use isolated storage responses and a scripted provider. A live provider and migrated project are needed to verify a real workflow.

## Historical execution versus quality (report version 2)

Historical `accepted` is now derived strictly as `execution_status == PASS AND
quality_status == PASS AND mode == quality_required`. It is review eligibility,
not a synonym for successful replay. Legacy accepted-only reports remain readable
but cannot be newly approved without reassessment. Existing migration 011 and
its JSONB/accepted constraint remain unchanged; no migration is required. Existing
approved records are not rewritten or retroactively reclassified.

Execution verifies disabled PRISM structure/operator/action validity, exact fields,
source loading, bounds, minimum records and maximum evaluation error ratio.
The dedicated repository separately enforces project/TLS identity, read-only
transactions and parameterized bank/dataset pinning. Historical null, missing,
incompatible or non-finite inputs are execution errors, not correctness evidence.
Independent frozen tests and verified CMA/RIA lineage remain upstream gates.

Configure via `REA_SETTINGS_JSON.backtest_policy` (no new environment variables):

```json
{
  "mode": "quality_required",
  "minimum_records": 1,
  "maximum_error_ratio": 0,
  "quality": {
    "minimum_labelled_records": 1,
    "minimum_label_coverage": 1,
    "minimum_accuracy": 1,
    "minimum_precision": null,
    "minimum_recall": null,
    "require_action_labels": false,
    "minimum_action_agreement": 1
  }
}
```

These conservative software defaults are not a regulatory certification standard;
policy owners must review sample sufficiency and thresholds. Legacy minimum/maximum
match-ratio settings remain parseable but are diagnostic-only and never affect
eligibility. `technical_only` yields NOT_EVALUATED quality and accepted=false.
A successful unlabelled run yields INSUFFICIENT_EVIDENCE. Failed execution yields
NOT_EVALUATED. Neither status triggers LLM repair.

Trusted decision labels are opt-in through `REA_HISTORY_MAPPING.expected_column`,
`labels_trusted: true`, and a nonempty `label_reference` naming the owner's reviewed
oracle. `expected_actions_column` optionally names a JSON/JSONB column containing
ordered `{action_type, parameters}` entries; it requires expected_column. All
source identifiers are validated and quoted whole; labels are never SQL expressions.
No columns are guessed. Label trust is a server configuration attestation, not
something inferred from database presence, source provenance or the model.

Only exact MATCH/NO_MATCH labels contribute to confusion counts and quality.
Invalid labels reduce coverage. Labels on errored rows do not contribute; coverage
uses all fetched records as denominator. Undefined precision/recall are null;
if their threshold is required, quality is INSUFFICIENT_EVIDENCE. Optional action
agreement compares ordered action details, never executes actions. Required action
labels must cover every valid decision-labelled record. Synthetic provenance
remains visible even for quality PASS: this does not establish production accuracy.

Each engineering invocation freezes one detached source snapshot in memory before
historical evaluation, including trusted expectations. Repairs reuse that snapshot
and its hash; no historical rows/labels are sent to the drafting model or stored in
reports. A new human-rejection invocation obtains a fresh pinned snapshot and reports
its hash. Only an execution-clean quality FAIL against frozen trusted labels permits
historical-driven repair. Source/configuration failures, insufficient evidence,
technical-only results, and independent-test execution errors stop at REVIEW_REQUIRED
without additional draft calls. Independent-test behavioral/validation failures retain
their existing bounded repair gate. Approval still requires both gates and a disabled
candidate and terminates at HUMAN_APPROVED_DRAFT, never deployment.
