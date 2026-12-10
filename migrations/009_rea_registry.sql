CREATE TABLE regulatory.rea_candidates (
    workflow_id uuid NOT NULL REFERENCES regulatory.agent_runs(id),
    obligation_id uuid NOT NULL,
    rule_id uuid NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    prism jsonb NOT NULL,
    textual_dsl text NOT NULL,
    evidence jsonb NOT NULL,
    sha256 text NOT NULL,
    status text NOT NULL CHECK (status = 'TESTED_DRAFT'),
    PRIMARY KEY (rule_id, version),
    UNIQUE (workflow_id, obligation_id)
);
CREATE TABLE regulatory.rea_executions (
    workflow_id uuid PRIMARY KEY REFERENCES regulatory.agent_runs(id),
    input_sha256 text NOT NULL,
    artifacts jsonb NOT NULL
);
REVOKE ALL ON regulatory.rea_candidates, regulatory.rea_executions FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON regulatory.rea_candidates, regulatory.rea_executions TO regulatory_orchestrator;
INSERT INTO storage.buckets(id,name,public) VALUES ('ara-handoff','ara-handoff',false)
ON CONFLICT(id) DO NOTHING;
