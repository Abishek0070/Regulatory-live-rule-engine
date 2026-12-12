CREATE TABLE regulatory.rea_draft_lifecycle (
    workflow_id uuid NOT NULL REFERENCES regulatory.agent_runs(id),
    obligation_id uuid NOT NULL,
    input_sha256 text NOT NULL,
    revision integer NOT NULL DEFAULT 1 CHECK (revision > 0),
    status text NOT NULL CHECK (status IN ('ENGINEERING','AWAITING_HUMAN_REVIEW','HUMAN_APPROVED_DRAFT','REVIEW_REQUIRED','STOPPED','GATE_REQUIRED','TECHNICAL_FAILURE')),
    package jsonb NOT NULL,
    CHECK (status NOT IN ('AWAITING_HUMAN_REVIEW','HUMAN_APPROVED_DRAFT') OR
           COALESCE((package #>> '{rule,rule,configuration,enabled}' = 'false'
            AND package #>> '{report,metrics,accepted}' = 'true'
            AND package #>> '{report,backtesting,accepted}' = 'true'), false)),
    PRIMARY KEY(workflow_id, obligation_id)
);
REVOKE ALL ON regulatory.rea_draft_lifecycle FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON regulatory.rea_draft_lifecycle TO regulatory_orchestrator;
