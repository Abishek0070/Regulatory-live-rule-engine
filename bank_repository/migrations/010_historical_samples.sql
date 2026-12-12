-- PRISM bank migration 010 (additive): sealed synthetic historical samples for independent backtesting.
-- Requires 004 and 008. Apply once, in one transaction, as the migration administrator:
--   psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/migrations/010_historical_samples.sql
--
-- A historical sample is a labelled synthetic payment.release INPUT. It is not a payment: nothing here references
-- bank.payments, bank.accounts, bank.ledger_entries or any balance, and loading a dataset cannot change them.
-- * bank.historical_datasets: one provenance row per dataset (generator, seed, reference date, date range, row
--   count, canonical sha256, parameters). A deferred trigger refuses a dataset whose samples do not match it.
-- * bank.historical_samples: append-only; rows can be added only in the transaction that creates their dataset.
-- * bank.historical_payment_release_inputs: the one view ARA reads (contracted fields plus verification columns).
--   It is a definer view: the reader needs no privilege on the tables behind it.
-- * bank_history_reader: NOLOGIN role held by ARA's bank login only (deploy/bank/31_history_access.sql).
-- CMA and REA discover fields through column REFERENCES on contracted fields; none is granted on these objects.
DO $guard$ BEGIN
  IF to_regclass('bank_assurance.control_implementations') IS NULL
     OR NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'synthetic_bank_seeder') THEN
    RAISE EXCEPTION 'bank migration 010 requires 004 and 008';
  END IF;
  IF to_regclass('bank.historical_datasets') IS NOT NULL THEN
    RAISE EXCEPTION 'bank migration 010 is already applied';
  END IF;
END $guard$;

CREATE TABLE bank.historical_datasets (
  bank_id text NOT NULL REFERENCES bank.profiles,
  dataset_id text NOT NULL CHECK (dataset_id ~ '^[A-Za-z0-9_.-]{8,80}$'),
  record_kind text NOT NULL DEFAULT 'SYNTHETIC_HISTORICAL_SAMPLE' CHECK (record_kind = 'SYNTHETIC_HISTORICAL_SAMPLE'),
  generator_version text NOT NULL,
  seed bigint NOT NULL,
  reference_date date NOT NULL,
  date_from date NOT NULL,
  date_to date NOT NULL,
  row_count integer NOT NULL CHECK (row_count > 0),
  sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  parameters jsonb NOT NULL,
  created_by text NOT NULL DEFAULT current_user,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (bank_id, dataset_id),
  CHECK (date_from <= date_to AND date_to <= reference_date)
);

CREATE TABLE bank.historical_samples (
  bank_id text NOT NULL,
  dataset_id text NOT NULL,
  sample_no integer NOT NULL CHECK (sample_no > 0),
  record_kind text NOT NULL DEFAULT 'SYNTHETIC_HISTORICAL_SAMPLE' CHECK (record_kind = 'SYNTHETIC_HISTORICAL_SAMPLE'),
  sample_kind text NOT NULL CHECK (sample_kind IN ('ORDINARY','THRESHOLD_BOUNDARY')),
  occurred_at timestamptz NOT NULL,
  amount_paise bigint NOT NULL CHECK (amount_paise BETWEEN 1 AND 1000000000),
  amount_inr numeric(18,2) GENERATED ALWAYS AS (amount_paise::numeric / 100) STORED,
  currency text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  origin_channel text NOT NULL CHECK (origin_channel IN ('MOBILE','INTERNET','BRANCH','ATM','API')),
  rail text NOT NULL CHECK (rail IN ('UPI','IMPS','NEFT','RTGS','SWIFT','INTERNAL','CASH')),
  transaction_scope text NOT NULL CHECK (transaction_scope IN ('DOMESTIC','INTERNATIONAL')),
  screening_result text NOT NULL CHECK (screening_result IN ('NOT_STARTED','PENDING','CLEAR','HIT')),
  screened boolean GENERATED ALWAYS AS (screening_result IN ('CLEAR','HIT')) STORED,
  new_payee boolean NOT NULL,
  segment text NOT NULL CHECK (segment IN ('RETAIL','SME')),
  kyc_status text NOT NULL CHECK (kyc_status IN ('FULL','MINIMUM','PENDING','EXPIRED')),
  pan_verified boolean NOT NULL,
  PRIMARY KEY (bank_id, dataset_id, sample_no),
  FOREIGN KEY (bank_id, dataset_id) REFERENCES bank.historical_datasets,
  CHECK ((transaction_scope = 'DOMESTIC') = (currency = 'INR'))  -- the field contract: INR when DOMESTIC
);
CREATE INDEX historical_samples_time ON bank.historical_samples (bank_id, dataset_id, occurred_at);

