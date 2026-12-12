-- PRISM P6 follow-up, bank migration 006: the Demo Bank's enforcement journal (additive).
-- Requires 005. Creates one table and one index; changes no existing object, row or grant. Local development
-- only until Abhishek's separate review of the bank project; never applied to Supabase by PRISM tests.
--   psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/migrations/006_enforcement_journal.sql
--
-- bank.enforcement_journal is the instance's append-only, hash-linked record of what its enforcement state
-- must account for, kept apart from the updatable bank.enforcement_state row:
--   ENROLLED             the explicit first-time enrollment (one per instance), verified against ARA's signed
--                        record of the instance when the bank pins an ARA key;
--   REFUSAL_RECORDED / REFUSAL_CLEARED          a verified signed ARA refusal, and the evidence that cleared it;
--   OBLIGATION_RECORDED / OBLIGATION_CLOSED     an outstanding obligation of a cancelled release, and its closure;
--   RECOVERY_REQUIRED / RECOVERED               lost or incomplete state, and the fresh signed ARA record
--                                               (bound to the bank's nonce) that accounted for it.
-- An enrolled instance whose state row is missing, or whose row does not hold every outstanding refusal and
-- obligation, holds every operation until it recovers from ARA's record; it never mistakes lost state for a
-- fresh installation. There is no backfill: an instance that has a state row but no ENROLLED entry is held and
-- must enroll explicitly against ARA's record.
-- The bank runtime (synthetic_bank_operator) may only read and append. Not granted to synthetic_bank_reader,
-- so REA and CMA discovery never lists it.

DO $guard$ BEGIN
  IF to_regclass('bank.enforcement_state') IS NULL THEN
    RAISE EXCEPTION 'bank migration 006 requires 005';
  END IF;
  IF to_regclass('bank.enforcement_journal') IS NOT NULL THEN
    RAISE EXCEPTION 'bank migration 006 is already applied';
  END IF;
END $guard$;

CREATE TABLE bank.enforcement_journal (
  bank_id text NOT NULL REFERENCES bank.profiles,
  instance_id text NOT NULL CHECK (instance_id ~ '^[A-Za-z0-9._-]{1,100}$'),
  seq integer NOT NULL CHECK (seq >= 1),
  kind text NOT NULL CHECK (kind IN ('ENROLLED', 'REFUSAL_RECORDED', 'REFUSAL_CLEARED', 'OBLIGATION_RECORDED',
                                     'OBLIGATION_CLOSED', 'RECOVERY_REQUIRED', 'RECOVERED')),
  ref text NOT NULL CHECK (length(ref) BETWEEN 1 AND 200),
  body jsonb NOT NULL,
  previous_hash text NOT NULL CHECK (previous_hash ~ '^[0-9a-f]{64}$'),
  entry_hash text NOT NULL CHECK (entry_hash ~ '^[0-9a-f]{64}$'),
  recorded_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (bank_id, instance_id, seq),
  UNIQUE (bank_id, instance_id, entry_hash)
);
CREATE UNIQUE INDEX enforcement_journal_one_enrollment ON bank.enforcement_journal (bank_id, instance_id)
  WHERE kind = 'ENROLLED';

REVOKE ALL ON bank.enforcement_journal FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON bank.enforcement_journal TO synthetic_bank_operator;
