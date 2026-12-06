# Versioned RIA input compatibility

The supported source versions are 1.0 and 3.0. The version dispatcher in `app/ria_input.py` selects a separate Pydantic model before adaptation. Generated schemas are `app/schemas/ria_input_v1_0.json` and `app/schemas/ria_input_v3_0.json`. The local React importer receives both from `/api/console/inputs` and chooses by `schema_version`. Unsupported versions return an explicit error.

| Source field | RIA 1.0 | RIA 3.0 | Canonical CMA treatment |
|---|---|---|---|
| `model` | Required | Absent | Preserved in the original source when present |
| `sha256`, `scanner` | Required | Absent | Hash consistency checked for 1.0; no hash invented for 3.0 |
| `artifact_version`, `validation_status` | Absent | Required | Preserved as 3.0 source metadata |
| `job_id` | Required | Required | Preserved as source metadata; never used as workflow or task identity |
| `document.regulator`, `document.source_url` | Required | Required | Preserved for display, retrieval and source validation |
| `obligations` | Nonempty list | Nonempty list | Adapted dynamically with original IDs and statements |
| `citation`, `potential_change` | Required per obligation | Absent in observed 3.0 | Preserved where supplied; missing citation remains unavailable |
| `conditions`, `exceptions`, `regulatory_dependencies`, `requirement_type`, `responsible_entities`, `semantic_classifications` | Absent | Nullable | Preserved verbatim in `ria_input` and offered to normalization |

The canonical task retains the full versioned `ria_input` and an obligation list containing original IDs, descriptions, deadlines and citations when present. The server obtains the tenant from its restricted database identity and creates workflow, task and correlation IDs for local demonstration. A real Orchestrator supplies that scope in its authenticated envelope. The adapter rejects changes between the retained source and canonical task. No uploaded tenant or identity can override that context.

The generic LangGraph performs structured Gemini normalization, authorized source lookup, tenant-filtered hybrid retrieval across documents, clauses, policy sections, controls, rules and prior obligations, then registry inspection and review assessment. Missing citation or trusted document evidence routes an obligation to human review. Source-supplied `validation_status` establishes producer state only. It does not prove regulatory authenticity or compliance coverage. Retrieved candidates are labelled CANDIDATE and do not count as verified policy, control or rule matches.

The current RIA output is a provisional review-capable `CMA_RESULT` version 2.0 described in `docs/RIA_RESULT_CONTRACT_PROPOSAL.md`. The version 1.0 executable result contract remains in use for verified synthetic transaction mapping. A deterministic comparison for broader policy and control requirements and team approval of version 2.0 remain outstanding.

The unchanged C1 version 1.0 fixture produced six HUMAN_REVIEW outcomes. The unchanged SEBI version 3.0 fixture produced 31 HUMAN_REVIEW outcomes with all IDs, statements and semantic classifications preserved. Both received pending approval. Their review outcome reflects missing authoritative source evidence rather than a filename, regulator or obligation count rule.
