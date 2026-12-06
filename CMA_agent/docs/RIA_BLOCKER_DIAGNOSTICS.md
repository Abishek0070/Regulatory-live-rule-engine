# RIA blocker diagnostics (baseline, 5 December 2026)

This is an inspection of persisted, unchanged C1 and SEBI reports before the generic-support changes. Candidate counts are retrieval hits, not coverage proof. The structured count is the tenant-wide assertion inventory, not applicable matches.

## c1

| Obligation ID | Type | Normalization | Conditions | Candidates | Structured inventory | Eligible | Blockers / review reason |
|---|---|---|---:|---:|---:|---|---|
| c9bb9731-49ec-5a84-a05b-d37e9e7ebd29 | EXECUTABLE_RULE | COMPLETE | 0 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION, EXECUTABLE_PROOF_UNAVAILABLE |
| 9f48ee0f-a1c9-53bc-9993-f5504f4386c0 | UNAVAILABLE | UNAVAILABLE | 0 | 30 | 102 | no | NORMALIZATION_UNAVAILABLE, UNSUPPORTED_NORMALIZATION |
| 93d51c6d-f2bd-513f-8c9d-f1f68b0f09f7 | UNAVAILABLE | UNAVAILABLE | 0 | 30 | 102 | no | NORMALIZATION_UNAVAILABLE, UNSUPPORTED_NORMALIZATION |
| 77c370de-0006-5b1b-af5e-aad75dfa0dfd | UNAVAILABLE | UNAVAILABLE | 0 | 30 | 102 | no | NORMALIZATION_UNAVAILABLE, UNSUPPORTED_NORMALIZATION |
| 9191b9d3-7d97-55ae-8881-7d93d6464305 | EXTERNAL_REGULATORY_REFERENCE | COMPLETE | 0 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION, UNSUPPORTED_REQUIREMENT_TYPE |
| 701b2892-f396-5c57-883c-f08abf560893 | EXTERNAL_REGULATORY_REFERENCE | COMPLETE | 1 | 30 | 102 | no | UNSUPPORTED_REQUIREMENT_TYPE |

Baseline: 6 received; 3 normalized; 0 eligible; 0 compared; classification counts {'HUMAN_REVIEW': 6}.

## ria_v3

