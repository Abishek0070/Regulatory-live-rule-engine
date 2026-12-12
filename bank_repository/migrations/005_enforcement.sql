-- PRISM P6, bank migration 005: the Demo Bank's regulatory enforcement records (additive).
-- Requires 004. Creates tables only; changes no existing object, row or grant. Local development only
-- until Abhishek's separate review of the bank project; never applied to Supabase by PRISM tests.
--   psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/migrations/005_enforcement.sql
--
-- * account_openings: each account's balance when the bank started recording ledger postings, so
--   reconciliation can prove balance = opening + sum(ledger) for every account.
-- * operation_requests: one row per (operation, request key): the idempotency fingerprint of the
--   customer's instruction, the subject (payment) and the latest status. HELD is the only state a
--   retry re-evaluates; SETTLED, REJECTED_REGULATORY and DECLINED are final for the request key.
-- * regulatory_decisions: every decision of the Central Regulatory Enforcement Layer, one row per
--   attempt, written in the same transaction as any posting (append-only for the bank runtime).
-- * regulatory_alerts: one row per (decision request, rule, version, action index), so a retry never
--   raises an alert twice (append-only).
-- * enforcement_state: the instance's verified signed package and counters, so a restart can neither
--   reset nor extend its offline grace.
-- * engine_test_reports: bank execution evidence for a control's baseline on both engines; its hash
--   is what bank_assurance.control_implementations.bank_test_report_sha256 refers to.
-- None of these columns is granted to synthetic_bank_reader, so REA and CMA discovery never lists them.

DO $guard$ BEGIN
  IF to_regclass('bank_assurance.control_implementations') IS NULL THEN
    RAISE EXCEPTION 'bank migration 005 requires 004';
  END IF;
  IF to_regclass('bank.regulatory_decisions') IS NOT NULL THEN
    RAISE EXCEPTION 'bank migration 005 is already applied';
  END IF;
END $guard$;

CREATE TABLE bank.account_openings (
  bank_id text NOT NULL,
  account_id text NOT NULL,
  opening_paise bigint NOT NULL CHECK (opening_paise >= 0),
  recorded_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (bank_id, account_id),
  FOREIGN KEY (bank_id, account_id) REFERENCES bank.accounts
);

CREATE TABLE bank.operation_requests (
  bank_id text NOT NULL,
  operation text NOT NULL CHECK (operation ~ '^[a-z]+\.[a-z_]+$'),
  request_key text NOT NULL CHECK (request_key ~ '^[A-Za-z0-9_-]{16,100}$'),
  fingerprint text NOT NULL CHECK (fingerprint ~ '^[0-9a-f]{64}$'),
  subject_id text NOT NULL,
  status text NOT NULL CHECK (status IN ('HELD','SETTLED','REJECTED_REGULATORY','DECLINED')),
  attempts integer NOT NULL CHECK (attempts >= 1),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (bank_id, operation, request_key),
  UNIQUE (bank_id, operation, subject_id)
);

CREATE TABLE bank.regulatory_decisions (
  bank_id text NOT NULL,
  operation text NOT NULL,
  request_key text NOT NULL,
  attempt integer NOT NULL CHECK (attempt >= 1),
  subject_id text NOT NULL,
  decided_at timestamptz NOT NULL,
  outcome text NOT NULL CHECK (outcome IN ('ALLOW','ALERT','BLOCK','HOLD')),
  enforced text NOT NULL CHECK (enforced IN ('BASELINE','PREVIOUS','CANDIDATE','HOLD')),
  engine text,
  release_id text,
  generation integer,
  hold_level text CHECK (hold_level IN ('OPERATION','OPERATION_TYPE','RELEASE','INSTANCE')),
  reason text NOT NULL,
  decision jsonb NOT NULL,
  PRIMARY KEY (bank_id, operation, request_key, attempt),
  FOREIGN KEY (bank_id, operation, request_key) REFERENCES bank.operation_requests,
  CHECK ((outcome = 'HOLD') = (hold_level IS NOT NULL))
);

CREATE TABLE bank.regulatory_alerts (
  bank_id text NOT NULL,
  operation text NOT NULL,
  request_key text NOT NULL,
  rule_id text NOT NULL,
  rule_version integer NOT NULL CHECK (rule_version >= 1),
  action_index integer NOT NULL CHECK (action_index >= 0),
  attempt integer NOT NULL,
  action_type text NOT NULL CHECK (action_type IN ('ALERT','GENERATE_ALERT')),
  parameters jsonb NOT NULL,
  raised_at timestamptz NOT NULL,
  PRIMARY KEY (bank_id, operation, request_key, rule_id, rule_version, action_index),
  FOREIGN KEY (bank_id, operation, request_key, attempt) REFERENCES bank.regulatory_decisions
);

CREATE TABLE bank.enforcement_state (
  bank_id text NOT NULL REFERENCES bank.profiles,
  instance_id text NOT NULL CHECK (instance_id ~ '^[A-Za-z0-9._-]{1,100}$'),
  state jsonb NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (bank_id, instance_id)
);

CREATE TABLE bank.engine_test_reports (
  bank_id text NOT NULL REFERENCES bank.profiles,
  report_sha256 text NOT NULL CHECK (report_sha256 ~ '^[0-9a-f]{64}$'),
  rule_id text NOT NULL,
  rule_version integer NOT NULL CHECK (rule_version >= 1),
  baseline_sha256 text NOT NULL CHECK (baseline_sha256 ~ '^[0-9a-f]{64}$'),
  passed boolean NOT NULL,
  report jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (bank_id, report_sha256)
);

REVOKE ALL ON bank.account_openings, bank.operation_requests, bank.regulatory_decisions, bank.regulatory_alerts,
  bank.enforcement_state, bank.engine_test_reports FROM PUBLIC, anon, authenticated;

-- Demo Bank runtime: decisions and alerts are append-only; a request's status and attempt count, and
-- the instance's enforcement state, are the only updatable columns.
GRANT SELECT, INSERT ON bank.account_openings, bank.operation_requests, bank.regulatory_decisions,
  bank.regulatory_alerts, bank.enforcement_state, bank.engine_test_reports TO synthetic_bank_operator;
GRANT UPDATE (status, attempts, updated_at) ON bank.operation_requests TO synthetic_bank_operator;
GRANT UPDATE (state, updated_at) ON bank.enforcement_state TO synthetic_bank_operator;

-- Registry maintenance reads the execution evidence it records as bank_test_report_sha256.
GRANT SELECT ON bank.engine_test_reports TO bank_controls_admin;
