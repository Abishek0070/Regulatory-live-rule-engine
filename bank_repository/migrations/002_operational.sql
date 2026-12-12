-- PRISM P3, bank migration 002: operational tables for the synthetic bank (additive).
-- Requires 001.sql. Creates tables only; changes no existing object, row or grant.
-- Apply once, in one transaction, as the bank project's migration administrator:
--   psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/migrations/002_operational.sql
-- Money is stored as integer paise. INR values are exact numeric(18,2) columns generated from paise,
-- so drivers return Decimal (psycopg), never a binary float.
-- No new table is readable by synthetic_bank_reader until 004 grants column-level REFERENCES.

DO $guard$ BEGIN
  IF to_regclass('bank.rules') IS NULL OR to_regclass('bank.profiles') IS NULL THEN
    RAISE EXCEPTION 'bank migration 002 requires 001';
  END IF;
  IF to_regclass('bank.payments') IS NOT NULL THEN
    RAISE EXCEPTION 'bank migration 002 is already applied';
  END IF;
END $guard$;

-- Agreed business days (D9; provisional bank policy). Dates are calendar dates in Asia/Kolkata.
-- A date that is not listed is unknown: business-day counts across it are NULL, never guessed.
CREATE TABLE bank.business_calendar (
  bank_id text NOT NULL REFERENCES bank.profiles,
  calendar_date date NOT NULL,
  is_business_day boolean NOT NULL,
  label text NOT NULL,
  PRIMARY KEY (bank_id, calendar_date)
);

CREATE TABLE bank.customers (
  bank_id text NOT NULL REFERENCES bank.profiles,
  customer_id text NOT NULL,
  display_name text NOT NULL,
  customer_type text NOT NULL CHECK (customer_type IN ('INDIVIDUAL','SOLE_PROPRIETOR','PARTNERSHIP','COMPANY')),
  segment text NOT NULL CHECK (segment IN ('RETAIL','SME')),
  kyc_status text NOT NULL CHECK (kyc_status IN ('FULL','MINIMUM','PENDING','EXPIRED')),
  pan_verified boolean NOT NULL,
  PRIMARY KEY (bank_id, customer_id)
);

CREATE TABLE bank.accounts (
  bank_id text NOT NULL,
  account_id text NOT NULL,
  customer_id text NOT NULL,
  product text NOT NULL CHECK (product IN ('SAVINGS','CURRENT')),
  balance_paise bigint NOT NULL CHECK (balance_paise >= 0),
  frozen boolean NOT NULL,
  PRIMARY KEY (bank_id, account_id),
  FOREIGN KEY (bank_id, customer_id) REFERENCES bank.customers
);

CREATE TABLE bank.payments (
  bank_id text NOT NULL,
  payment_id text NOT NULL,
  request_key text NOT NULL,
  debit_account_id text NOT NULL,
  beneficiary text NOT NULL,
  -- The INR amount debited, in paise. currency is what the beneficiary receives (INR when DOMESTIC),
  -- so amount_inr is always an INR value, whatever the payment's currency.
  amount_paise bigint NOT NULL CHECK (amount_paise BETWEEN 1 AND 999999999999999999),
  amount_inr numeric(18,2) GENERATED ALWAYS AS (amount_paise::numeric / 100) STORED,
  currency text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  origin_channel text NOT NULL CHECK (origin_channel IN ('MOBILE','INTERNET','BRANCH','ATM','API')),
  rail text NOT NULL CHECK (rail IN ('UPI','IMPS','NEFT','RTGS','SWIFT','INTERNAL','CASH')),
  transaction_scope text NOT NULL CHECK (transaction_scope IN ('DOMESTIC','INTERNATIONAL')),
  -- NOT_STARTED and PENDING stay distinguishable; screened is true only once a final result exists.
  screening_result text NOT NULL CHECK (screening_result IN ('NOT_STARTED','PENDING','CLEAR','HIT')),
  screened boolean GENERATED ALWAYS AS (screening_result IN ('CLEAR','HIT')) STORED,
  new_payee boolean NOT NULL,
  status text NOT NULL CHECK (status IN ('PENDING','SETTLED','REJECTED_REGULATORY','HELD','DECLINED','FAILED')),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (bank_id, payment_id),
  UNIQUE (bank_id, request_key),
  FOREIGN KEY (bank_id, debit_account_id) REFERENCES bank.accounts,
  CHECK (rail <> 'SWIFT' OR transaction_scope = 'INTERNATIONAL'),
  CHECK (transaction_scope <> 'DOMESTIC' OR currency = 'INR')
);
CREATE INDEX payments_bank_created ON bank.payments (bank_id, created_at);

CREATE TABLE bank.ledger_entries (
  bank_id text NOT NULL,
  entry_id bigint GENERATED ALWAYS AS IDENTITY,
  payment_id text NOT NULL,
  account_id text NOT NULL,
  delta_paise bigint NOT NULL CHECK (delta_paise <> 0),
  PRIMARY KEY (bank_id, entry_id),
  FOREIGN KEY (bank_id, payment_id) REFERENCES bank.payments,
  FOREIGN KEY (bank_id, account_id) REFERENCES bank.accounts
);

-- Failed-payment reversals. reversed_at NULL means not reversed yet (a fact, counted to today).
CREATE TABLE bank.payment_reversals (
  bank_id text NOT NULL,
  reversal_id text NOT NULL,
  payment_id text NOT NULL,
  failed_at timestamptz NOT NULL,
  reversed_at timestamptz,
  compensation_paid_paise bigint NOT NULL DEFAULT 0 CHECK (compensation_paid_paise >= 0),
  PRIMARY KEY (bank_id, reversal_id),
  UNIQUE (bank_id, payment_id),
  FOREIGN KEY (bank_id, payment_id) REFERENCES bank.payments,
  CHECK (reversed_at IS NULL OR reversed_at >= failed_at)
);

