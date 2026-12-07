CREATE TABLE IF NOT EXISTS regulatory.cma_approvals (
    artifact_id uuid REFERENCES regulatory.cma_ready(artifact_id),
    recipient uuid REFERENCES auth.users(id),
    approved_at timestamptz NOT NULL DEFAULT now(),
    processed_at timestamptz,
    PRIMARY KEY(recipient,artifact_id)
);
ALTER TABLE regulatory.cma_approvals ADD COLUMN artifact_sha256 text;
REVOKE ALL ON regulatory.cma_approvals FROM PUBLIC,anon,authenticated;

CREATE OR REPLACE FUNCTION regulatory.can_read_cma(path text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
    SELECT EXISTS (SELECT FROM regulatory.cma_approvals a
        JOIN regulatory.cma_ready e USING(artifact_id)
        WHERE a.recipient=(select auth.uid()) AND e.object_path=path
          AND a.artifact_sha256=e.sha256)
$$;
REVOKE ALL ON FUNCTION regulatory.can_read_cma(text) FROM PUBLIC,anon;
GRANT EXECUTE ON FUNCTION regulatory.can_read_cma(text) TO authenticated;
DROP POLICY IF EXISTS cma_read_approved ON storage.objects;
CREATE POLICY cma_read_approved ON storage.objects FOR SELECT TO authenticated
    USING (bucket_id='cma-handoffs' AND regulatory.can_read_cma(name));

CREATE OR REPLACE FUNCTION public.cma_ready_events() RETURNS TABLE (
    event_id uuid, event_type text, job_id uuid, schema_version text,
    bucket text, object_path text, sha256 text
) LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
    SELECT e.artifact_id,'artifact.ready'::text,e.job_id,e.schema_version,e.bucket,e.object_path,e.sha256
    FROM regulatory.cma_ready e JOIN regulatory.cma_approvals a USING(artifact_id)
    WHERE a.recipient=(select auth.uid()) AND a.processed_at IS NULL AND a.artifact_sha256=e.sha256
    ORDER BY e.created_at,e.artifact_id
$$;
REVOKE ALL ON FUNCTION public.cma_ready_events() FROM PUBLIC,anon;
GRANT EXECUTE ON FUNCTION public.cma_ready_events() TO authenticated;

CREATE TABLE regulatory.agent_runs (
    id uuid PRIMARY KEY,
    state text NOT NULL,
    job_id uuid REFERENCES regulatory.jobs(id),
    ria_status text,
    artifact_id uuid REFERENCES regulatory.cma_ready(artifact_id),
    handoff_sha256 text,
    cma_result jsonb
);
CREATE ROLE regulatory_orchestrator NOLOGIN;
GRANT USAGE ON SCHEMA regulatory TO regulatory_orchestrator;
GRANT SELECT,INSERT,UPDATE ON regulatory.agent_runs TO regulatory_orchestrator;
GRANT SELECT ON regulatory.cma_ready TO regulatory_orchestrator;
GRANT SELECT,INSERT,UPDATE ON regulatory.cma_approvals TO regulatory_orchestrator;
