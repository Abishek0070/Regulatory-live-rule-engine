-- PRISM P3, bank migration 004: field contract, control-implementation registry, roles and grants.
-- Requires 003. Apply once, in one transaction:
--   psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/migrations/004_assurance_contract.sql
--
-- bank_assurance sits outside schema bank, so REA's discovery (information_schema.columns WHERE
-- table_schema='bank') never lists its columns as rule fields, and CMA's queries are unaffected.
-- synthetic_bank_reader receives column-level REFERENCES on contracted fields only, generated from
-- the contract rows below. information_schema then lists exactly those columns to REA and CMA, while
-- every operational row stays unreadable to them (D8, provisional until verified on the live project).

DO $guard$ BEGIN
  IF to_regclass('bank.card_dispute_sla') IS NULL THEN
    RAISE EXCEPTION 'bank migration 004 requires 003';
  END IF;
  IF to_regnamespace('bank_assurance') IS NOT NULL THEN
    RAISE EXCEPTION 'bank migration 004 is already applied';
  END IF;
END $guard$;

CREATE SCHEMA bank_assurance;
REVOKE ALL ON SCHEMA bank_assurance FROM PUBLIC, anon, authenticated;

-- Decision points. permitted_actions follows the approved revised D14 table: SLA monitors may alert
-- but never block.
CREATE TABLE bank_assurance.operations (
  operation text PRIMARY KEY CHECK (operation ~ '^[a-z]+\.[a-z_]+$'),
  trigger_event text NOT NULL,
  permitted_actions text[] NOT NULL CHECK (permitted_actions <@ ARRAY['BLOCK','ALERT','GENERATE_ALERT'] AND cardinality(permitted_actions) > 0)
);
INSERT INTO bank_assurance.operations VALUES
 ('payment.release',        'Payment submitted (synchronous)',                 ARRAY['BLOCK','ALERT','GENERATE_ALERT']),
 ('loan.disbursement',      'Disbursement requested',                          ARRAY['BLOCK','ALERT','GENERATE_ALERT']),
 ('loan.prepayment_charge', 'A prepayment charge is about to be posted',       ARRAY['BLOCK','ALERT','GENERATE_ALERT']),
 ('payment.reversal_sla',   'Scheduled each business day, and on a failed debit', ARRAY['ALERT','GENERATE_ALERT']),
 ('dispute.ack_sla',        'Scheduled, and on acknowledgement',               ARRAY['ALERT','GENERATE_ALERT']),
 ('grievance.sla',          'Scheduled',                                       ARRAY['ALERT','GENERATE_ALERT']),
 ('liquidity.daily_review', 'After the business date closes (Asia/Kolkata)',   ARRAY['ALERT','GENERATE_ALERT']);

-- Rule-eligible fields per operation. A field that is not listed fails ARA's data-contract check (P4),
-- including every control-library column REA can also see.
-- null_meaning: NEVER_NULL (NULL is invalid input), UNKNOWN (NULL means not known),
-- NOT_APPLICABLE (NULL only when applicability_field is false; NULL with the flag true is UNKNOWN).
-- Enforcement (P6, D2): invalid or unknown input HOLDs the live operation and is counted as
-- shadow_incomplete; a NOT_APPLICABLE NULL is evaluated with REA semantics (the condition is false).
CREATE TABLE bank_assurance.field_contract (
  contract_version integer NOT NULL CHECK (contract_version > 0),
  operation text NOT NULL REFERENCES bank_assurance.operations,
  qualified_field text NOT NULL CHECK (qualified_field ~ '^[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*$'),
  pg_type text NOT NULL CHECK (pg_type IN ('text','boolean','integer','numeric')),
  numeric_scale integer CHECK (numeric_scale BETWEEN 0 AND 6),
  runtime_type text NOT NULL,
  units text,
  allowed_values text,
  null_meaning text NOT NULL CHECK (null_meaning IN ('NEVER_NULL','UNKNOWN','NOT_APPLICABLE')),
  applicability_field text,
  source text NOT NULL,
  derivation text NOT NULL,
  source_system text NOT NULL,
  justification text NOT NULL,
  PRIMARY KEY (contract_version, operation, qualified_field),
  CHECK ((pg_type = 'numeric') = (numeric_scale IS NOT NULL)),
  CHECK ((pg_type, runtime_type) IN (('text','str'),('boolean','bool'),('integer','int'),('numeric','Decimal'))),
  CHECK ((null_meaning = 'NOT_APPLICABLE') = (applicability_field IS NOT NULL))
);

