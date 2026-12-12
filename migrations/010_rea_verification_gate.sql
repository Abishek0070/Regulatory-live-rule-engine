CREATE TABLE regulatory.rea_gate_decisions (
    workflow_id uuid NOT NULL REFERENCES regulatory.agent_runs(id),
    obligation_id uuid NOT NULL,
    cma_sha256 text NOT NULL CHECK (cma_sha256 ~ '^[a-f0-9]{64}$'),
    cma_tag text NOT NULL CHECK (cma_tag IN ('COVERED','PARTIAL')),
    strategy text NOT NULL,
    human_instruction text,
    reviewer_decision text NOT NULL CHECK (reviewer_decision IN ('CONTINUE','STOP')),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (workflow_id, obligation_id, cma_sha256),
    CHECK ((cma_tag='COVERED' AND strategy IN ('REFINE_EXISTING','STOP')) OR
           (cma_tag='PARTIAL' AND strategy IN ('GAP_ONLY','COMPLETE_RULE'))),
    CHECK ((strategy='STOP' AND reviewer_decision='STOP') OR
           (strategy<>'STOP' AND reviewer_decision='CONTINUE'))
);
REVOKE ALL ON regulatory.rea_gate_decisions FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON regulatory.rea_gate_decisions TO regulatory_orchestrator;
