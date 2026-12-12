-- PRISM P3: synthetic operational data for the fictional Meridian Banyan Commercial Bank.
-- Not a migration. For local and staging banks only; never for a bank holding real customers.
-- Requires migrations 002-004 and the bank profile 'meridian-demo' (created by control-library ingestion).
--   psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/seeds/operational_synthetic.sql
-- Customers, account IDs, opening balances, PAN and frozen flags reuse the two-engine Demo Bank's seed
-- (24 fictional holders, DEMO-001..DEMO-024, INR 20 lakh in paise, PAN unverified for 4, 8 and 13, 17 frozen).
-- Every amount is integer paise; timestamps carry an explicit +05:30 offset.

DO $guard$ BEGIN
  -- Checked through objects any seeding login can see (bank_assurance is not granted to the seeder role).
  IF to_regclass('bank.prepayment_charge_check') IS NULL OR NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'bank_assurance_reader') THEN
    RAISE EXCEPTION 'synthetic seed requires bank migrations 002-004';
  END IF;
  IF NOT EXISTS (SELECT FROM bank.profiles WHERE id = 'meridian-demo') THEN
    RAISE EXCEPTION 'synthetic seed requires the meridian-demo profile; ingest the control library first';
  END IF;
  IF EXISTS (SELECT FROM bank.customers WHERE bank_id = 'meridian-demo') THEN
    RAISE EXCEPTION 'synthetic seed is already applied';
  END IF;
END $guard$;

-- Business calendar 2025-2027 (D9): PROVISIONAL and synthetic; the bank has no business-day calendar of its own
-- (confirmed 2026-12-12) and must supply and approve one before a business-day control is enforced. Saturdays, Sundays and three synthetic national holidays
-- a year are not business days. Dates outside this range are unknown, so counts across them are NULL.
WITH holidays(day, name) AS (VALUES
  ('2025-01-26'::date,'Republic Day'),('2025-08-15','Independence Day'),('2025-10-02','Gandhi Jayanti'),
  ('2026-01-26','Republic Day'),('2026-08-15','Independence Day'),('2026-10-02','Gandhi Jayanti'),
  ('2027-01-26','Republic Day'),('2027-08-15','Independence Day'),('2027-10-02','Gandhi Jayanti'))
INSERT INTO bank.business_calendar (bank_id, calendar_date, is_business_day, label)
SELECT 'meridian-demo', d::date,
       extract(isodow FROM d) < 6 AND h.day IS NULL,
       CASE WHEN h.day IS NOT NULL THEN 'Holiday (synthetic, provisional): ' || h.name
            WHEN extract(isodow FROM d) >= 6 THEN 'Weekend'
            ELSE 'Business day' END
FROM generate_series('2025-01-01'::date, '2027-12-31'::date, interval '1 day') d
LEFT JOIN holidays h ON h.day = d::date;

INSERT INTO bank.customers (bank_id, customer_id, display_name, customer_type, segment, kyc_status, pan_verified)
SELECT 'meridian-demo', format('DEMO-C%s', lpad(n::text, 3, '0')), name,
       CASE WHEN n <= 18 THEN 'INDIVIDUAL' WHEN n = 20 THEN 'SOLE_PROPRIETOR' ELSE 'COMPANY' END,
       CASE WHEN n <= 18 THEN 'RETAIL' ELSE 'SME' END,
       CASE n WHEN 6 THEN 'MINIMUM' WHEN 10 THEN 'PENDING' ELSE 'FULL' END,
       n NOT IN (4, 8, 13)
FROM unnest(ARRAY['Aarav Menon','Diya Raman','Kabir Shah','Meera Nair','Rohan Iyer','Ananya Rao','Ishaan Das',
  'Tara Kapoor','Arjun Sen','Nisha Patel','Dev Krishnan','Leela Joshi','Vikram Bose','Aditi Mehta','Neel Varma',
  'Sana Ali','Kiran Roy','Maya Gupta','Paper & Bean','Metro Grocers','Orbit Electronics','Fern Pharmacy',
  'Northwind Books','Bluebird Cafe']) WITH ORDINALITY AS t(name, n);