INSERT INTO bank_assurance.field_contract
 (contract_version, operation, qualified_field, pg_type, numeric_scale, runtime_type, units, allowed_values,
  null_meaning, applicability_field, source, derivation, source_system, justification) VALUES
 (1,'payment.release','payments.amount_inr','numeric',2,'Decimal','INR','0.01 to 9999999999999999.99','NEVER_NULL',NULL,
  'payments.amount_paise','Generated: INR debit amount_paise / 100, exact numeric(18,2)','Payments hub','CONTROL mobile-cap, channel-cap'),
 (1,'payment.release','payments.origin_channel','text',NULL,'str',NULL,'MOBILE, INTERNET, BRANCH, ATM, API','NEVER_NULL',NULL,
  'payments.origin_channel','Recorded at initiation','Channel gateway','CONTROL mobile-cap, channel-cap (mobile scope; branch exception)'),
 (1,'payment.release','payments.transaction_scope','text',NULL,'str',NULL,'DOMESTIC, INTERNATIONAL','NEVER_NULL',NULL,
  'payments.transaction_scope','Recorded by the payments hub; SWIFT is always INTERNATIONAL','Payments hub','CONTROL mobile-cap, channel-cap, pre-release (domestic scope)'),
 (1,'payment.release','payments.screened','boolean',NULL,'bool',NULL,'true, false','NEVER_NULL',NULL,
  'payments.screening_result','Generated: true when screening_result is CLEAR or HIT','Screening service','CONTROL pre-release'),
 (1,'payment.release','payments.screening_result','text',NULL,'str',NULL,'NOT_STARTED, PENDING, CLEAR, HIT','NEVER_NULL',NULL,
  'payments.screening_result','Recorded by screening','Screening service','CONTROL pre-release (distinguishes not started from pending)'),
 (1,'payment.release','customers.segment','text',NULL,'str',NULL,'RETAIL, SME','NEVER_NULL',NULL,
  'customers.segment','Customer master','CRM','CONTROL mobile-cap (retail scope of TRANSFER v2)'),
 (1,'payment.release','payments.currency','text',NULL,'str',NULL,'ISO 4217; INR when DOMESTIC','NEVER_NULL',NULL,
  'payments.currency','Currency the beneficiary receives (the debit is always INR, see amount_inr)','Payments hub','SCENARIO currency-scoped payment limits'),
 (1,'payment.release','payments.rail','text',NULL,'str',NULL,'UPI, IMPS, NEFT, RTGS, SWIFT, INTERNAL, CASH','NEVER_NULL',NULL,
  'payments.rail','Recorded by the payments hub','Payments hub','SCENARIO rail-specific limits (reuses Demo Bank channel UPI/WIRE/CASH)'),
 (1,'payment.release','payments.new_payee','boolean',NULL,'bool',NULL,'true, false','NEVER_NULL',NULL,
  'payments.new_payee','First payment to this beneficiary','Core banking','SCENARIO new-payee review (reuses Demo Bank new_payee)'),
 (1,'payment.release','customers.kyc_status','text',NULL,'str',NULL,'FULL, MINIMUM, PENDING, EXPIRED','NEVER_NULL',NULL,
  'customers.kyc_status','Customer master','KYC system','SCENARIO KYC-tiered limits'),
 (1,'payment.release','customers.pan_verified','boolean',NULL,'bool',NULL,'true, false','NEVER_NULL',NULL,
  'customers.pan_verified','Customer master','KYC system','SCENARIO PAN check for large cash (reuses Demo Bank pan flag)'),
 (1,'dispute.ack_sla','card_dispute_sla.ack_days','integer',NULL,'int','business days','>= 0','UNKNOWN',NULL,
  'card_disputes.opened_at, acknowledged_at; business_calendar','Business days after the opened date up to the acknowledgement date, or today while open; NULL on a calendar gap','Card dispute case manager','CONTROL ack-days'),
 (1,'dispute.ack_sla','card_dispute_sla.acknowledged','boolean',NULL,'bool',NULL,'true, false','NEVER_NULL',NULL,
  'card_disputes.acknowledged_at','acknowledged_at IS NOT NULL','Card dispute case manager','CONTROL ack-days (open or closed)'),
 (1,'grievance.sla','grievance_sla.ack_business_days','integer',NULL,'int','business days','>= 0','UNKNOWN',NULL,
  'grievances.received_at, acknowledged_at; business_calendar','Business days after receipt up to acknowledgement, or today while unacknowledged; NULL on a calendar gap','Grievance desk','CONTROL grievance-ack'),
 (1,'grievance.sla','grievance_sla.customer_segment','text',NULL,'str',NULL,'RETAIL, SME','NEVER_NULL',NULL,
  'customers.segment','Join on customer','CRM','CONTROL grievance-ack (retail scope)'),
 (1,'grievance.sla','grievance_sla.priority','text',NULL,'str',NULL,'LOW, MEDIUM, HIGH','NEVER_NULL',NULL,
  'grievances.priority','Recorded at intake','Grievance desk','CONTROL grievance-escalation (high-priority scope)'),
 (1,'grievance.sla','grievance_sla.escalation_applicable','boolean',NULL,'bool',NULL,'true, false','NEVER_NULL',NULL,
  'grievances.priority','priority = HIGH','Grievance desk','CONTROL grievance-escalation (applicability)'),
 (1,'grievance.sla','grievance_sla.escalation_business_days','integer',NULL,'int','business days','>= 0','NOT_APPLICABLE','grievance_sla.escalation_applicable',
  'grievances.received_at, escalated_at, resolved_at; business_calendar','HIGH only: business days after receipt up to the earlier of escalation and resolution, or today while neither','Grievance desk','CONTROL grievance-escalation'),
 (1,'liquidity.daily_review','liquidity_review_status.reviewed_same_business_day','boolean',NULL,'bool',NULL,'true, false','UNKNOWN',NULL,
  'business_calendar, liquidity_reviews.reviewed_at','TRUE if reviewed on the business date (Asia/Kolkata); FALSE if reviewed later; NULL when no buffer calculation is recorded for the date (the clause applies only when one exists, and this schema records a calculation only with its review), including today while open','Treasury','CONTROL liquidity-reviewed'),
 (1,'loan.prepayment_charge','prepayment_charge_check.charge_rule_applicable','boolean',NULL,'bool',NULL,'true, false','NEVER_NULL',NULL,
  'customers.customer_type, loan_facilities.purpose, rate_type, loan_products.loan_type','Product scope: INDIVIDUAL AND NON_BUSINESS AND FLOATING AND PERSONAL (the sanction-or-renewal date is applied in the charge field)','Loans','CONTROL prepayment-charge-block (applicability)'),
 (1,'loan.prepayment_charge','prepayment_charge_check.eligible_personal_floating_rate_prepayment_charge_inr','numeric',2,'Decimal','INR','>= 0','NOT_APPLICABLE','prepayment_charge_check.charge_rule_applicable',
  'loan_prepayments.charge_paise, loan_facilities.sanctioned_at','In product scope: charge_paise / 100 if sanctioned from 2026-01-01 (Asia/Kolkata); NULL (UNKNOWN) if sanctioned earlier, since the loan is in scope only if renewed from that date and no renewal date is recorded. Outside product scope: NULL (not applicable)','Loans','CONTROL prepayment-charge-block'),
 (1,'loan.disbursement','loan_disclosure_status.prepayment_terms_disclosed_in_sanction_and_agreement','boolean',NULL,'bool',NULL,'true, false','NEVER_NULL',NULL,
  'loan_disclosures','Sanction letter AND loan agreement each provided with prepayment terms; a missing document is FALSE','Loans','CONTROL prepayment-disclosure-check'),
 (1,'loan.disbursement','loan_disclosure_status.kfs_required','boolean',NULL,'bool',NULL,'true, false','NEVER_NULL',NULL,
  'loan_products.kfs_required','Governed product configuration','Product configuration','SCENARIO KFS requirement (the CMA gap in the disclosure workflow)'),
 (1,'loan.disbursement','loan_disclosure_status.kfs_provided','boolean',NULL,'bool',NULL,'true, false','NEVER_NULL',NULL,
  'loan_disclosures, loan_facilities.agreement_executed_at','A KFS row provided no later than agreement execution (any time so far if not executed); a missing KFS is FALSE','Loans','SCENARIO KFS requirement (the CMA gap in the disclosure workflow)'),
 (1,'payment.reversal_sla','payment_reversal_sla.reversal_business_days','integer',NULL,'int','business days','>= 0','UNKNOWN',NULL,
  'payment_reversals.failed_at, reversed_at; business_calendar','Business days after the failure date up to reversal, or today while unreversed; NULL on a calendar gap','Payments hub','SCENARIO failed-transaction reversal timelines (no existing control)'),
 (1,'payment.reversal_sla','payment_reversal_sla.reversed','boolean',NULL,'bool',NULL,'true, false','NEVER_NULL',NULL,
  'payment_reversals.reversed_at','reversed_at IS NOT NULL','Payments hub','SCENARIO failed-transaction reversal timelines (no existing control)'),
 (1,'payment.reversal_sla','payment_reversal_sla.compensation_paid_inr','numeric',2,'Decimal','INR','>= 0','NEVER_NULL',NULL,
  'payment_reversals.compensation_paid_paise','compensation_paid_paise / 100 (amount actually paid; the amount due needs a governed rate, not defined)','Payments hub','SCENARIO compensation for delayed reversal (no existing control)');

