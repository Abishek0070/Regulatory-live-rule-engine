# Regulatory Integration Agent
For a new Supabase database, apply `schema.sql` and then the files in `migrations/` in order using the migration account. For an existing database, apply only migrations it has not received. Deploy the updated API after the migrations succeed.

Set `SUPABASE_URL` to the project URL and `SUPABASE_STORAGE_KEY` to the project's server-side `service_role` JWT. Keep both in the API environment and store the key in `.env` locally or the deployment secret store. The API uploads completed extraction JSON to the private `agent-artifact` bucket and records its path, version link, exact SHA-256 and pending status in PostgreSQL. Existing artifacts saved before the Storage migration remain readable from their job records.

Apply schema.sql once using a migration account in PostgreSQL or Supabase. Grant regulatory_runtime to a dedicated login with a strong secret and use its TLS-verified DSN as DATABASE_URL. Keep the regulatory schema private. Set LLM_ENDPOINT to a trusted HTTPS chat-completions endpoint, LLM_MODEL and LLM_KEY through the deployment secret store. Run docker compose up --build. Terminate HTTPS at an authenticated, rate-limited ingress with a 16 MiB request cap and restricted network egress.

POST /v1/jobs/url accepts JSON with regulator (RBI or SEBI), source_url (direct official PDF) and optional expected_sha256. POST /v1/jobs/upload accepts application/pdf bytes with the same fields in the query string. Both endpoints run synchronously and return job_id, status and result. GET /v1/jobs/{job_id} returns the stored console outcome. Only completed results contain obligations. Deadlines remain in the source quotation. A potential change is a suggestion for human analysis.

Run python -m pytest after installing requirements.txt and pytest. Operational qualification requires a full container run, real official fixtures and a regulatory subject-matter review of extraction quality. Interrupted synchronous runs can remain in processing. Each conversion runs in a time-limited subprocess. Deploy behind a request deadline and supervise resource usage.

## Test console

The local console uses the `local-console` identity. Bind the server to `127.0.0.1` and disable proxy headers for this mode. Select RBI or SEBI, enter the direct official PDF URL, and optionally attach an identical PDF. The console shows job status, obligations, citations, and the raw payload. Use the job ID to retrieve a stored result.

To preview the console in PowerShell from the repository root, run:

```powershell
.\.venv\Scripts\python.exe -m uvicorn agent.service:app --env-file .env --host 127.0.0.1 --port 8000 --no-proxy-headers
```

The job API currently allows unauthenticated access. Keep it on loopback or behind an authenticated ingress. Live submissions require ClamAV, a parser, PostgreSQL, and the configured model endpoint.

The agent uses pdfplumber to extract embedded text and page coordinates. Local runs use a time-limited subprocess. Compose runs the same parser in a network-isolated container. Image-only pages require OCR and stop the job for review. Set `CLAMAV_HOST=127.0.0.1` when ClamAV runs on the same machine.

## Compliance Mapping Agent handoff

Migration 005 provisions the private `cma-handoffs` bucket. A completed audit upload triggers deterministic projection. Missing structured regulatory fields are null. The handoff contains the audit checksum and job ID. The event contains the SHA-256 of the exact handoff bytes. Validation checks the extraction checksum, obligation identities, citation document hashes and exact quote offsets. Human review is a separate step.

After a human approves a particular version, a trusted reviewer can bind its artifact ID to the intended CMA Supabase Auth user. Use bound parameters with the following SQL.

```sql
INSERT INTO regulatory.cma_approvals(artifact_id, recipient)
VALUES ($1, $2) ON CONFLICT DO NOTHING;
```

CMA uses its own authenticated user token. Poll the `cma_ready_events` RPC, download the indicated bucket and object path with that token, and verify the handoff SHA-256 before consuming it. Commit the event ID as a unique key in the same transaction as the mapping result. Then call `cma_ack_event` with the event ID. An unacknowledged event can be delivered again. The acknowledgement is safe to repeat. Deleting the approval revokes future reads through this policy.

To retry failed projections or backfill existing completed artifacts, run the following from the project root. It reuses the saved extraction and returns a nonzero exit code if a pending handoff fails.

```powershell
.\.venv\Scripts\python.exe -m agents.RIA_agent.artifact_storage
```

## Approval-gated orchestrator

Apply migration 006 after the CMA handoff schema. Grant the regulatory_orchestrator group role to a dedicated database login and configure its connection in ORCHESTRATOR_DATABASE_URL. Start the orchestrator with the following command.

    python -m uvicorn orchestrator:app --host 127.0.0.1 --port 8002 --env-file .env

Configure RIA_URL, ORCHESTRATOR_TOKEN, ORCHESTRATOR_REVIEW_TOKEN, CMA_AUTH_USER_ID, CMA_A2A_URL and CMA_A2A_TOKEN. Use separate intake and reviewer tokens. Submit to POST /workflows?regulator=RBI&source_url=... with an optional raw PDF body. The RIA request runs synchronously. Inspect GET /workflows/{id} for the RIA job ID and handoff checksum. Use the unified workflow frontend on port 8002 for human review. Submit the decision to POST /workflows/{id}/review as {"approved":true,"sha256":"<reviewed checksum>"} using the reviewer token. The approved workflow stays available for POST /workflows/{id}/dispatch if the CMA call fails. POST /workflows/{id}/refresh fetches the current A2A task.

Configure CMA to receive A2A 0.3 JSON-RPC message/send and tasks/get. CMA should deduplicate repeated messageId values, use its own Supabase Auth session to fetch the private handoff, and check its SHA-256 before mapping. Use orchestrator dispatch as the trigger for work. Keep the legacy cma_ready_events poller idle for this integration.