| Obligation ID | Type | Normalization | Conditions | Candidates | Structured inventory | Eligible | Blockers / review reason |
|---|---|---|---:|---:|---:|---|---|
| 80510f6c-c94b-5656-975a-3bb3413c6e0b | REPORTING_REQUIREMENT | COMPLETE | 1 | 30 | 102 | yes | RETRIEVAL_COMPLETENESS_UNPROVEN |
| d1782735-5b3c-5826-9f2b-2fcd48606b78 | OPERATIONAL_CONTROL | COMPLETE | 1 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION |
| 1fc3f925-fb51-5648-8433-992b6491284d | EXECUTABLE_RULE | COMPLETE | 1 | 30 | 102 | no | EXECUTABLE_PROOF_UNAVAILABLE |
| d0bf434c-872b-5844-af65-76a01470c5f6 | EXECUTABLE_RULE | COMPLETE | 1 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION, EXECUTABLE_PROOF_UNAVAILABLE |
| 2695db40-67ce-5475-9de6-a85b3fed7ba6 | OPERATIONAL_CONTROL | COMPLETE | 0 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION |
| 51b973ae-cfb3-5575-9b4d-0a6e346c30dc | OPERATIONAL_CONTROL | COMPLETE | 0 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION |
| 8ceb4027-250e-557a-aea1-07ffc960a7e3 | OPERATIONAL_CONTROL | COMPLETE | 0 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION |
| 6efe8ded-7be4-54f7-b27e-6dd3dd1ce5c2 | EXECUTABLE_RULE | COMPLETE | 0 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION, EXECUTABLE_PROOF_UNAVAILABLE |
| 7aad6268-40f6-508b-81b4-da28d9fdd4fe | APPLICATION_VALIDATION | COMPLETE | 0 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION |
| 59ef416c-7a1c-5be6-bd9c-9fba516668a5 | OPERATIONAL_CONTROL | COMPLETE | 0 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION |
| 64c2b0a1-3388-5375-9470-5243fd71fb6e | OPERATIONAL_CONTROL | COMPLETE | 1 | 30 | 102 | yes | RETRIEVAL_COMPLETENESS_UNPROVEN |
| 2a37cd19-d9f0-5fb2-aaa5-02c50bc63901 | POLICY_REQUIREMENT | COMPLETE | 0 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION |
| b90e6604-741d-5f12-86a5-a357c9ec7ab3 | OPERATIONAL_CONTROL | COMPLETE | 0 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION |
| dcc717dc-4ddd-574b-9bf8-cb7590127aa5 | OPERATIONAL_CONTROL | COMPLETE | 1 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION |
| b45b32aa-5241-5e1d-bc54-f9720cc6c5b8 | EXECUTABLE_RULE | COMPLETE | 1 | 30 | 102 | no | EXECUTABLE_PROOF_UNAVAILABLE |
| 4b90b8f6-f3be-5846-980b-f8dccff63420 | EXECUTABLE_RULE | COMPLETE | 1 | 30 | 102 | no | EXECUTABLE_PROOF_UNAVAILABLE |
| c298d984-b6de-5fcf-8aa0-80da8bc9225a | POLICY_REQUIREMENT | COMPLETE | 1 | 30 | 102 | yes | RETRIEVAL_COMPLETENESS_UNPROVEN |
| 58df0cf9-6c05-53ee-a3ab-5131037ca5f6 | OPERATIONAL_CONTROL | COMPLETE | 0 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION |
| 8b6a321b-ffdd-5469-b25a-a32491f5bb1f | EXECUTABLE_RULE | COMPLETE | 1 | 30 | 102 | no | EXECUTABLE_PROOF_UNAVAILABLE |
| 36130b8f-29d6-59f8-9f88-21ebda53d5f8 | OPERATIONAL_CONTROL | COMPLETE | 1 | 30 | 102 | yes | RETRIEVAL_COMPLETENESS_UNPROVEN |
| f569c0fb-12fd-5f0b-8379-b4ceeaf37707 | OPERATIONAL_CONTROL | COMPLETE | 0 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION |
| 973cadd7-7bf7-5e6c-88eb-0592e1317aa0 | OPERATIONAL_CONTROL | COMPLETE | 0 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION |
| 0b1b4a52-032d-5104-9870-ef721bdaf141 | OPERATIONAL_CONTROL | COMPLETE | 1 | 30 | 102 | yes | RETRIEVAL_COMPLETENESS_UNPROVEN |
| dc6a7bb3-18bb-57a4-a3b5-d010b43d5083 | APPLICATION_VALIDATION | COMPLETE | 1 | 30 | 102 | yes | RETRIEVAL_COMPLETENESS_UNPROVEN |
| 8db76354-86d3-5b60-b03e-ab6096412beb | APPLICATION_VALIDATION | COMPLETE | 2 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION |
| 14feab64-c773-525b-8374-bbb004e22c62 | EXECUTABLE_RULE | COMPLETE | 1 | 30 | 102 | no | EXECUTABLE_PROOF_UNAVAILABLE |
| 08875409-cc04-564b-81b0-865f459296d2 | OPERATIONAL_CONTROL | COMPLETE | 0 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION |
| 56e0b3e9-a53d-58b2-85f6-3566408a186b | APPLICATION_VALIDATION | COMPLETE | 1 | 30 | 102 | yes | RETRIEVAL_COMPLETENESS_UNPROVEN |
| e9ac8218-0d34-5832-a870-8d1d26581c5c | OPERATIONAL_CONTROL | COMPLETE | 1 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION |
| 7eadcab1-d13d-59c7-933b-e11fd43a400b | OPERATIONAL_CONTROL | COMPLETE | 1 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION |
| 5f46c25b-02af-5a29-9b57-d436cfa943c9 | OPERATIONAL_CONTROL | COMPLETE | 0 | 30 | 102 | no | UNSUPPORTED_NORMALIZATION |

Baseline: 31 received; 31 normalized; 7 eligible; 7 compared; classification counts {'HUMAN_REVIEW': 31}.

## Root causes

- Unsupported normalization: the current canonicalizer requires at least one AND predicate with a field/operator/value it understands; procedural, external-reference and multi-condition obligations often cannot meet that shape.
- Provider or parsing unavailable: C1 has three persisted null normalizations; the current persisted result collapses provider, schema and grounding failures, so the exact cause cannot be reconstructed from these artifacts.
- Executable proof: executable obligations are blocked because the provisional REA T06 registry is limited. This is a distinct limitation from policy/control evidence.
- Coverage and inventory: SEBI has seven eligible comparisons with no applicable structured assertion and no complete real-bank inventory. They properly remain HUMAN_REVIEW, not NEW.
- Retrieval: all obligations received candidates, but similarity candidates and 102 tenant assertions do not establish applicable coverage.
