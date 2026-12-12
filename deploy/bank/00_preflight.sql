-- Bank Supabase project: read-only preflight before bank migrations 002-008. Changes nothing.
--   psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -v bank_project_ref=<bank project ref> -f deploy/bank/00_preflight.sql
-- Stops with an error on the first unmet precondition. Prints NOTICE lines for the reviewer to read.

BEGIN READ ONLY;
SELECT set_config('prism.bank_project_ref', :'bank_project_ref', true);

DO $preflight$
DECLARE
  r record;
  teammate pg_roles%ROWTYPE;
BEGIN
  -- The right project: the bank has schema bank and its repository identity, and no PRISM regulatory schema.
  IF to_regnamespace('regulatory') IS NOT NULL THEN
    RAISE EXCEPTION 'schema regulatory exists: this looks like the PRISM project, not the bank';
  END IF;
  IF to_regclass('bank.repository_identity') IS NULL OR to_regclass('bank.rules') IS NULL THEN
    RAISE EXCEPTION 'bank migration 001 is not applied';
  END IF;
  IF NOT EXISTS (SELECT FROM bank.repository_identity WHERE project_ref = current_setting('prism.bank_project_ref')) THEN
    RAISE EXCEPTION 'bank.repository_identity does not name the expected bank project';
  END IF;
  IF current_setting('server_version_num')::int < 150000 THEN
    RAISE EXCEPTION 'PostgreSQL 15 or later is required for security_invoker views (found %)', current_setting('server_version');
  END IF;
  IF NOT EXISTS (SELECT FROM pg_timezone_names WHERE name = 'Asia/Kolkata') THEN
    RAISE EXCEPTION 'time-zone data for Asia/Kolkata is missing';
  END IF;

  -- 002-008 not yet applied. The bank has no business calendar today (confirmed): 002 creates it, empty.
  IF to_regclass('bank.business_calendar') IS NOT NULL OR to_regnamespace('bank_assurance') IS NOT NULL THEN
    RAISE EXCEPTION 'bank migration 002 or 004 is already applied';
  END IF;
  FOR r IN SELECT n FROM unnest(ARRAY['synthetic_bank_operator','bank_controls_admin','bank_assurance_reader',
                                      'synthetic_bank_seeder']) n WHERE EXISTS (SELECT FROM pg_roles WHERE rolname = n) LOOP
    RAISE EXCEPTION 'role % already exists; migrations 004/008 create it', r.n;
  END LOOP;

  -- Existing roles from 001, and the teammate login exactly as Abhishek described it.
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'synthetic_bank_reader')
     OR NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'synthetic_bank_ingestor') THEN
    RAISE EXCEPTION 'roles synthetic_bank_reader and synthetic_bank_ingestor (migration 001) are required';
  END IF;
  SELECT * INTO teammate FROM pg_roles WHERE rolname = 'demo_bank_teammate';
  IF NOT FOUND THEN
    RAISE EXCEPTION 'login demo_bank_teammate does not exist';
  END IF;
  IF teammate.rolsuper OR teammate.rolcreaterole OR teammate.rolcreatedb OR teammate.rolbypassrls OR teammate.rolreplication THEN
    RAISE EXCEPTION 'demo_bank_teammate has administrator attributes; it must stay a plain login';
  END IF;
  IF NOT pg_has_role('demo_bank_teammate', 'synthetic_bank_ingestor', 'USAGE') THEN
    RAISE EXCEPTION 'demo_bank_teammate does not inherit synthetic_bank_ingestor';
  END IF;
  FOR r IN SELECT g.rolname FROM pg_auth_members m JOIN pg_roles g ON g.oid = m.roleid
           WHERE m.member = teammate.oid AND g.rolname <> 'synthetic_bank_ingestor' LOOP
    RAISE NOTICE 'demo_bank_teammate is also a member of %: confirm this is intended', r.rolname;
  END LOOP;

  -- Client roles hold nothing in schema bank, and no default privileges would grant them new tables.
  FOR r IN SELECT c.relname FROM pg_class c WHERE c.relnamespace = 'bank'::regnamespace AND c.relkind IN ('r','v','m')
           AND EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon')
           AND (has_table_privilege('anon', c.oid, 'SELECT,INSERT,UPDATE,DELETE')
                OR has_table_privilege('authenticated', c.oid, 'SELECT,INSERT,UPDATE,DELETE')) LOOP
    RAISE EXCEPTION 'a client role (anon or authenticated) has a privilege on bank.%', r.relname;
  END LOOP;
  FOR r IN SELECT pg_get_userbyid(d.defaclrole) AS owner, d.defaclobjtype AS kind, d.defaclacl::text AS acl
           FROM pg_default_acl d WHERE d.defaclnamespace IN (0, 'bank'::regnamespace)
             AND d.defaclacl::text ~ '(anon|authenticated|service_role|synthetic_bank_reader|synthetic_bank_ingestor)=' LOOP
    RAISE EXCEPTION 'default privileges by % would grant new % objects (%); revoke them before 002', r.owner, r.kind, r.acl;
  END LOOP;

  -- For the reviewer: the nine existing controls as the library holds them (the export must match these rows).
  FOR r IN SELECT id, version, system_id, effective_from, effective_to FROM bank.rules ORDER BY id, version LOOP
    RAISE NOTICE 'library rule % v% system % effective % to %', r.id, r.version, r.system_id, r.effective_from,
      coalesce(r.effective_to::text, 'open');
  END LOOP;

  RAISE NOTICE 'Bank preflight passed: 001 present, 002-008 absent, demo_bank_teammate inherits synthetic_bank_ingestor';
END $preflight$;

ROLLBACK;