INSERT INTO bank.accounts (bank_id, account_id, customer_id, product, balance_paise, frozen)
SELECT 'meridian-demo', format('DEMO-%s', lpad(n::text, 3, '0')), format('DEMO-C%s', lpad(n::text, 3, '0')),
       CASE WHEN n <= 18 THEN 'SAVINGS' ELSE 'CURRENT' END, 200000000, n = 17
FROM generate_series(1, 24) n;

-- Payments awaiting a release decision (P6 decides them). P-0001..P-0003 straddle the INR 75,000 cap,
-- P-0004 and P-0005 are INR 90,000 (between the caps) on mobile and in a branch, P-0006 and P-0007
-- straddle INR 100,000. P-0010 debits INR 5,00,000 for a beneficiary paid in USD.
INSERT INTO bank.payments (bank_id, payment_id, request_key, debit_account_id, beneficiary, amount_paise, currency,
  origin_channel, rail, transaction_scope, screening_result, new_payee, status, created_at) VALUES
 ('meridian-demo','P-0001','rk-0001','DEMO-001','ext:kirana-store@upi',     7499999,'INR','MOBILE',  'UPI', 'DOMESTIC','CLEAR',      false,'PENDING','2026-11-02 10:00+05:30'),
 ('meridian-demo','P-0002','rk-0002','DEMO-002','ext:landlord@upi',         7500000,'INR','MOBILE',  'UPI', 'DOMESTIC','CLEAR',      false,'PENDING','2026-11-02 10:05+05:30'),
 ('meridian-demo','P-0003','rk-0003','DEMO-003','ext:car-dealer@upi',       7500001,'INR','MOBILE',  'IMPS','DOMESTIC','CLEAR',      true, 'PENDING','2026-11-02 10:10+05:30'),
 ('meridian-demo','P-0004','rk-0004','DEMO-004','ext:tuition-fees',         9000000,'INR','MOBILE',  'IMPS','DOMESTIC','CLEAR',      false,'PENDING','2026-11-02 10:15+05:30'),
 ('meridian-demo','P-0005','rk-0005','DEMO-005','ext:tuition-fees',         9000000,'INR','BRANCH',  'NEFT','DOMESTIC','CLEAR',      false,'PENDING','2026-11-02 10:20+05:30'),
 ('meridian-demo','P-0006','rk-0006','DEMO-006','ext:jeweller',            10000000,'INR','MOBILE',  'IMPS','DOMESTIC','CLEAR',      false,'PENDING','2026-11-02 10:25+05:30'),
 ('meridian-demo','P-0007','rk-0007','DEMO-007','ext:jeweller',            10000001,'INR','MOBILE',  'IMPS','DOMESTIC','CLEAR',      true, 'PENDING','2026-11-02 10:30+05:30'),
 ('meridian-demo','P-0008','rk-0008','DEMO-008','ext:new-merchant@upi',     2500000,'INR','MOBILE',  'UPI', 'DOMESTIC','PENDING',    true, 'PENDING','2026-11-02 10:35+05:30'),
 ('meridian-demo','P-0009','rk-0009','DEMO-009','ext:utility-board',        2500000,'INR','INTERNET','NEFT','DOMESTIC','NOT_STARTED',false,'PENDING','2026-11-02 10:40+05:30'),
 ('meridian-demo','P-0010','rk-0010','DEMO-021','ext:overseas-supplier',   50000000,'USD','BRANCH',  'SWIFT','INTERNATIONAL','CLEAR', false,'PENDING','2026-11-02 10:45+05:30'),
 ('meridian-demo','P-0011','rk-0011','DEMO-010','ext:tea-stall@upi',           1800,'INR','MOBILE',  'UPI', 'DOMESTIC','CLEAR',      false,'PENDING','2026-11-02 10:50+05:30'),
 ('meridian-demo','P-0012','rk-0012','DEMO-011','ext:insurer',               500000,'INR','INTERNET','IMPS','DOMESTIC','CLEAR',      false,'FAILED', '2026-11-02 11:00+05:30'),
 ('meridian-demo','P-0013','rk-0013','DEMO-012','ext:insurer',               750000,'INR','MOBILE',  'UPI', 'DOMESTIC','CLEAR',      false,'FAILED', '2026-12-01 11:00+05:30');

