DO $$
BEGIN
    IF EXISTS (SELECT FROM storage.objects WHERE bucket_id IN ('ria-artifacts','agent-audit'))
       OR EXISTS (SELECT FROM regulatory.artifact_objects WHERE bucket IN ('ria-artifacts','agent-audit'))
    THEN
        RAISE EXCEPTION 'Migrate existing audit objects and references before replacing the audit buckets';
    END IF;
END $$;

INSERT INTO storage.buckets (id,name,public,allowed_mime_types)
VALUES ('agent-artifact','agent-artifact',false,ARRAY['application/json']);

ALTER TABLE regulatory.artifact_objects DROP CONSTRAINT artifact_objects_bucket_check;
ALTER TABLE regulatory.artifact_objects ADD CONSTRAINT artifact_objects_bucket_check
CHECK (bucket = 'agent-artifact');

ALTER POLICY cma_insert_agent_audit ON storage.objects
WITH CHECK (bucket_id = 'agent-artifact' AND (storage.foldername(name))[1] = 'cma'
    AND (select auth.uid()) = 'bd44f286-b5ac-45c9-8983-166bc1f05653'::uuid);
ALTER POLICY cma_read_agent_audit ON storage.objects
USING (bucket_id = 'agent-artifact' AND (storage.foldername(name))[1] = 'cma'
    AND (select auth.uid()) = 'bd44f286-b5ac-45c9-8983-166bc1f05653'::uuid);