-- Every applicability flag must itself be a contracted field of the same operation.
DO $check$ BEGIN
  IF EXISTS (SELECT FROM bank_assurance.field_contract f WHERE f.applicability_field IS NOT NULL AND NOT EXISTS (
       SELECT FROM bank_assurance.field_contract a WHERE (a.contract_version, a.operation, a.qualified_field)
         = (f.contract_version, f.operation, f.applicability_field) AND a.pg_type = 'boolean' AND a.null_meaning = 'NEVER_NULL')) THEN
    RAISE EXCEPTION 'applicability field is not a contracted non-null boolean';
  END IF;
END $check$;

-- Which control-library rule version the bank actually enforces, and the evidence for it.
-- IMPLEMENTED needs all four kinds of evidence: matching rule version and definition hash, a confirmed
-- operation scope (two different people), a bank execution test report (P6) and an independent
-- verifier who is not the baseline's author. Until then a control stays PENDING with a reason.
CREATE TABLE bank_assurance.control_implementations (
  bank_id text NOT NULL,
  rule_id text NOT NULL,
  rule_version integer NOT NULL,
  definition_source text NOT NULL CHECK (definition_source IN ('REPOSITORY_FIXTURE','USER_REPORTED','LIVE_EXPORT')),
  definition_sha256 text CHECK (definition_sha256 ~ '^[0-9a-f]{64}$'),
  operation text NOT NULL REFERENCES bank_assurance.operations,
  scope_statement text NOT NULL,
  scope_confirmed_by text,
  scope_approved_by text,
  baseline_rule_id text,
  baseline_version integer,
  baseline_sha256 text CHECK (baseline_sha256 ~ '^[0-9a-f]{64}$'),
  baseline_author text,
  bank_test_report_sha256 text CHECK (bank_test_report_sha256 ~ '^[0-9a-f]{64}$'),
  verified_by text,
  status text NOT NULL CHECK (status IN ('PENDING','IMPLEMENTED','PARTIALLY_IMPLEMENTED','NOT_IMPLEMENTED','RETIRED')),
  pending_reason text,
  PRIMARY KEY (bank_id, rule_id, rule_version),
  FOREIGN KEY (bank_id, rule_id, rule_version) REFERENCES bank.rules,
  CHECK (status <> 'PENDING' OR pending_reason IS NOT NULL),
  CHECK (definition_source = 'USER_REPORTED' OR definition_sha256 IS NOT NULL),
  CHECK (status NOT IN ('IMPLEMENTED','PARTIALLY_IMPLEMENTED') OR (
    definition_source <> 'USER_REPORTED' AND definition_sha256 IS NOT NULL
    AND scope_confirmed_by IS NOT NULL AND scope_approved_by IS NOT NULL AND scope_confirmed_by <> scope_approved_by
    AND baseline_rule_id IS NOT NULL AND baseline_version IS NOT NULL AND baseline_sha256 IS NOT NULL
    AND baseline_author IS NOT NULL AND bank_test_report_sha256 IS NOT NULL
    AND verified_by IS NOT NULL AND verified_by <> baseline_author))
);

