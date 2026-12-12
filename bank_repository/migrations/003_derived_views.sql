-- PRISM P3, bank migration 003: business-day counting and derived rule-field views (additive).
-- Requires 002. Apply once, in one transaction:
--   psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/migrations/003_derived_views.sql
--
-- Business-day convention (D9, provisional bank policy, see MIGRATION_PACK_P3.md):
--   * Dates are calendar dates in Asia/Kolkata, whatever the session time zone.
--   * The count is the number of business days d with start_date < d <= end_date: the start day is not
--     counted, the end day is. There is no intra-day cut-off.
--   * An open item (not yet acknowledged, escalated or reversed) is counted up to today in Asia/Kolkata.
--   * If any date in the range is missing from bank.business_calendar, the count is NULL (unknown),
--     never 0 and never an assumption about weekends.
--
-- REA's discovery only sees integer, numeric, boolean and text columns, so every derived rule field is
-- one of those. Views use security_invoker, so a reader still needs privileges on the base tables.
-- NULL never stands for zero or false:
--   * NULL in a count field means UNKNOWN (calendar gap).
--   * NULL in a field with an applicability flag means NOT APPLICABLE when that flag is false,
--     and UNKNOWN when it is true.

DO $guard$ BEGIN
  IF to_regclass('bank.payments') IS NULL THEN
    RAISE EXCEPTION 'bank migration 003 requires 002';
  END IF;
  IF to_regclass('bank.card_dispute_sla') IS NOT NULL THEN
    RAISE EXCEPTION 'bank migration 003 is already applied';
  END IF;
END $guard$;

CREATE FUNCTION bank.business_days_after(p_bank_id text, p_from date, p_to date) RETURNS integer
LANGUAGE sql STABLE PARALLEL SAFE SET search_path = pg_catalog, pg_temp AS $fn$
  SELECT CASE
    WHEN p_from IS NULL OR p_to IS NULL OR p_to < p_from THEN NULL
    WHEN count(*) <> (p_to - p_from) THEN NULL
    ELSE (count(*) FILTER (WHERE c.is_business_day))::integer
  END
  FROM bank.business_calendar c
  WHERE c.bank_id = p_bank_id AND c.calendar_date > p_from AND c.calendar_date <= p_to
$fn$;
REVOKE ALL ON FUNCTION bank.business_days_after(text, date, date) FROM PUBLIC;

CREATE FUNCTION bank.local_date(p_at timestamptz) RETURNS date
LANGUAGE sql STABLE PARALLEL SAFE SET search_path = pg_catalog, pg_temp AS $fn$
  SELECT (p_at AT TIME ZONE 'Asia/Kolkata')::date
$fn$;
REVOKE ALL ON FUNCTION bank.local_date(timestamptz) FROM PUBLIC;

-- Card disputes: business days to acknowledge (elapsed so far while open).
CREATE VIEW bank.card_dispute_sla WITH (security_invoker = true) AS
SELECT d.bank_id, d.dispute_id, d.customer_id,
       d.acknowledged_at IS NOT NULL AS acknowledged,
       bank.business_days_after(d.bank_id, bank.local_date(d.opened_at),
         coalesce(bank.local_date(d.acknowledged_at), bank.local_date(now()))) AS ack_days
FROM bank.card_disputes d;

-- Grievances: acknowledgement for every complaint; escalation applies to HIGH priority only and is
-- counted to the earlier of escalation and resolution (or today while neither has happened).
CREATE VIEW bank.grievance_sla WITH (security_invoker = true) AS
SELECT g.bank_id, g.grievance_id, g.customer_id, g.priority,
       c.segment AS customer_segment,
       bank.business_days_after(g.bank_id, bank.local_date(g.received_at),
         coalesce(bank.local_date(g.acknowledged_at), bank.local_date(now()))) AS ack_business_days,
       g.priority = 'HIGH' AS escalation_applicable,
       CASE WHEN g.priority = 'HIGH' THEN
         bank.business_days_after(g.bank_id, bank.local_date(g.received_at),
           coalesce(bank.local_date(least(g.escalated_at, g.resolved_at)), bank.local_date(now())))
       END AS escalation_business_days
FROM bank.grievances g
JOIN bank.customers c ON (c.bank_id, c.customer_id) = (g.bank_id, g.customer_id);

