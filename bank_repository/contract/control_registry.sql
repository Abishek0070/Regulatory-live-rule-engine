-- PRISM P3: register the nine existing controls in bank_assurance.control_implementations, all PENDING.
-- Run after migrations 002-004 and after the control library holds these rule versions, as a login
-- holding bank_controls_admin:
--   psql "$BANK_CONTROLS_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/contract/control_registry.sql
-- Every row references an exact bank.rules version, so the script fails instead of guessing if a version
-- differs from the one listed here.
--
-- Source (2026-12-12): the bank's live export, bank_repository/contract/demo-bank-rules-export.json (sha256
-- 9d1e3e017cac020b8c53d0a6660cee0ba3aef9765a3a00aca78e81a937fbf9d5), verified by deploy/bank/verify_export.py
-- (report: demo-bank-rules-export.report.json). definition_sha256 is REA's parent checksum,
-- sha256(canonical(definition)), with canonical as in agents/rea_agent/engineering.py. The four controls that are also
-- in bank_repository/demo.json have the same definitions and hashes as that fixture; the five formerly user-reported
-- controls now carry their exported definitions and hashes.
--
-- A rule stored in bank.rules is not thereby enforced. This registry keeps three states apart:
--   * the stored definition (what this file pins by version and hash);
--   * PENDING / IMPLEMENTED: a control becomes IMPLEMENTED only with confirmed scope, a governed baseline, bank
--     execution evidence and independent verification (the CHECK in migration 004);
--   * IN_FORCE: what ARA put in force on a bank instance through a signed release (ARA's in-force record), which
--     this registry does not record.
-- Scope statements quote the exported clauses. Where a derived view could not follow a clause from the data the bank
-- records, the statement says so and the control stays PENDING (docs/bank-rules-export-verification.md section 4).
-- Pre-deployment hardening corrected what the bank's own data settles (the sanction date, the buffer-calculation
-- condition); nothing the bank has not decided is assumed.

DO $guard$ BEGIN
  IF to_regclass('bank_assurance.control_implementations') IS NULL THEN
    RAISE EXCEPTION 'control registry requires bank migration 004';
  END IF;
END $guard$;

INSERT INTO bank_assurance.control_implementations
 (bank_id, rule_id, rule_version, definition_source, definition_sha256, operation, scope_statement, status, pending_reason)
