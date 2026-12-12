-- PRISM P7, bank migration 007: labelled ledger adjustments for the Demo Bank's safe demo reset (additive).
-- Requires 006. Creates two tables; changes no existing object, row or grant. Local development only until
-- Abhishek's separate review of the bank project (with 005 and 006); never applied to Supabase by PRISM tests.
--   psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/migrations/007_ledger_adjustments.sql
--
-- bank.ledger_entries postings belong to payments, and every payment is decided by the bank's Central Regulatory
-- Enforcement Layer. A demo reset that restores fresh balances is not a payment: posting it as one would be a payment
-- without an enforcement decision (reported to ARA as a bypass). It is recorded here instead, as a labelled
-- adjustment whose entries balance to zero, so that reconciliation becomes
--   balance = opening + sum(payment postings) + sum(adjustment entries)
-- and nothing is ever deleted or edited (docs/demo-bank-state-recovery.md, section 5).
-- The bank runtime (synthetic_bank_operator) may only read and append. Not granted to synthetic_bank_reader, so REA
-- and CMA discovery never lists it.

DO $guard$ BEGIN
  IF to_regclass('bank.enforcement_journal') IS NULL THEN
    RAISE EXCEPTION 'bank migration 007 requires 006';
  END IF;
  IF to_regclass('bank.ledger_adjustments') IS NOT NULL THEN
    RAISE EXCEPTION 'bank migration 007 is already applied';
  END IF;
END $guard$;

CREATE TABLE bank.ledger_adjustments (
  bank_id text NOT NULL REFERENCES bank.profiles,
  adjustment_id text NOT NULL CHECK (adjustment_id ~ '^ADJ-[0-9A-F]{20}$'),
  kind text NOT NULL CHECK (kind IN ('DEMO_RESET')),
  label text NOT NULL CHECK (length(label) BETWEEN 1 AND 200),
  created_by text NOT NULL CHECK (length(created_by) BETWEEN 1 AND 100),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (bank_id, adjustment_id)
);

CREATE TABLE bank.adjustment_entries (
  bank_id text NOT NULL,
  entry_id bigint GENERATED ALWAYS AS IDENTITY,
  adjustment_id text NOT NULL,
  account_id text NOT NULL,
  delta_paise bigint NOT NULL CHECK (delta_paise <> 0),
  PRIMARY KEY (bank_id, entry_id),
  UNIQUE (bank_id, adjustment_id, account_id),
  FOREIGN KEY (bank_id, adjustment_id) REFERENCES bank.ledger_adjustments,
  FOREIGN KEY (bank_id, account_id) REFERENCES bank.accounts
);

REVOKE ALL ON bank.ledger_adjustments, bank.adjustment_entries FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON bank.ledger_adjustments, bank.adjustment_entries TO synthetic_bank_operator;