-- Treasury: one row per business date up to today. TRUE when the review happened on that date,
-- FALSE when it happened later or the date has closed without one, NULL (unknown) while today's
-- business date is still open and unreviewed.
-- The control applies when a daily buffer calculation exists (LIQUIDITY v1 review). This schema records a
-- calculation only together with its review (one liquidity_reviews row), so a date without a row has no
-- recorded calculation: the clause's condition is not established and the result is NULL (unknown), never
-- FALSE. Whether a missing calculation is itself a breach is a separate bank decision, not this control.
CREATE VIEW bank.liquidity_review_status WITH (security_invoker = true) AS
SELECT c.bank_id, c.calendar_date AS business_date,
       CASE
         WHEN r.reviewed_at IS NOT NULL THEN bank.local_date(r.reviewed_at) = c.calendar_date
       END AS reviewed_same_business_day,
       r.business_date IS NOT NULL AS buffer_calculation_recorded
FROM bank.business_calendar c
LEFT JOIN bank.liquidity_reviews r ON (r.bank_id, r.business_date) = (c.bank_id, c.calendar_date)
WHERE c.is_business_day AND c.calendar_date <= bank.local_date(now());

-- Failed-payment reversals: business days from failure to reversal (elapsed so far while open).
CREATE VIEW bank.payment_reversal_sla WITH (security_invoker = true) AS
SELECT r.bank_id, r.reversal_id, r.payment_id,
       r.reversed_at IS NOT NULL AS reversed,
       bank.business_days_after(r.bank_id, bank.local_date(r.failed_at),
         coalesce(bank.local_date(r.reversed_at), bank.local_date(now()))) AS reversal_business_days,
       (r.compensation_paid_paise::numeric / 100)::numeric(18,2) AS compensation_paid_inr
FROM bank.payment_reversals r;

-- Prepayment charges (PREPAY-DEMO v1 fee-block, live export): floating-rate personal loans to individuals
-- for non-business purposes, "for loans sanctioned or renewed from 1 January 2026". charge_rule_applicable
-- is the product scope (a definite boolean, as every applicability field). Within it, a loan sanctioned
-- from that date (Asia/Kolkata, bank.local_date) has its charge; one sanctioned earlier is in scope only if
-- renewed from that date, and this schema records no renewal date, so its charge is NULL with the flag
-- TRUE: UNKNOWN under the field contract (held as incomplete input), neither assumed in nor out of scope.
CREATE VIEW bank.prepayment_charge_check WITH (security_invoker = true) AS
SELECT p.bank_id, p.prepayment_id, p.facility_id,
       (c.customer_type = 'INDIVIDUAL' AND f.purpose = 'NON_BUSINESS' AND f.rate_type = 'FLOATING'
        AND lp.loan_type = 'PERSONAL') AS charge_rule_applicable,
       (CASE WHEN c.customer_type = 'INDIVIDUAL' AND f.purpose = 'NON_BUSINESS'
                  AND f.rate_type = 'FLOATING' AND lp.loan_type = 'PERSONAL'
                  AND bank.local_date(f.sanctioned_at) >= DATE '2026-01-01'
             THEN p.charge_paise::numeric / 100
        END)::numeric(18,2) AS eligible_personal_floating_rate_prepayment_charge_inr,
       bank.local_date(f.sanctioned_at) AS sanctioned_on
FROM bank.loan_prepayments p
JOIN bank.loan_facilities f ON (f.bank_id, f.facility_id) = (p.bank_id, p.facility_id)
JOIN bank.loan_products lp ON (lp.bank_id, lp.product_id) = (f.bank_id, f.product_id)
JOIN bank.customers c ON (c.bank_id, c.customer_id) = (f.bank_id, f.customer_id);

-- Loan disclosures per facility. bank.loan_disclosures is the system of record, so a document that
-- has no row has not been provided (FALSE), which is a fact, not an unknown.
CREATE VIEW bank.loan_disclosure_status WITH (security_invoker = true) AS
SELECT f.bank_id, f.facility_id,
       coalesce(bool_or(d.document_type = 'SANCTION_LETTER' AND d.prepayment_terms_included), false)
         AND coalesce(bool_or(d.document_type = 'LOAN_AGREEMENT' AND d.prepayment_terms_included), false)
         AS prepayment_terms_disclosed_in_sanction_and_agreement,
       lp.kfs_required,
       coalesce(bool_or(d.document_type = 'KFS'
         AND (f.agreement_executed_at IS NULL OR d.provided_at <= f.agreement_executed_at)), false)
         AS kfs_provided
FROM bank.loan_facilities f
JOIN bank.loan_products lp ON (lp.bank_id, lp.product_id) = (f.bank_id, f.product_id)
LEFT JOIN bank.loan_disclosures d ON (d.bank_id, d.facility_id) = (f.bank_id, f.facility_id)
GROUP BY f.bank_id, f.facility_id, lp.kfs_required;
