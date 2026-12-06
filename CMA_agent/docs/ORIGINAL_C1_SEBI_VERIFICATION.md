# Original C1 and SEBI synthetic comparison verification

Date: 6 December 2026. This is a fictional BANK-001 development demonstration. Original RIA files were submitted unchanged through the local signed Orchestrator path. The approval gate remains PENDING and CMA did not alter authoritative rules or contact REA.

## Original input integrity

| Input | Obligations | SHA256 |
| --- | ---: | --- |
| `data/ria_inputs/c1.json` | 6 | `567d6a1f3dd94fd37be92c954b63a3f046a2a8dadced3ec6dc5599cbe0ba77ef` |
| `data/ria_inputs/ria_v3.json` | 31 | `ef0b67217d360c64aa78bf279b440dd59834997288d08d4a9cd8e89d34682b68` |

## Added bank knowledge

`DEV-CMA-ORIGINAL-RIA:1.0` adds two fictional source documents, seven clauses, seven policies with active versions and sections, seven controls, and 14 structured coverage assertions. No regulatory obligation rows, rule-like authoritative records, or executable REA rules were added. MiniLM indexed 51 new chunks, bringing BANK-001 to 673 chunks. Four tenant/domain/source-type manifests are COMPLETE and CURRENT: SECURITIES POLICY/CONTROL and SECURITISATION POLICY/CONTROL. The manifest verifier checks source identities, active versions, coverage identities, unexpected records and the full index. An additional apply skipped all 51 rows; an additional index run inserted zero chunks.

The reusable concepts are ASBA form publication, online prospectus access, ASBA numbering, bid amount validation, issue reporting, investor PAN matching, and SPE contract arrangements. The ASBA bank control has a zero-day publication lead, weaker than the source's one-day lead. The SPE agreement control covers arrangements but lacks the minimum-ticket compliance term. The dataset has no applicable bid-revision-print or ASBA-link publication control.

## Final actual results

| Input | Task | Received | Normalized | Compared | FULL | PARTIAL | NEW | HUMAN_REVIEW | Failed |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C1 | `aaddbfde-e6f6-436d-8279-860c5b49cf9b` | 6 | 4 | 1 | 0 | 1 | 0 | 5 | 0 |
| SEBI | `c0207838-58b0-4fef-85cb-c82ab89bf83a` | 31 | 29 | 7 | 1 | 1 | 2 | 27 | 0 |

- C1 PARTIAL: the SPE agreement obligation selected `DEV-ORIG-SPE-ARRANGEMENTS-CTRL`. Its arrangement condition is covered; `spe.arrangements.minimum_ticket_compliance` is missing.
- SEBI FULL: online prospectus access selected `DEV-ORIG-SEC-PROSPECTUS-CTRL` with matching entity, operation, action and scope.
- SEBI PARTIAL: ASBA form website publication selected `DEV-ORIG-SEC-ASBA-FORM-CTRL`. The actual comparison shows a weaker zero-day lead against the required one-day lead and an issue-specific scope gap.
- SEBI NEW: bid-revision-form printing and ASBA facility hyperlink publication selected no applicable coverage under the complete fictional SECURITIES CONTROL inventory. They have `NO_APPLICABLE_COVERAGE` gaps. Other dataset records were searched too; none governed those operations.

The full source text, normalized terms, candidate evidence, exact selected IDs, predicates, gaps and blockers for all 37 obligations are in `docs/ORIGINAL_C1_SEBI_CLASSIFICATION_MATRIX.md`. The persisted reports are `docs/verification/c1_cma_result.json` and `docs/verification/ria_v3_cma_result.json`.

## Review limits

C1 retains four unsupported-normalization blockers, one executable-proof blocker, two grounding-invalid normalization outcomes and two unsupported-type blockers (counts overlap). SEBI retains 20 unsupported-normalization blockers, nine executable-proof blockers, three incomplete-retrieval proofs and two provider-unavailable normalization outcomes (counts overlap). The provider errors followed the existing bounded retries. These obligations remain HUMAN_REVIEW; unsupported bid formulas, conditional rejections, external legal references and executable requirements were not coerced into policy coverage. Gemini categorization varies between runs; the source-grounded projection records the original model label and applies only to explicit publication, access and SPE-agreement patterns. No outcome is chosen from an obligation ID, document ID, fixture name or similarity score.

## Verification executed

- `python -m pytest -q`: 98 passed at the final code checkpoint.
- `npm.cmd test`: five React tests passed. `npm.cmd run lint` and `npm.cmd run build` passed, including TypeScript. Vite retained its existing large-bundle warning.
- `python -m scripts.validate_ria_reports`: four persisted generic reports passed the provisional CMA_RESULT JSON Schema.
- `python -m scripts.verify_orchestrator_simulation`: signed submission returned FULL/PARTIAL/NEW/HUMAN_REVIEW; replay returned 403; fresh-envelope retry was idempotent; authenticated lookup, audit and pending approval passed.
- Installed Chrome rendered 6 C1 and 31 SEBI obligation cards; matched source IDs, gaps and NEW scopes were readable. Each downloaded JSON matched its persisted CMA_RESULT; synthetic labeling and PENDING approval were visible; there were zero page errors. Screenshots: `docs/verification/c1_mapping.png` and `docs/verification/ria_v3_mapping.png`.
- `/api/console/integrity` returned `valid=true`, 349 events. `/ready` returned `ready`, `local-secure`. PostgreSQL showed one active inspection and three idle sessions, with no idle-in-transaction sessions.

This does not verify real-bank policies, regulator source authenticity, final team contracts, or production deployment. The shared security SDK and REA T06 handoff remain integration dependencies.
