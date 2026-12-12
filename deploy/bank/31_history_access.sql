-- Bank Supabase project, after bank migration 010: lets ARA's bank login read the sealed historical samples.
--   psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -v ara_bank_login=<ARA's bank login> -f deploy/bank/31_history_access.sql
-- ARA's login receives bank_history_reader only (no operational table, no samples table). The runtime, controls and
-- teammate logins must not hold it.
SELECT set_config('prism.ara_bank_login', :'ara_bank_login', true);
DO $members$
DECLARE r pg_roles%ROWTYPE;
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'bank_history_reader') THEN
    RAISE EXCEPTION 'apply bank migration 010 first';
  END IF;
  SELECT * INTO r FROM pg_roles WHERE rolname = current_setting('prism.ara_bank_login');
  IF NOT FOUND OR NOT r.rolcanlogin THEN RAISE EXCEPTION 'login % does not exist or cannot log in', r.rolname; END IF;
  IF r.rolsuper OR r.rolcreaterole OR r.rolcreatedb OR r.rolbypassrls OR r.rolreplication THEN
    RAISE EXCEPTION 'login % has administrator attributes', r.rolname;
  END IF;
  IF NOT pg_has_role(r.rolname, 'bank_assurance_reader', 'MEMBER')
     OR pg_has_role(r.rolname, 'synthetic_bank_operator', 'MEMBER')
     OR pg_has_role(r.rolname, 'bank_controls_admin', 'MEMBER') THEN
    RAISE EXCEPTION 'login % is not ARA''s bank login (assurance reader, no operator or registry role)', r.rolname;
  END IF;
  EXECUTE format('GRANT bank_history_reader TO %I', r.rolname);
END $members$;
