INSERT INTO storage.buckets(id,name,public,allowed_mime_types)
VALUES ('cma-handoffs','cma-handoffs',false,ARRAY['application/json']);

CREATE TABLE regulatory.cma_ready (
    artifact_id uuid PRIMARY KEY REFERENCES regulatory.artifact_objects(artifact_id),
    job_id uuid UNIQUE NOT NULL REFERENCES regulatory.jobs(id),
    bucket text NOT NULL CHECK (bucket='cma-handoffs'),
    object_path text UNIQUE NOT NULL,
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    schema_version text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE regulatory.artifact_versions ADD UNIQUE (id,job_id);
ALTER TABLE regulatory.cma_ready ADD FOREIGN KEY (artifact_id,job_id)
    REFERENCES regulatory.artifact_versions(id,job_id);

-- A trusted reviewer grants a specific Auth identity access to an immutable version.
CREATE TABLE regulatory.cma_approvals (
    artifact_id uuid REFERENCES regulatory.cma_ready(artifact_id),
    recipient uuid REFERENCES auth.users(id),
    approved_at timestamptz NOT NULL DEFAULT now(),
    processed_at timestamptz,
    PRIMARY KEY(recipient,artifact_id)
);
REVOKE ALL ON regulatory.cma_ready,regulatory.cma_approvals FROM PUBLIC,anon,authenticated;
GRANT SELECT,INSERT ON regulatory.cma_ready TO regulatory_runtime;

CREATE FUNCTION regulatory.can_read_cma(path text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
    SELECT EXISTS (SELECT FROM regulatory.cma_approvals a
        JOIN regulatory.cma_ready e USING(artifact_id)
        WHERE a.recipient=(select auth.uid()) AND e.object_path=path)
$$;
REVOKE ALL ON FUNCTION regulatory.can_read_cma(text) FROM PUBLIC,anon;
GRANT EXECUTE ON FUNCTION regulatory.can_read_cma(text) TO authenticated;
CREATE POLICY cma_read_approved ON storage.objects FOR SELECT TO authenticated
    USING (bucket_id='cma-handoffs' AND regulatory.can_read_cma(name));

CREATE FUNCTION public.cma_ready_events() RETURNS TABLE (
    event_id uuid, event_type text, job_id uuid, schema_version text,
    bucket text, object_path text, sha256 text
) LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
    SELECT e.artifact_id,'artifact.ready'::text,e.job_id,e.schema_version,e.bucket,e.object_path,e.sha256
    FROM regulatory.cma_ready e JOIN regulatory.cma_approvals a USING(artifact_id)
    WHERE a.recipient=(select auth.uid()) AND a.processed_at IS NULL ORDER BY e.created_at,e.artifact_id
$$;
CREATE FUNCTION public.cma_ack_event(event_id uuid) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path='' AS $$
    UPDATE regulatory.cma_approvals SET processed_at=now()
    WHERE recipient=(select auth.uid()) AND artifact_id=event_id AND processed_at IS NULL
$$;
REVOKE ALL ON FUNCTION public.cma_ready_events(),public.cma_ack_event(uuid) FROM PUBLIC,anon;
GRANT EXECUTE ON FUNCTION public.cma_ready_events(),public.cma_ack_event(uuid) TO authenticated;
