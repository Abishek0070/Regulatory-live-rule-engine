INSERT INTO storage.buckets (id,name,public,allowed_mime_types)
VALUES ('agent-audit','agent-audit',false,ARRAY['application/json']);

ALTER TABLE regulatory.artifact_objects DROP CONSTRAINT artifact_objects_bucket_check;
ALTER TABLE regulatory.artifact_objects ADD CONSTRAINT artifact_objects_bucket_check
CHECK (bucket IN ('ria-artifacts','agent-audit'));

-- Re-deploy this scoped policy with the dedicated CMA Auth UUID in other projects.
CREATE POLICY cma_insert_agent_audit ON storage.objects FOR INSERT TO authenticated
WITH CHECK (bucket_id = 'agent-audit' AND (storage.foldername(name))[1] = 'cma'
    AND (select auth.uid()) = 'bd44f286-b5ac-45c9-8983-166bc1f05653'::uuid);
CREATE POLICY cma_read_agent_audit ON storage.objects FOR SELECT TO authenticated
USING (bucket_id = 'agent-audit' AND (storage.foldername(name))[1] = 'cma'
    AND (select auth.uid()) = 'bd44f286-b5ac-45c9-8983-166bc1f05653'::uuid);
