-- PRISM, bank migration 008: least-privilege operational access (privileges only; no table, row or column changes).
-- Requires 007. For the bank project's separate review (Abhishek), with 002-007; never applied to Supabase by PRISM.
--   psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/migrations/008_operational_access.sql
--
-- 1. Narrows synthetic_bank_operator (the Demo Bank runtime) to what it executes. Migration 004 granted
--    SELECT, INSERT, UPDATE on twelve operational tables. The runtime (demo_bank/service.py) only:
--      * opens customers and accounts, and records payments and their ledger postings (INSERT);
--      * sets a payment's screening_result and status, and an account's balance_paise and frozen flag (UPDATE);
--      * reads every operational table and view for decisions and shadow history (SELECT).
--    So INSERT and UPDATE on the eight tables behind DATABASE_ONLY operations (disputes, grievances, liquidity,
--    loans, reversals) are revoked, and UPDATE becomes column-level. bank.ledger_entries becomes insert-only.
--    When an enforcement point becomes ACTIVE (docs/demo-bank-enforcement-scope.md), its writes are granted then,
--    in a reviewed migration.
-- 2. Adds synthetic_bank_seeder (NOLOGIN) for loading synthetic operational rows: SELECT and INSERT on the
--    operational tables, the business calendar and loan products. No UPDATE, no DELETE, nothing on the control
--    library, bank_assurance or the enforcement and journal tables. Membership is granted separately and only after
--    review (bank_repository/deploy/30_memberships.sql), so this migration grants no role to any login.
-- No grant to synthetic_bank_reader, synthetic_bank_ingestor or bank_controls_admin changes.

DO $guard$ BEGIN
  IF to_regclass('bank.ledger_adjustments') IS NULL THEN
    RAISE EXCEPTION 'bank migration 008 requires 007';
  END IF;
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'synthetic_bank_seeder') THEN
    RAISE EXCEPTION 'bank migration 008 is already applied (role synthetic_bank_seeder exists)';
  END IF;
END $guard$;

-- 1. Demo Bank runtime
REVOKE INSERT, UPDATE ON bank.payment_reversals, bank.card_disputes, bank.grievances, bank.liquidity_reviews,
  bank.loan_facilities, bank.loan_disbursements, bank.loan_prepayments, bank.loan_disclosures FROM synthetic_bank_operator;
REVOKE UPDATE ON bank.customers, bank.accounts, bank.payments, bank.ledger_entries FROM synthetic_bank_operator;
GRANT UPDATE (screening_result, status) ON bank.payments TO synthetic_bank_operator;
GRANT UPDATE (balance_paise, frozen) ON bank.accounts TO synthetic_bank_operator;

-- 2. Synthetic data loading
CREATE ROLE synthetic_bank_seeder NOLOGIN;
GRANT USAGE ON SCHEMA bank TO synthetic_bank_seeder;
GRANT SELECT, INSERT ON bank.business_calendar, bank.loan_products, bank.customers, bank.accounts, bank.payments,
  bank.ledger_entries, bank.payment_reversals, bank.card_disputes, bank.grievances, bank.liquidity_reviews,
  bank.loan_facilities, bank.loan_disbursements, bank.loan_prepayments, bank.loan_disclosures TO synthetic_bank_seeder;
