# Provisional RIA provenance assertion for CMA

RIA owns regulatory source verification. CMA uses a task-bound assertion delivered inside the authenticated, encrypted Orchestrator message. CMA validates the RIA schema, tenant, workflow, original obligation IDs and assertion binding. It retains the regulator, source URL, citations and claimed hashes. It does not fetch or independently verify the original regulatory PDF.

This body field is **provisional** until the team agrees on the Orchestrator/RIA contract:

```json
{
  "upstream_provenance": {
    "mode": "RIA_VERIFIED",
    "source_agent": "RIA",
    "ria_artifact_sha256": "<SHA-256 of canonical RIA artifact JSON>",
    "verification_status": "VERIFIED",
    "ria_job_id": "<RIA job ID>"
  }
}
```

The assertion is part of the signed Orchestrator body, not an untrusted field in an uploaded RIA file. CMA checks the digest and job ID against the exact adapted RIA artifact. A missing, malformed or mismatched assertion blocks automated classification and enters HUMAN_REVIEW. The Orchestrator is responsible for verifying the upstream RIA result before asserting `RIA_VERIFIED`. CMA does not claim to have validated the PDF itself.

In loopback demo mode, the authorized console creates a separate server-side assertion with `mode=LOCAL_DEMO`, `source_agent=LOCAL_UPLOAD` and `verification_status=NOT_ASSERTED`. The browser cannot choose tenant identity or promote a local upload to `RIA_VERIFIED`. Development coverage is separately gated by `CMA_DEVELOPMENT_EVIDENCE=1`; it is not authoritative bank evidence.

The generic CMA_RESULT remains `2.0-provisional`. Both RIA schema 1.0 and 3.0 are accepted. The version 1 transaction result contract is unchanged. Owner approval remains PENDING and any REA handoff must pass through the Orchestrator.