INSERT INTO bank.payment_reversals (bank_id, reversal_id, payment_id, failed_at, reversed_at, compensation_paid_paise) VALUES
 ('meridian-demo','R-0001','P-0012','2026-11-02 11:00+05:30','2026-11-05 12:00+05:30', 0),
 ('meridian-demo','R-0002','P-0013','2026-12-01 11:00+05:30',NULL, 0);

-- D-0001 is acknowledged in 2 business days (Fri -> Tue), D-0002 in 3, D-0003 is open.
INSERT INTO bank.card_disputes (bank_id, dispute_id, customer_id, amount_paise, opened_at, acknowledged_at, status) VALUES
 ('meridian-demo','D-0001','DEMO-C001', 459900,'2026-11-06 16:00+05:30','2026-11-10 11:00+05:30','ACKNOWLEDGED'),
 ('meridian-demo','D-0002','DEMO-C002',1250000,'2026-11-06 16:30+05:30','2026-11-11 11:00+05:30','ACKNOWLEDGED'),
 ('meridian-demo','D-0003','DEMO-C003', 210000,'2026-12-09 09:00+05:30',NULL,'OPEN');

-- G-0001 retail acknowledged in 1 business day; G-0002 HIGH escalated after 3; G-0003 SME;
-- G-0004 HIGH resolved after 1 without escalation; G-0005 crosses Gandhi Jayanti (Fri 2 Oct 2026).
INSERT INTO bank.grievances (bank_id, grievance_id, customer_id, category, priority, received_at, acknowledged_at, escalated_at, resolved_at) VALUES
 ('meridian-demo','G-0001','DEMO-C004','Card charges',   'LOW', '2026-11-02 10:00+05:30','2026-11-03 10:00+05:30',NULL,NULL),
 ('meridian-demo','G-0002','DEMO-C005','Failed transfer','HIGH','2026-11-02 10:00+05:30','2026-11-02 15:00+05:30','2026-11-05 10:00+05:30',NULL),
 ('meridian-demo','G-0003','DEMO-C019','Account service','MEDIUM','2026-11-13 10:00+05:30','2026-11-16 10:00+05:30',NULL,NULL),
 ('meridian-demo','G-0004','DEMO-C006','Failed transfer','HIGH','2026-11-02 10:00+05:30','2026-11-02 11:00+05:30',NULL,'2026-11-03 10:00+05:30'),
 ('meridian-demo','G-0005','DEMO-C007','Card charges',   'LOW', '2026-10-01 17:00+05:30','2026-10-05 10:00+05:30',NULL,NULL);

-- 2 Nov reviewed the same day; 3 Nov reviewed the next morning; 4 Nov never reviewed;
-- 5 Nov reviewed at 23:30 IST (18:00 UTC), still the same business date in Asia/Kolkata.
INSERT INTO bank.liquidity_reviews (bank_id, business_date, buffer_paise, reviewed_at, reviewer_role) VALUES
 ('meridian-demo','2026-11-02',125000000000,'2026-11-02 18:00+05:30','TREASURY_HEAD'),
 ('meridian-demo','2026-11-03',124000000000,'2026-11-04 09:00+05:30','TREASURY_HEAD'),
 ('meridian-demo','2026-11-05',126000000000,'2026-11-05 23:30+05:30','TREASURY_DEPUTY');

