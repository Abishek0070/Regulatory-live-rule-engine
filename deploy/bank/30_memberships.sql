-- Bank Supabase project, after bank migrations 002-008: role memberships for named logins. Least privilege.
-- FOR REVIEW. Each grant is a separate decision for Abhishek; nothing here gives a login administrator rights,
-- and synthetic_bank_reader (the CMA and REA runtime login) is not changed.
--   psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 \
--     -v runtime_login=<Demo Bank service login> -v controls_login=<registry maintainer login> \
--     -v ara_bank_login=<ARA's bank login> -f deploy/bank/30_memberships.sql
-- Every login must already exist, created by the project owner with its password set outside this file.
--
-- | Login               | Receives                                   | Why                                           |
-- |---------------------|--------------------------------------------|-----------------------------------------------|
-- | demo_bank_teammate  | synthetic_bank_seeder (it keeps ingestor)  | loads synthetic operational rows; no UPDATE    |
-- | runtime_login       | synthetic_bank_operator                    | the Demo Bank service (CREL, payments)        |
-- | controls_login      | bank_controls_admin                        | maintains the implementation registry         |
-- | ara_bank_login      | bank_assurance_reader, synthetic_bank_reader | reads the field contract and the library     |
-- The four must be different logins: the registry maintainer cannot run payments, the runtime cannot mark a
-- control IMPLEMENTED, and the teammate cannot do either.

SELECT set_config('prism.runtime_login', :'runtime_login', true);
SELECT set_config('prism.controls_login', :'controls_login', true);
SELECT set_config('prism.ara_bank_login', :'ara_bank_login', true);

DO $members$
DECLARE
  wanted text[][] := ARRAY[
    ARRAY['demo_bank_teammate', 'synthetic_bank_seeder'],
    ARRAY[current_setting('prism.runtime_login'), 'synthetic_bank_operator'],
    ARRAY[current_setting('prism.controls_login'), 'bank_controls_admin'],
    ARRAY[current_setting('prism.ara_bank_login'), 'bank_assurance_reader'],
    ARRAY[current_setting('prism.ara_bank_login'), 'synthetic_bank_reader']];
  logins text[] := ARRAY['demo_bank_teammate', current_setting('prism.runtime_login'),
                         current_setting('prism.controls_login'), current_setting('prism.ara_bank_login')];
  i int;
  r pg_roles%ROWTYPE;
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'synthetic_bank_seeder') THEN
    RAISE EXCEPTION 'apply bank migrations 002-008 first';
  END IF;
  IF (SELECT count(DISTINCT l) FROM unnest(logins) l) <> 4 THEN
    RAISE EXCEPTION 'the teammate, runtime, controls and ARA logins must be four different logins';
  END IF;
  FOREACH i IN ARRAY ARRAY[1,2,3,4] LOOP
    SELECT * INTO r FROM pg_roles WHERE rolname = logins[i];
    IF NOT FOUND OR NOT r.rolcanlogin THEN
      RAISE EXCEPTION 'login % does not exist or cannot log in', logins[i];
    END IF;
    IF r.rolsuper OR r.rolcreaterole OR r.rolcreatedb OR r.rolbypassrls OR r.rolreplication THEN
      RAISE EXCEPTION 'login % has administrator attributes', logins[i];
    END IF;
  END LOOP;
  IF pg_has_role(current_setting('prism.runtime_login'), 'synthetic_bank_reader', 'MEMBER')
     OR pg_has_role(current_setting('prism.runtime_login'), 'bank_controls_admin', 'MEMBER')
     OR pg_has_role(current_setting('prism.controls_login'), 'synthetic_bank_operator', 'MEMBER')
     OR pg_has_role('demo_bank_teammate', 'synthetic_bank_operator', 'MEMBER')
     OR pg_has_role('demo_bank_teammate', 'bank_controls_admin', 'MEMBER') THEN
    RAISE EXCEPTION 'a login already holds a role that this separation of duties forbids';
  END IF;

  FOR i IN 1 .. array_length(wanted, 1) LOOP
    EXECUTE format('GRANT %I TO %I', wanted[i][2], wanted[i][1]);
  END LOOP;
END $members$;
