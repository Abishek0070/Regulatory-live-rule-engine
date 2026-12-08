# Independent synthetic bank repository

Use a dedicated Supabase project. Keep the bank environment values outside the agent environment and load them into your shell or secret manager. All three DSNs must use the direct db.<BANK_PROJECT_REF>.supabase.co endpoint, a port, explicit database credentials and sslmode=verify-full with the project's CA. Direct Supabase endpoints may require IPv6. The commands reject the known RIA project and databases containing the regulatory schema. A database marker binds later connections to the selected project.

Install requirements from bank_repository/requirements.txt in a separate Python environment. Once remote provisioning is approved, run these commands from the repository root.

    python -m bank_repository migrate
    python -m bank_repository generate bank_repository/demo.json synthetic-bank.json
    python -m bank_repository ingest synthetic-bank.json

Run migrate with the dedicated project database administrator. Have that administrator create two dedicated logins and grant synthetic_bank_reader to the runtime login and synthetic_bank_ingestor to the ingestion login. Do not add either schema to the exposed Data API schemas. Set only the runtime DSN in retrieval processes. Keep evaluation reports and generated JSON containing expected outcomes out of the retrieval service.

The generate command validates the configured dataset and produces deterministic structured records with stable IDs. Add --llm-draft to draft clause prose using the configured OpenAI-compatible chat endpoint. Review the draft against the source configuration before ingesting it. Each input clause is one retrieval unit, with references preserved separately. Create a new policy or rule version when changing published content. Use a new BANK_EMBEDDING_ID when changing provider, model or vector dimension. The embedding endpoint is an OpenAI-compatible embeddings endpoint. Retrieval uses an exact vector scan for the small demo corpus and a GIN full-text index. Set the cosine cutoff appropriate to the configured provider.

Use agents.cma_agent.retrieval for get_bank_profile, get_banking_systems, get_clause, get_linked_rules and search_policies. Search takes a typed Search value with bank_id, query, as_of, and optional kind and system_id filters. Results include clause evidence and parent, child and cross-reference context. Linked rules return validated predicates. Evaluate a predicate against a facts dictionary with definition.evaluate(facts); missing facts return None.

Run unit tests using python -m unittest discover -s bank_repository/tests. A live smoke test requires the separate project and approved migration/seed credentials.

For a read-only smoke test after approved provisioning and seeding, set BANK_RUN_INTEGRATION=1 and run python -m pytest tests/test_cma_retrieval_live.py using the dedicated runtime DSN and embedding configuration. It exercises hybrid search, effective versions, linked rules and evaluation-schema isolation.

CMA can use BAAI/bge-small-en-v1.5 by installing fastembed==0.9.1 in its environment and setting BANK_EMBEDDING_ID=local-bge-small-en-v1.5. Use that same ID when indexing clauses. The model runs locally. Hybrid search ranks clauses with BM25 keyword scoring and pgvector cosine similarity, then combines ranks using reciprocal rank fusion.

CMA reuses read-only bank connections for the lifetime of its service. Set BANK_POOL_MIN_SIZE and BANK_POOL_MAX_SIZE to tune the per-process pool, which defaults to one warm connection and four maximum. The CMA DB connection timing measures acquisition, including any wait for a pooled connection. Migration and ingestion use their dedicated connections.