## Compliance Mapping Agent v1

Run the CMA separately from RIA and the orchestrator.

    python -m uvicorn agents.cma_agent:app --host 127.0.0.1 --port 8003 --env-file .env

Set CMA_A2A_URL on the orchestrator to http://127.0.0.1:8003/ and configure the same CMA_A2A_TOKEN on both services. Configure SUPABASE_URL, CMA_SUPABASE_PUBLISHABLE_KEY, CMA_AUTH_EMAIL, CMA_AUTH_PASSWORD, CMA_AUTH_USER_ID, CMA_LLM_ENDPOINT, CMA_LLM_KEY, CMA_LLM_MODEL, and CMA_TASK_DB on CMA. Set `CMA_LLM_PROVIDER=ollama` to use the local Ollama server on port 11434 with `CMA_OLLAMA_MODEL=qwen3.5:2b`. Set `CMA_LLM_PROVIDER=api` to use the existing endpoint, model and key. Set `CMA_CLASSIFICATION_WORKERS` to override the default (2 for Ollama, 1 for hosted APIs). Set `OLLAMA_NUM_PARALLEL=2` in the Ollama server environment and restart Ollama to allow two simultaneous requests (PowerShell: `$env:OLLAMA_NUM_PARALLEL='2'; ollama serve`). Run CMA with one Uvicorn process per checkpoint database. CMA_TASK_DB is a writable SQLite file kept across restarts. Give CMA a dedicated Supabase Auth identity with approval-scoped reads via migration 006. The CMA service uses only its user session for handoff downloads. Keep RIA and orchestration secrets in their respective service environments.

CMA retrieves versioned clauses and linked rules from the independent synthetic bank repository. Set CMA_BANK_ID to meridian-demo and configure BANK_PROJECT_REF, BANK_DATABASE_URL and the BANK_EMBEDDING settings using the bank repository setup. Use the dedicated read-only bank login. Seed embeddings before verifying hybrid retrieval. A mapping call returns a completed A2A task with one evidence-backed coverage result per obligation. The request performs mapping synchronously. Completed task IDs can be queried through tasks/get and duplicate message IDs return the saved task.

The unified local frontend lives in the frontend directory and is served by the orchestrator. Set ORCHESTRATOR_LOCAL_CONSOLE=1 and bind the orchestrator to loopback. Open http://127.0.0.1:8002/ to submit, review and approve RIA obligations and read CMA results on one page.

Build the independent React frontend with npm --prefix frontend ci and npm --prefix frontend run build. The orchestrator serves frontend/dist on port 8002 in local-console mode. npm --prefix frontend run dev enables Vite on 127.0.0.1:5173 with an orchestrator-only API proxy. Workflow SSE replay and local CMA reviews use the ignored .venv/workflow-events.sqlite file, or the same WORKFLOW_EVENT_DB path configured for all three services. Existing agent database migrations are not required for this UI.

## LLM gateway (LiteLLM, optional)

All three agents send OpenAI-style chat completions, so a LiteLLM proxy can sit in front of every model call without code changes. Provider keys then live only in the gateway, and model choices live in `gateway/litellm_config.yaml`. The gateway is opt-in: with the endpoints below unset, the agents call OpenRouter directly as before.

Install it in its own virtual environment, kept apart from the agents' pinned dependencies. Run these commands from the repository root.

```
uv venv gateway/.venv --python 3.12
uv pip install --python gateway/.venv/Scripts/python.exe -r gateway/requirements.txt
```

Put `LITELLM_MASTER_KEY` (a long random key) and `OPENROUTER_RIA_KEY`, `OPENROUTER_CMA_KEY` and `OPENROUTER_REA_KEY` in `.env`, then start the gateway. The launcher passes the gateway only those four settings, never `DATABASE_URL`.

```
gateway/.venv/Scripts/python gateway/start_local.py --port 4000
```

With Docker, use `docker compose --profile gateway up --build` and the `llm-gateway` service name instead of `127.0.0.1`.

To route the agents through it, set these in `.env` and restart the agents:

| Setting | Value |
|---|---|
| `LLM_ENDPOINT`, `CMA_LLM_ENDPOINT`, `REA_LLM_ENDPOINT` | `http://127.0.0.1:4000/v1/chat/completions` |
| `LLM_KEY`, `CMA_LLM_KEY`, `REA_LLM_KEY` | the gateway master key |
| `LLM_MODEL` | unchanged (`nvidia/nemotron-3.5-super-vl:free`, matching the tokenizer) |
| `CMA_LLM_MODEL` | `cma-mapper` |
| `REA_LLM_MODEL` | `rea-engineer` |
| `LLM_API_STYLE`, `CMA_LLM_API_STYLE` | `openrouter` while the gateway fronts OpenRouter |

`*_API_STYLE` selects the request field names. `openrouter` sends OpenRouter's own fields (`max_tokens`, `reasoning`, `provider`), which LiteLLM passes through unchanged, so requests match direct mode. `openai` sends `max_completion_tokens` and `reasoning_effort` for providers that LiteLLM translates. When unset, the style is detected from the endpoint host.

Related settings:
- `CMA_LLM_REASONING` sets CMA's reasoning effort.
- `CMA_RATE_LIMIT_FALLBACK=ollama|none` controls the local fallback after a 429.
- `CMA_OLLAMA_ENDPOINT` overrides the local Ollama URL.

The gateway runs with retries off and parameter dropping off. Agents keep their own retry logic, and a provider that cannot honour `json_schema` or `reasoning` fails the request instead of silently weakening it.

To roll back, restore the direct OpenRouter endpoints, models and keys in `.env` and restart the agents.
