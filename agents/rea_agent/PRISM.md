# Rule Engineering Agent

The local workspace runs REA through the orchestrator after explicit approval of the exact completed CMA result. Start it from the REA tab. Events use the existing workflow SSE stream. RIA and CMA continue to run independently.

## Runtime setup

Apply migrations/009_rea_registry.sql to the agent project using a migration identity. The synthetic bank connection only needs its existing read permissions. The orchestrator process requires the existing bank, storage and orchestrator settings plus REA_LLM_ENDPOINT (OpenAI-compatible HTTPS chat completions URL), REA_LLM_MODEL and REA_LLM_KEY. Configure these in the private environment. REA_WORKERS defaults to 2 and REA_REPAIR_RETRIES defaults to 3.

The reader verifies CMA's storage digest and joins the result to the approved RIA handoff and original audit artifact. Physical catalogue columns are exposed by qualified name. The engine uses existing bank rules as evidence. Unsupported temporal, aggregation, or qualitative requirements require review. Independently generated tests are frozen before drafting. Per-attempt coverage requires both decision outcomes, each leaf true and false, matching ordered actions, and numeric boundary evidence. A tested candidate is always disabled. Registry rows and content-addressed artifacts are published as drafts.

## Provenance

The prism package adapts the project owner's authorized sivapragasan26/REA-agent source at e95e00c647a6d1c3834cf81ee73eb8d56ae00d74. It includes the PRISM models, registries, validator, evaluator and serializer. The catalogue replaces upstream example fields. Fixture expectations come from independent source-based tests. Upstream specification-oracle expectations depend on the candidate implementation and therefore cannot establish regulatory correctness independently.

## Verification

Run python -m pytest tests/test_rea_intake.py tests/test_rea_prism.py from the repository root. These tests use isolated storage responses and a scripted provider. A live provider and migrated project are needed to verify a real workflow.