INSERT INTO bank.loan_products (bank_id, product_id, loan_type, kfs_required) VALUES
 ('meridian-demo','LP-PERSONAL','PERSONAL',true),
 ('meridian-demo','LP-HOME','HOME',true),
 ('meridian-demo','LP-BUSINESS','BUSINESS',true),
 ('meridian-demo','LP-GOLD','GOLD',false);

-- F-0001 is the only facility the prepayment control applies to (individual, non-business, floating, personal).
INSERT INTO bank.loan_facilities (bank_id, facility_id, customer_id, product_id, purpose, rate_type, sanctioned_paise,
  sanctioned_at, agreement_executed_at, status) VALUES
 ('meridian-demo','F-0001','DEMO-C001','LP-PERSONAL','NON_BUSINESS','FLOATING', 50000000,'2026-10-05 10:00+05:30','2026-10-10 10:00+05:30','ACTIVE'),
 ('meridian-demo','F-0002','DEMO-C002','LP-PERSONAL','NON_BUSINESS','FIXED',    30000000,'2026-10-05 10:00+05:30','2026-10-12 10:00+05:30','ACTIVE'),
 ('meridian-demo','F-0003','DEMO-C021','LP-BUSINESS','BUSINESS',    'FLOATING',900000000,'2026-10-06 10:00+05:30',NULL,'SANCTIONED'),
 ('meridian-demo','F-0004','DEMO-C003','LP-HOME',    'NON_BUSINESS','FLOATING',650000000,'2026-10-07 10:00+05:30','2026-10-20 10:00+05:30','ACTIVE');

INSERT INTO bank.loan_disbursements (bank_id, disbursement_id, facility_id, amount_paise, requested_at, disbursed_at, status) VALUES
 ('meridian-demo','DB-0001','F-0001', 50000000,'2026-10-10 12:00+05:30',NULL,'REQUESTED'),
 ('meridian-demo','DB-0002','F-0002', 30000000,'2026-10-12 12:00+05:30',NULL,'REQUESTED'),
 ('meridian-demo','DB-0003','F-0003',900000000,'2026-10-15 12:00+05:30',NULL,'REQUESTED');

-- PP-0001 eligible with no charge (0.00); PP-0002 eligible with a INR 1,500 charge; PP-0003 not eligible (fixed rate).
INSERT INTO bank.loan_prepayments (bank_id, prepayment_id, facility_id, amount_paise, charge_paise, requested_at, status) VALUES
 ('meridian-demo','PP-0001','F-0001',10000000,     0,'2026-11-20 10:00+05:30','REQUESTED'),
 ('meridian-demo','PP-0002','F-0001', 5000000,150000,'2026-11-25 10:00+05:30','REQUESTED'),
 ('meridian-demo','PP-0003','F-0002', 5000000,200000,'2026-11-25 10:00+05:30','REQUESTED');

-- F-0001: all three documents, KFS before execution. F-0002: agreement omits prepayment terms, no KFS.
-- F-0003: nothing provided yet.
INSERT INTO bank.loan_disclosures (bank_id, disclosure_id, facility_id, document_type, prepayment_terms_included, provided_at) VALUES
 ('meridian-demo','LD-0001','F-0001','KFS',            true, '2026-10-08 10:00+05:30'),
 ('meridian-demo','LD-0002','F-0001','SANCTION_LETTER',true, '2026-10-05 10:00+05:30'),
 ('meridian-demo','LD-0003','F-0001','LOAN_AGREEMENT', true, '2026-10-10 10:00+05:30'),
 ('meridian-demo','LD-0004','F-0002','SANCTION_LETTER',true, '2026-10-05 10:00+05:30'),
 ('meridian-demo','LD-0005','F-0002','LOAN_AGREEMENT', false,'2026-10-12 10:00+05:30');