CREATE ROLE synthetic_bank_operator NOLOGIN;
CREATE ROLE bank_controls_admin NOLOGIN;
CREATE ROLE bank_assurance_reader NOLOGIN;

-- Demo Bank runtime: operational rows only; governed configuration is read-only; no control library.
GRANT USAGE ON SCHEMA bank TO synthetic_bank_operator;
GRANT SELECT, INSERT, UPDATE ON bank.customers, bank.accounts, bank.payments, bank.ledger_entries,
  bank.payment_reversals, bank.card_disputes, bank.grievances, bank.liquidity_reviews, bank.loan_facilities,
  bank.loan_disbursements, bank.loan_prepayments, bank.loan_disclosures TO synthetic_bank_operator;
GRANT SELECT ON bank.business_calendar, bank.loan_products, bank.card_dispute_sla, bank.grievance_sla,
  bank.liquidity_review_status, bank.payment_reversal_sla, bank.prepayment_charge_check,
  bank.loan_disclosure_status TO synthetic_bank_operator;
GRANT EXECUTE ON FUNCTION bank.business_days_after(text, date, date), bank.local_date(timestamptz)
  TO synthetic_bank_operator;

-- Registry maintenance: read the control library, write the implementation registry.
GRANT USAGE ON SCHEMA bank, bank_assurance TO bank_controls_admin;
GRANT SELECT ON bank.rules, bank.rule_clauses TO bank_controls_admin;
GRANT SELECT ON bank_assurance.operations, bank_assurance.field_contract TO bank_controls_admin;
GRANT SELECT, INSERT, UPDATE ON bank_assurance.control_implementations TO bank_controls_admin;

-- Read-only access to the contract and registry (for ARA's bank login in P4).
GRANT USAGE ON SCHEMA bank_assurance TO bank_assurance_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA bank_assurance TO bank_assurance_reader;

-- Field visibility for CMA and REA discovery: column REFERENCES on contracted fields, no SELECT.
DO $grants$
DECLARE f record;
BEGIN
  FOR f IN SELECT DISTINCT split_part(qualified_field, '.', 1) AS rel, split_part(qualified_field, '.', 2) AS col
           FROM bank_assurance.field_contract ORDER BY 1, 2 LOOP
    EXECUTE format('GRANT REFERENCES (%I) ON bank.%I TO synthetic_bank_reader', f.col, f.rel);
  END LOOP;
END $grants$;
