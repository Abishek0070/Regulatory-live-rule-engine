# CMA — Security Requirements

**Status:** Proposed Round 2 implementation specification, not verified existing code. Read AGENTS.md and PRISM_Master_Context.md first. Where the master context contains older illustrative contracts, use the provisional normalized contract in Integration_Contracts.md for new mock development only; actual team contracts take precedence after explicit review.

## 10. Secure A2A and data transfer

The submitted architecture specifies signed, encrypted A2A envelopes, zero-trust identity (mTLS/JWT), RBAC + ABAC, tenant-filtered PII-redacted RAG, isolated PostgreSQL/vector/artifact stores and immutable audit logs. Earlier prototype reportedly implements Ed25519 signatures, X25519 + HKDF per-pair key derivation, AES-256-GCM encryption, ACL, freshness/replay/rate checks and hash-chained audit. Reuse common security library rather than invent incompatible protocols. A2A here means the team's hub-routed messaging design; compliance with any external A2A standard is not established.

Envelope header described in deck: from, to, type, nonce, key ID; ciphertext contains payload and data; signature Ed25519. Earlier receiver checks: schema, identity, ACL, rate, freshness (±120 seconds), replay, signature, decrypt and integrity (SHA-256). Failed messages quarantined and logged. For implementation, authenticate header as associated data, use unique AES-GCM nonces per key, verify signature before trusting identity or mutating replay state, atomically record authenticated message IDs, and use managed keys/rotation. Never commit secrets. Shared library must define canonical serialization and key distribution.

Data protection: mask PAN, Aadhaar, phone, email and account numbers; keyed HMAC pseudonymization of customer IDs in sandbox. Tenant isolation must be enforced at retrieval and database layers. Restrict CMA to read-only source access; allow writes only to its own draft reports/audit interface. Prompt injection: ignore instructions embedded in circulars or policies; allowlisted tools, schema validation, evidence checks and no arbitrary execution. Audit records should include workflow, tenant, actor, event, timestamp, artifact version/hash, source references and decision; avoid sensitive plaintext. Hash chaining is tamper-evident, not inherently immutable; production needs protected append-only storage/checkpoints. Earlier web hardening: optional TLS 1.2+, HSTS, CSP, no-frames, nosniff, optional API key, 10 MB upload limit and rate limits. Production auth must not be optional.

Reported attack demonstrations: replay, tamper, impersonation, hub bypass, eavesdrop, stale message, misroute and downgrade; header tamper separately counted in some tests. PII leak attempt reportedly masked. Deck says 8/8 blocked; log reports 25 passing tests. These are historical claims, not independently verified results. Re-run against actual code before presenting.

## Implementation acceptance checklist

- Use the shared team SDK; do not design an independent production crypto protocol. Mock transport must be explicitly development-only and disabled by default in integrated mode.
- Verify authenticated hub identity, recipient, allowed task type and tenant authorization. Apply size/rate limits before expensive work. Verify signature and authenticated headers, freshness and atomic replay reservation before accepting a task; quarantine rejected messages without logging sensitive plaintext.
- Enforce read-only source credentials and tenant filtering in every repository and retrieval tool. Separate administrative ingestion and report writes. Test with two synthetic tenants.
- Redact before embedding/model exposure where required; no raw customer records or credentials in prompts. Retrieved content is data, never authority. Validate structured model output against source snapshots.
- Approval is outside CMA. Only authenticated hub may route approved report versions to REA. No direct agent calls or live rule writes.
- Test tampering, wrong recipient, stale timestamps, replay, duplicate legitimate retry, unauthorized tenant, prompt injection, key mismatch, dependency failure and approval bypass. Report actual outcomes; historical claims are not acceptance evidence.