VALUES
 ('meridian-demo','mobile-cap',1,'LIVE_EXPORT','f210251053e3ec4600850bf7b6949917a5d5593c99964a2141a1a8a3e49f688b',
  'payment.release',
  'TRANSFER v2 limits (parent: scope): retail domestic mobile transfers, configured cap INR 100,000 (amount_inr <= 100000). Exception: branch transfers use separate controls. Fields: customers.segment = RETAIL, payments.origin_channel = MOBILE, payments.transaction_scope = DOMESTIC, payments.amount_inr.',
  'PENDING','Definition verified against the live export (same hash as the repository fixture); scope confirmation and baseline rule (P4); bank execution evidence (P6); independent verification. Overlaps channel-cap (D12).'),
 ('meridian-demo','channel-cap',1,'LIVE_EXPORT','926c05a2839175eeba9c6111b7e9e60452961bb486a08e80c04239892de75ed2',
  'payment.release',
  'CHANNEL-SOP v1 cap: the channel processor applies a separate cap of INR 75,000 to domestic mobile transfers (amount_inr <= 75000). No retail qualifier. Fields: payments.origin_channel = MOBILE, payments.transaction_scope = DOMESTIC, payments.amount_inr.',
  'PENDING','Definition verified against the live export (same hash as the repository fixture); scope confirmation and baseline rule (P4); bank execution evidence (P6); independent verification. Overlaps mobile-cap (D12).'),
 ('meridian-demo','pre-release',1,'LIVE_EXPORT','c57767017ffd2d4976f5f9db193ccf6574c9b688751535ca41db5501eb9784b4',
  'payment.release',
  'SCREEN v1 check: domestic transfers must be screened before release (screened = true). Fields: payments.transaction_scope = DOMESTIC, payments.screened.',
  'PENDING','Definition verified against the live export (same hash as the repository fixture); scope confirmation and baseline rule (P4); bank execution evidence (P6); independent verification.'),
 ('meridian-demo','ack-days',1,'LIVE_EXPORT','03a800330e932444b29a3ad081e65a7996e5a290051207c7dde62d82b7093c7a',
  'dispute.ack_sla',
  'DISPUTE v1 ack: acknowledge each card dispute within two business days (ack_days <= 2). Field: card_dispute_sla.ack_days.',
  'PENDING','Definition verified against the live export (same hash as the repository fixture); scope confirmation and baseline rule (P4); bank execution evidence (P6); independent verification.'),
 ('meridian-demo','grievance-ack',1,'LIVE_EXPORT','f5f8c8d0e0e82395f0cce14302970adb069b67c34aece2ade48bbaff654dec59',
  'grievance.sla',
  'GRIEVANCE v1 ack (parent: scope, text not exported): acknowledge retail complaints within one business day of receipt (ack_business_days <= 1). Condition: a complaint ticket has been opened. Fields: grievance_sla.customer_segment = RETAIL, grievance_sla.ack_business_days.',
  'PENDING','Definition verified against the live export; parent clause and document metadata not exported; business days use the provisional synthetic calendar (D9); scope confirmation and baseline rule (P4); bank execution evidence (P6); independent verification.'),
 ('meridian-demo','grievance-escalation',1,'LIVE_EXPORT','fbe003b45a798a0b37a7d8e41f65713d34a44854a06b6657c02d7a8cd9c42ad9',
  'grievance.sla',
  'GRIEVANCE v1 escalation (parent: scope, text not exported): escalate unresolved high-priority complaints to the service duty manager within two business days (escalation_business_days <= 2). Condition: the complaint is marked high priority and remains unresolved. The escalation target (service duty manager) is not modelled. Fields: grievance_sla.escalation_applicable, grievance_sla.escalation_business_days.',
  'PENDING','Definition verified against the live export; parent clause and document metadata not exported; escalation target not modelled; provisional calendar (D9); scope confirmation and baseline rule (P4); bank execution evidence (P6); independent verification.'),
 ('meridian-demo','liquidity-reviewed',1,'LIVE_EXPORT','51443a36272d2341c153f4683f00e84c6aefee27143c93248c7d48a97c01fe52',
  'liquidity.daily_review',
  'LIQUIDITY v1 review (parent: scope, text not exported): record treasury review of the daily liquidity buffer before the end of the same business day (reviewed_same_business_day = true). Condition: a daily buffer calculation exists. The derived view returns NULL (unknown, never false) for a date with no recorded calculation; this schema records a calculation only with its review, so a calculation that was never reviewed cannot be told apart from no calculation. Whether a missing calculation is a breach is a separate, undecided bank control. Field: liquidity_review_status.reviewed_same_business_day.',
  'PENDING','Definition verified against the live export; a buffer calculation is not recorded apart from its review (bank decision: separate calculation record, and whether a missing calculation is a breach); parent clause and document metadata not exported; provisional calendar (D9); scope confirmation and baseline rule (P4); bank execution evidence (P6); independent verification.'),
 ('meridian-demo','prepayment-charge-block',1,'LIVE_EXPORT','c139ce0e85a1e16928dc74b73d024397638d531c04f87845cc143f0b179eb8b8',
  'loan.prepayment_charge',
  'PREPAY-DEMO v1 fee-block: the Loan Servicing Engine blocks pre-payment charges on floating-rate personal loans granted to individuals for non-business purposes; partial and full pre-payments, regardless of funding source or co-borrower status, no minimum lock-in, for loans sanctioned or renewed from 1 January 2026 (eligible_personal_floating_rate_prepayment_charge_inr = 0). The derived view applies the sanction date (from 2026-01-01, Asia/Kolkata); for a loan sanctioned earlier the charge is UNKNOWN (NULL in product scope) because the schema records no renewal date. Fields: prepayment_charge_check.charge_rule_applicable, prepayment_charge_check.eligible_personal_floating_rate_prepayment_charge_inr.',
  'PENDING','Definition verified against the live export; no renewal date is recorded (bank decision: renewal record and its source), so loans sanctioned before 2026-01-01 are unknown; Asia/Kolkata date convention to be confirmed by the bank; document metadata not exported; scope confirmation and baseline rule (P4); bank execution evidence (P6); independent verification.'),
 ('meridian-demo','prepayment-disclosure-check',1,'LIVE_EXPORT','57265466ce5a37ced3d8fa78116e16d87a5bb2c7aa21f91be6bc9f094b2f40ab',
  'loan.disbursement',
  'PREPAY-DEMO v1 disclosure: Loan Operations verifies disclosure of pre-payment charges in the sanction letter and the loan agreement (prepayment_terms_disclosed_in_sanction_and_agreement = true). The bank states the workflow has no Key Facts Statement check when required (a known gap; KFS fields are contracted for a future rule). Field: loan_disclosure_status.prepayment_terms_disclosed_in_sanction_and_agreement.',
  'PENDING','Definition verified against the live export; document metadata not exported; scope confirmation and baseline rule (P4); bank execution evidence (P6); independent verification.');
