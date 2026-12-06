# PRISM CMA — Repository Instructions

Team CtrlCV, Virtusa JATAYU Season 6 Round 2. Build Agent 2, Compliance Mapping Agent, for Regulatory Circular to Live Rule Engine.

Before coding, read docs/PRISM_Master_Context.md, docs/CMA_Technical_Specification.md, docs/Integration_Contracts.md, docs/Security_Requirements.md and docs/Development_Roadmap.md. The architecture PNG is illustrative. Inspect existing code and original references if supplied. The detailed contract is provisional and supersedes older illustrative JSON only for mock development. Actual agreed team contracts take precedence; flag conflicts rather than silently changing them.

CMA is read-only with respect to bank policies and live rules. All communication passes through the Orchestrator. No direct agent calls, live rule edits, deployment or self-approval. Use synthetic data. Combine hybrid RAG, LLM mapping and deterministic comparison; never infer compliance from similarity. Escalate insufficient evidence. Use shared security SDK when available; no plaintext production bypass or committed secrets.

First create docs/IMPLEMENTATION_PLAN.md with architecture, contract decisions, phase gates and unresolved dependencies. Wait for user approval before application implementation. Then build phase by phase, run tests and fix failures. Maintain docs/DEVELOPMENT_PROGRESS.md and docs/ARCHITECTURE_DECISIONS.md with actual results. Keep mocks separate, dependencies configurable and provide Windows PowerShell setup instructions. Do not claim real integration or production readiness until verified.