-- Append-only, for every role. Samples may be added only in the transaction that creates their dataset.
CREATE FUNCTION bank.historical_append_only() RETURNS trigger LANGUAGE plpgsql AS $f$
BEGIN
  RAISE EXCEPTION 'historical datasets and samples are append-only';
END $f$;
CREATE TRIGGER historical_datasets_append_only BEFORE UPDATE OR DELETE ON bank.historical_datasets
  FOR EACH ROW EXECUTE FUNCTION bank.historical_append_only();
CREATE TRIGGER historical_samples_append_only BEFORE UPDATE OR DELETE ON bank.historical_samples
  FOR EACH ROW EXECUTE FUNCTION bank.historical_append_only();
CREATE TRIGGER historical_datasets_no_truncate BEFORE TRUNCATE ON bank.historical_datasets
  FOR EACH STATEMENT EXECUTE FUNCTION bank.historical_append_only();
CREATE TRIGGER historical_samples_no_truncate BEFORE TRUNCATE ON bank.historical_samples
  FOR EACH STATEMENT EXECUTE FUNCTION bank.historical_append_only();

CREATE FUNCTION bank.historical_sample_guard() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
  SET search_path = pg_catalog, bank AS $f$
BEGIN
  IF NOT EXISTS (SELECT FROM bank.historical_datasets d WHERE (d.bank_id, d.dataset_id) = (NEW.bank_id, NEW.dataset_id)
                 AND d.created_at = now()) THEN
    RAISE EXCEPTION 'samples can only be added in the transaction that creates their dataset';
  END IF;
  RETURN NEW;
END $f$;
CREATE TRIGGER historical_samples_guard BEFORE INSERT ON bank.historical_samples
  FOR EACH ROW EXECUTE FUNCTION bank.historical_sample_guard();

-- At commit: the dataset's samples are exactly what its provenance row says.
CREATE FUNCTION bank.historical_dataset_seal() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
  SET search_path = pg_catalog, bank AS $f$
DECLARE s record;
BEGIN
  SELECT count(*) AS n, min(sample_no) AS lo, max(sample_no) AS hi,
         min((occurred_at AT TIME ZONE 'Asia/Kolkata')::date) AS first_day,
         max((occurred_at AT TIME ZONE 'Asia/Kolkata')::date) AS last_day
    INTO s FROM bank.historical_samples WHERE (bank_id, dataset_id) = (NEW.bank_id, NEW.dataset_id);
  IF s.n <> NEW.row_count OR s.lo <> 1 OR s.hi <> NEW.row_count THEN
    RAISE EXCEPTION 'dataset % holds % samples (numbered %..%), not the recorded %', NEW.dataset_id, s.n, s.lo, s.hi,
      NEW.row_count;
  END IF;
  IF s.first_day < NEW.date_from OR s.last_day > NEW.date_to THEN
    RAISE EXCEPTION 'dataset % has samples outside its recorded date range', NEW.dataset_id;
  END IF;
  RETURN NULL;
END $f$;
CREATE CONSTRAINT TRIGGER historical_dataset_seal AFTER INSERT ON bank.historical_datasets
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION bank.historical_dataset_seal();

-- The one read path for ARA: contracted payment.release fields (keyed relation.column, as the contract names them).
CREATE VIEW bank.historical_payment_release_inputs AS
SELECT s.bank_id, s.dataset_id, s.sample_no, s.occurred_at, s.sample_kind, s.amount_paise,
       s.amount_inr AS "payments.amount_inr", s.origin_channel AS "payments.origin_channel",
       s.transaction_scope AS "payments.transaction_scope", s.screened AS "payments.screened",
       s.screening_result AS "payments.screening_result", s.currency AS "payments.currency",
       s.rail AS "payments.rail", s.new_payee AS "payments.new_payee", s.segment AS "customers.segment",
       s.kyc_status AS "customers.kyc_status", s.pan_verified AS "customers.pan_verified"
FROM bank.historical_samples s;

CREATE ROLE bank_history_reader NOLOGIN;
REVOKE ALL ON bank.historical_datasets, bank.historical_samples, bank.historical_payment_release_inputs
  FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION bank.historical_append_only(), bank.historical_sample_guard(), bank.historical_dataset_seal()
  FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SCHEMA bank TO bank_history_reader;
GRANT SELECT ON bank.historical_payment_release_inputs, bank.historical_datasets TO bank_history_reader;
-- Loading: the seeder inserts (no read, no update, no delete). Nothing else is granted.
GRANT INSERT ON bank.historical_datasets, bank.historical_samples TO synthetic_bank_seeder;
