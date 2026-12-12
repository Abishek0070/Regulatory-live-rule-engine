-- Bank Supabase project: read-only checks after bank migrations 002-008 (and 30_memberships.sql, if applied).
-- Changes nothing.
--   psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -f deploy/bank/90_verify.sql
-- Stops with an error on the first failed check.

BEGIN READ ONLY;

DO $verify$
DECLARE
  t text;
  g text;
  ops text[] := ARRAY['customers','accounts','payments','ledger_entries','payment_reversals','card_disputes',
                      'grievances','liquidity_reviews','loan_facilities','loan_disbursements','loan_prepayments',
                      'loan_disclosures'];
  regulatory text[] := ARRAY['account_openings','operation_requests','regulatory_decisions','regulatory_alerts',
                             'enforcement_state','engine_test_reports','enforcement_journal','ledger_adjustments',
                             'adjustment_entries'];
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'synthetic_bank_seeder') THEN
    RAISE EXCEPTION 'bank migration 008 is not applied';
  END IF;

  -- CMA and REA runtime: column metadata of the 27 contracted fields only, never a row (D8).
  FOREACH t IN ARRAY ops || regulatory || ARRAY['card_dispute_sla','grievance_sla','liquidity_review_status',
      'loan_disclosure_status','payment_reversal_sla','prepayment_charge_check','business_calendar'] LOOP
    FOREACH g IN ARRAY ARRAY['synthetic_bank_reader','synthetic_bank_ingestor','bank_assurance_reader'] LOOP
      IF has_table_privilege(g, 'bank.' || t, 'SELECT,INSERT,UPDATE,DELETE') THEN
        RAISE EXCEPTION '% can access rows of bank.%', g, t;
      END IF;
    END LOOP;
  END LOOP;
  IF (SELECT count(*) FROM information_schema.column_privileges
      WHERE grantee = 'synthetic_bank_reader' AND table_schema = 'bank' AND privilege_type = 'REFERENCES')
     <> (SELECT count(*) FROM bank_assurance.field_contract) THEN
    RAISE EXCEPTION 'synthetic_bank_reader column grants differ from the field contract';
  END IF;

  -- Client roles: nothing in bank or bank_assurance.
  FOREACH g IN ARRAY ARRAY['anon','authenticated'] LOOP
    CONTINUE WHEN NOT EXISTS (SELECT FROM pg_roles WHERE rolname = g);
    IF has_schema_privilege(g, 'bank_assurance', 'USAGE') THEN
      RAISE EXCEPTION '% has USAGE on bank_assurance', g;
    END IF;
    FOREACH t IN ARRAY ops || regulatory LOOP
      IF has_table_privilege(g, 'bank.' || t, 'SELECT,INSERT,UPDATE,DELETE') THEN
        RAISE EXCEPTION '% has a privilege on bank.%', g, t;
      END IF;
    END LOOP;
  END LOOP;

  -- Demo Bank runtime (migration 008): writes only what the service executes; no DELETE anywhere.
  FOREACH t IN ARRAY ops || regulatory LOOP
    IF NOT has_table_privilege('synthetic_bank_operator', 'bank.' || t, 'SELECT') THEN
      RAISE EXCEPTION 'synthetic_bank_operator cannot read bank.%', t;
    END IF;
    IF has_table_privilege('synthetic_bank_operator', 'bank.' || t, 'DELETE,TRUNCATE')
       OR has_table_privilege('synthetic_bank_operator', 'bank.' || t, 'UPDATE') THEN
      RAISE EXCEPTION 'synthetic_bank_operator has table-wide UPDATE or DELETE on bank.%', t;
    END IF;
  END LOOP;
  FOREACH t IN ARRAY ARRAY['payment_reversals','card_disputes','grievances','liquidity_reviews','loan_facilities',
                           'loan_disbursements','loan_prepayments','loan_disclosures'] LOOP
    IF has_table_privilege('synthetic_bank_operator', 'bank.' || t, 'INSERT') THEN
      RAISE EXCEPTION 'synthetic_bank_operator can insert into bank.% (DATABASE_ONLY operation)', t;
    END IF;
  END LOOP;
  IF NOT (has_column_privilege('synthetic_bank_operator', 'bank.payments', 'status', 'UPDATE')
          AND has_column_privilege('synthetic_bank_operator', 'bank.payments', 'screening_result', 'UPDATE')
          AND has_column_privilege('synthetic_bank_operator', 'bank.accounts', 'balance_paise', 'UPDATE')
          AND has_column_privilege('synthetic_bank_operator', 'bank.accounts', 'frozen', 'UPDATE'))
     OR has_column_privilege('synthetic_bank_operator', 'bank.payments', 'amount_paise', 'UPDATE')
     OR has_column_privilege('synthetic_bank_operator', 'bank.ledger_entries', 'delta_paise', 'UPDATE')
     OR has_column_privilege('synthetic_bank_operator', 'bank.customers', 'kyc_status', 'UPDATE') THEN
    RAISE EXCEPTION 'synthetic_bank_operator column-level UPDATE differs from migration 008';
  END IF;

  -- Synthetic data loading (migration 008): insert only, operational tables only.
  FOREACH t IN ARRAY ops || ARRAY['business_calendar','loan_products'] LOOP
    IF NOT has_table_privilege('synthetic_bank_seeder', 'bank.' || t, 'INSERT')
       OR has_table_privilege('synthetic_bank_seeder', 'bank.' || t, 'UPDATE,DELETE,TRUNCATE') THEN
      RAISE EXCEPTION 'synthetic_bank_seeder privileges on bank.% differ from migration 008', t;
    END IF;
  END LOOP;
  FOREACH t IN ARRAY regulatory || ARRAY['rules','rule_clauses','clauses'] LOOP
    IF has_table_privilege('synthetic_bank_seeder', 'bank.' || t, 'INSERT,UPDATE,DELETE') THEN
      RAISE EXCEPTION 'synthetic_bank_seeder can write bank.%', t;
    END IF;
  END LOOP;
  IF has_schema_privilege('synthetic_bank_seeder', 'bank_assurance', 'USAGE') THEN
    RAISE EXCEPTION 'synthetic_bank_seeder has USAGE on bank_assurance';
  END IF;

  -- Registry: only bank_controls_admin writes it; nobody deletes.
  FOREACH g IN ARRAY ARRAY['synthetic_bank_operator','synthetic_bank_seeder','synthetic_bank_reader',
                           'synthetic_bank_ingestor','bank_assurance_reader'] LOOP
    IF has_table_privilege(g, 'bank_assurance.control_implementations', 'INSERT,UPDATE,DELETE') THEN
      RAISE EXCEPTION '% can write the implementation registry', g;
    END IF;
  END LOOP;
  IF has_table_privilege('bank_controls_admin', 'bank_assurance.control_implementations', 'DELETE') THEN
    RAISE EXCEPTION 'bank_controls_admin can delete registry rows';
  END IF;

  -- demo_bank_teammate: if 30_memberships.sql was applied, it seeds and ingests, nothing more.
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'demo_bank_teammate') THEN
    IF pg_has_role('demo_bank_teammate', 'synthetic_bank_operator', 'MEMBER')
       OR pg_has_role('demo_bank_teammate', 'bank_controls_admin', 'MEMBER')
       OR has_table_privilege('demo_bank_teammate', 'bank.payments', 'UPDATE,DELETE')
       OR has_table_privilege('demo_bank_teammate', 'bank.enforcement_state', 'SELECT,INSERT,UPDATE') THEN
      RAISE EXCEPTION 'demo_bank_teammate holds runtime or registry privileges';
    END IF;
  END IF;

  RAISE NOTICE 'Bank verification passed';
END $verify$;

ROLLBACK;