CREATE TABLE bank.card_disputes (
  bank_id text NOT NULL,
  dispute_id text NOT NULL,
  customer_id text NOT NULL,
  amount_paise bigint NOT NULL CHECK (amount_paise > 0),
  opened_at timestamptz NOT NULL,
  acknowledged_at timestamptz,
  status text NOT NULL CHECK (status IN ('OPEN','ACKNOWLEDGED','RESOLVED')),
  PRIMARY KEY (bank_id, dispute_id),
  FOREIGN KEY (bank_id, customer_id) REFERENCES bank.customers,
  CHECK (acknowledged_at IS NULL OR acknowledged_at >= opened_at),
  CHECK ((status = 'OPEN') = (acknowledged_at IS NULL))
);
CREATE INDEX card_disputes_status ON bank.card_disputes (bank_id, status, opened_at);

CREATE TABLE bank.grievances (
  bank_id text NOT NULL,
  grievance_id text NOT NULL,
  customer_id text NOT NULL,
  category text NOT NULL,
  priority text NOT NULL CHECK (priority IN ('LOW','MEDIUM','HIGH')),
  received_at timestamptz NOT NULL,
  acknowledged_at timestamptz,
  escalated_at timestamptz,
  resolved_at timestamptz,
  PRIMARY KEY (bank_id, grievance_id),
  FOREIGN KEY (bank_id, customer_id) REFERENCES bank.customers,
  CHECK (acknowledged_at IS NULL OR acknowledged_at >= received_at),
  CHECK (escalated_at IS NULL OR escalated_at >= received_at),
  CHECK (resolved_at IS NULL OR resolved_at >= received_at)
);
CREATE INDEX grievances_priority ON bank.grievances (bank_id, priority, received_at);

-- One row per completed treasury review of a business date's liquidity buffer.
CREATE TABLE bank.liquidity_reviews (
  bank_id text NOT NULL,
  business_date date NOT NULL,
  buffer_paise bigint NOT NULL CHECK (buffer_paise >= 0),
  reviewed_at timestamptz NOT NULL,
  reviewer_role text NOT NULL,
  PRIMARY KEY (bank_id, business_date),
  FOREIGN KEY (bank_id, business_date) REFERENCES bank.business_calendar
);

-- Governed product configuration (not inferred from loans).
CREATE TABLE bank.loan_products (
  bank_id text NOT NULL REFERENCES bank.profiles,
  product_id text NOT NULL,
  loan_type text NOT NULL CHECK (loan_type IN ('PERSONAL','HOME','VEHICLE','GOLD','BUSINESS')),
  kfs_required boolean NOT NULL,
  PRIMARY KEY (bank_id, product_id)
);

CREATE TABLE bank.loan_facilities (
  bank_id text NOT NULL,
  facility_id text NOT NULL,
  customer_id text NOT NULL,
  product_id text NOT NULL,
  purpose text NOT NULL CHECK (purpose IN ('BUSINESS','NON_BUSINESS')),
  rate_type text NOT NULL CHECK (rate_type IN ('FIXED','FLOATING')),
  sanctioned_paise bigint NOT NULL CHECK (sanctioned_paise > 0),
  sanctioned_at timestamptz NOT NULL,
  agreement_executed_at timestamptz,
  status text NOT NULL CHECK (status IN ('SANCTIONED','ACTIVE','CLOSED')),
  PRIMARY KEY (bank_id, facility_id),
  FOREIGN KEY (bank_id, customer_id) REFERENCES bank.customers,
  FOREIGN KEY (bank_id, product_id) REFERENCES bank.loan_products
);

CREATE TABLE bank.loan_disbursements (
  bank_id text NOT NULL,
  disbursement_id text NOT NULL,
  facility_id text NOT NULL,
  amount_paise bigint NOT NULL CHECK (amount_paise > 0),
  requested_at timestamptz NOT NULL,
  disbursed_at timestamptz,
  status text NOT NULL CHECK (status IN ('REQUESTED','DISBURSED','REJECTED_REGULATORY','HELD')),
  PRIMARY KEY (bank_id, disbursement_id),
  FOREIGN KEY (bank_id, facility_id) REFERENCES bank.loan_facilities
);

CREATE TABLE bank.loan_prepayments (
  bank_id text NOT NULL,
  prepayment_id text NOT NULL,
  facility_id text NOT NULL,
  amount_paise bigint NOT NULL CHECK (amount_paise > 0),
  charge_paise bigint NOT NULL CHECK (charge_paise >= 0),
  requested_at timestamptz NOT NULL,
  status text NOT NULL CHECK (status IN ('REQUESTED','POSTED','REJECTED_REGULATORY','HELD')),
  PRIMARY KEY (bank_id, prepayment_id),
  FOREIGN KEY (bank_id, facility_id) REFERENCES bank.loan_facilities
);

-- Sanction letter, loan agreement and Key Facts Statement, one row per document provided.
CREATE TABLE bank.loan_disclosures (
  bank_id text NOT NULL,
  disclosure_id text NOT NULL,
  facility_id text NOT NULL,
  document_type text NOT NULL CHECK (document_type IN ('SANCTION_LETTER','LOAN_AGREEMENT','KFS')),
  prepayment_terms_included boolean NOT NULL,
  provided_at timestamptz NOT NULL,
  PRIMARY KEY (bank_id, disclosure_id),
  FOREIGN KEY (bank_id, facility_id) REFERENCES bank.loan_facilities
);
