# Provisional RIA review result

RIA tasks with unresolved evidence use `2.0-provisional` of `CMA_RESULT`. The generated schema is [ria_review_result.json](../app/schemas/ria_review_result.json). The existing approved executable mapping projection remains version 1.0.

The provisional envelope retains message, workflow, task, correlation and tenant IDs; CMA as sender; Orchestrator as recipient; a processing status of `REVIEW_REQUIRED`; and `approval.status` as `PENDING`. Each RIA obligation produces one result with its original ID, statement, claimed source and citation, normalized facts when available, candidate evidence, retrieval status, registry support, matched collections, structured review gap and reason. `HUMAN_REVIEW` is an explicit classification. `matched_policies`, `matched_controls` and `matched_rules` remain empty until a candidate is verified as actual coverage. `executable_rule_applicability` is `NOT_ASSESSED`.

The team must agree on the external review representation before treating version 2 as an Orchestrator or REA contract. The mock Orchestrator receives it over the existing signed channel. The current prototype does not send review results to REA.
