# REA development handoff
Use the existing prism_cma instance or replay alembic upgrade head and python -m scripts.seed on a separate developer machine using the same Compose project configuration. Keep the shared schema and versioned fixtures identical. Configure a tenant-specific reader through the database owner. Never exchange .env, credentials or private keys. Verify an exact rule with app.kb.hydrate_rule and the checksum of the pinned version. To inspect the proposed external payload, validate data/sample_outputs/CMA_PARTIAL.json using CMAResult.model_validate_json. Actual approval, final transport and T06 schema conformance remain team integration gates.

## Verified local secure demo
The three CMA_FULL, CMA_PARTIAL and CMA_NEW files in data/sample_outputs are now real pipeline results. The CARD policy and obligation are synthetic additions for BANK-001. The authoritative inventory digest and scan include all 40 tenant rule versions before scope and effective-date filtering. The final CARD result has null existing_rule and no identified gaps. This external NEW representation still requires teammate confirmation. The executable T06 DSL and shared SDK remain provisional.

Use the existing venv in PowerShell. Start the backend and dashboard in separate terminals in D:\CMA.

```powershell
$env:CMA_MODE = "local-secure"
$env:HF_HUB_OFFLINE = "1"
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8002
```

```powershell
.\.venv\Scripts\python -m streamlit run dashboard/shared.py --server.address 127.0.0.1
```

The Tasks and reviews tab submits through the mock hub and accepts an explicit simulated owner decision. Alternatively run python -m scripts.mock_handoff data/sample_inputs/verify_partial.json. Approval signs the report digest. The mock REA verifies that signature and accepts actionable requirements only. The dashboard uses local OS identity for the mock owner; separate authenticated users and team key management remain integration dependencies. The CMA payload stays PENDING. POST /api/v1/a2a/tasks and POST /api/v1/a2a/lookup accept only signed local-profile envelopes. Generate demo keys once via python -m app.local_keys. Keep this profile on loopback. The signed lookup requires workflow and task IDs.

## Operator demonstration

Use the [React console walkthrough](REACT_FRONTEND_GUIDE.md) for mapping, evidence inspection, human review and audit verification. The React report downloads preserve CMA_RESULT. The separate mock hub demo above remains the route for simulated owner approval.
# Generic CMA result compatibility note (6 December 2026)

The provisional generic CMA_RESULT now includes an optional `rea_compatibility` assessment for each obligation. `rule_needed` is YES only when the normalized type is EXECUTABLE_RULE; APPLICATION_VALIDATION is UNDETERMINED and policy/procedural duties are NOT_ESTABLISHED. `dsl_status` is checked against the currently available T06 `Condition` model: fields `txn.amount`, `txn.channel`, `txn.currency`, `customer.pan_verified`; operators `EQ`, `GTE`; action `BLOCK`. A SUPPORTED status means only that those normalized conditions and action fit this provisional registry. `proposal_status` remains NOT_GENERATED and human approval remains required. CMA does not send directly to REA or change authoritative rules. Final team T06 and approval handoff contracts are still pending.
