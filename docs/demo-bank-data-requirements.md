# Demo bank data requirements for CMA and REA

## What to build

Build a versioned **control library** for the Compliance Mapping Agent (CMA), plus a documented **operational data model** for the Rule Engineering Agent (REA). The control library lets CMA decide what the bank already covers. The operational model gives bank-mapped draft rules concrete inputs such as a facility type, notice date, or fee amount.

This report distinguishes the repository's current PostgreSQL contract from proposed demo fields. It is based on the active checkout's migration and agent code. The proposed operational tables are a design for the demo team.

## 1. CMA requires the bank’s policies and implemented controls

CMA retrieves versioned policy and SOP clauses through BM25 and semantic search. It expands matching clauses with hierarchy and cross-references and retrieves executable rules linked to the hits. CMA uses that evidence to classify each obligation as `COVERED`, `PARTIAL`, or `NEW`. Its existing classification checks require active business-rule evidence for `COVERED`.

### Required PostgreSQL contract

All tables below are in the `bank` schema. Unqualified IDs in multi-bank tables are scoped by `bank_id`.

| Table | Exact fields and types | What to populate |
| --- | --- | --- |
| `repository_identity` | `project_ref text` | One row identifying the synthetic database project. The connection validates it. |
| `profiles` | `id text`, `name text`, `profile jsonb` | Stable bank ID matching `CMA_BANK_ID`. Include fictional bank category, channels, products and payment rails in the profile JSON when useful. This descriptive JSON does not automatically prove rule coverage. |
| `departments` | `bank_id text`, `id text`, `name text` | Teams such as Lending Operations, Payments Operations and Compliance. |
| `systems` | `bank_id text`, `id text`, `department_id text`, `name text` | Stable system ID and its owning department. Use system names that explain what the control actually operates on. |
| `documents` | `bank_id text`, `id text`, `kind text` | A stable internal document ID. Allowed kinds are `policy` and `sop`. |
| `versions` | `bank_id text`, `document_id text`, `version integer`, `title text`, `effective_from date`, `effective_to date nullable`, `digest text` | Title, applicability dates, and content fingerprint for each approved version. Use a null end date for an open-ended version. |
| `clauses` | `bank_id text`, `document_id text`, `version integer`, `id text`, `parent_id text nullable`, `heading text`, `body text`, `conditions text[]`, `exceptions text[]`, generated `search tsvector` | One meaningful clause per row. Put the actual control wording, actors, scope, thresholds and units in the heading or body. Preserve limitations and exceptions in their arrays. Use empty arrays where appropriate. PostgreSQL derives the keyword index from heading and body. |
| `clause_refs` | `bank_id text`, `document_id text`, `version integer`, `clause_id text`, `target_document text`, `target_version integer`, `target_clause text` | Exact versioned links to definitions, scope, exceptions and related procedures. |
| `rules` | `bank_id text`, `id text`, `version integer`, `system_id text`, `effective_from date`, `effective_to date nullable`, `definition jsonb` | Existing implemented controls only. Definition currently requires `field`, `op`, and `value`. Supported operators are `eq`, `lte`, `gte`. Ordered comparisons require a numeric value. |
| `rule_clauses` | `bank_id text`, `rule_id text`, `rule_version integer`, `document_id text`, `version integer`, `clause_id text` | Link each implemented rule version to the exact clause versions it enforces. Linked rules are retrieved through these joins. |
| `embeddings` | `digest text`, `model text`, `embedding vector` | Store a vector for the clause content under the embedding identity used at runtime. |
| `clause_embeddings` | `bank_id text`, `document_id text`, `version integer`, `clause_id text`, `digest text`, `model text` | Connect each indexed clause version to its content vector. Rebuild through the repository ingestion path when clause text or embedding configuration changes. |

### What good evidence looks like

- A policy clause says which transaction, borrower or facility it covers and what action the bank takes. A child clause or linked SOP supplies deadlines, exceptions and escalation steps.
- The executable control records the implemented predicate and owning system. An example definition is `{"field":"amount_inr","op":"lte","value":100000}`. That proves an amount cap when relevant. It cannot establish a beneficiary name look-up capability.
- For a gap demo, seed a relevant control with limited scope, an expired version, or a genuine omission. Keep expected CMA classifications in the isolated `bank_evaluation.scenarios` fixtures. Keep search evidence representative of what the fictional bank implements.
- Seed cases around the demo circulars. Use at least one complete policy and rule match, one control missing a material condition or channel, and one obligation with no material existing control.

## 2. REA requires data fields for bank-mapped drafts

The selected-obligation `NEW` workflow sends the obligation statement to the model directly. It proposes synthetic field names and test cases and can execute supported comparisons and field-to-output mappings against fixtures. Your teammates can demo this route before populating operational tables.

The bank-mapped path, including selected `PARTIAL` obligations and the batch REA path, reads PostgreSQL column names and types from `information_schema.columns` for the `bank` schema. It reads foreign keys from `pg_constraint` and resolves CMA’s exact rule references against `bank.rules` using `bank_id`, rule ID and rule version. REA receives the original obligation and regulatory lineage through the existing handoff and artifact flow.

### Fields the current bank-mapped evaluator can use

- Use qualified names such as `loan_facilities.facility_type`. Declare the real meaning, allowed values, units and null behavior in a field dictionary.
- The current registry supports PostgreSQL `text`, `character varying`, `boolean`, `smallint`, `integer`, `bigint`, `numeric`, `real` and `double precision`. REA discovers other column types, but its current validator does not register `date`, timestamps, UUIDs, arrays or JSONB as executable fields.
- The bank-mapped evaluator runs synthetic fixtures using comparisons and AND/OR conditions with block or alert actions. It does not query live transaction rows during testing. Field-to-field date comparisons, date arithmetic, aggregations and payment execution require additional evaluator support. If the demo bank supplies precomputed facts, document their source and derivation. A test against a boolean derived from a deadline validates the decision given that fact.
- Use existing rule definitions as concrete lineage for a partial match. Keep candidate rule versions in the agent’s registry. Keep existing bank rules immutable during draft generation.

### Proposed operational tables and fields

These are suggested demo surfaces under `bank`. Use `bank_id text` on every operational table, stable synthetic IDs, foreign keys scoped by bank, `timestamptz` for event timestamps, `date` for business dates, and `numeric(18,2)` for INR amounts. Preserve raw values even if the current evaluator can only use a subset.

| Area | Proposed table and fields | Cases the data should support |
| --- | --- | --- |
| Borrowers and accounts | `customers(customer_id text, customer_segment text, is_individual boolean, is_mse boolean)`; `accounts(account_id text, customer_id text, account_type text, status text, currency text)` | Individual versus business or MSE, product eligibility, and account linkage. Use fictional identifiers. |
| Loans and prepayment | `loan_facilities(facility_id text, customer_id text, facility_type text, loan_purpose text, rate_type text, sanction_amount_inr numeric, sanctioned_on date, renewed_on date, contractual_due_on date)`; `loan_events(event_id text, facility_id text, event_type text, event_at timestamptz, notice_received_on date, required_notice_days integer, closed_on date, prepaid_amount_inr numeric, charge_amount_inr numeric, charge_initiated_by text)` | Fixed or floating rate, threshold boundaries, early closure, notice given in time, closure on due date, and charges initiated by the bank. |
| Disbursement and interest | `loan_disbursements(disbursement_id text, facility_id text, disbursement_method text, cheque_issued_on date, cheque_handed_over_on date, funds_made_available_on date, interest_accrual_start_on date, advance_instalments_collected integer, principal_used_for_interest_inr numeric)` | Cheque issued earlier than handover, an electronic transfer out of scope, missing handover evidence, and interest calculated on the correct principal. |
| Payments and reversals | `payment_transactions(transaction_id text, remitter_account_id text, payment_rail text, channel text, is_on_us boolean, transaction_at timestamptz, amount_inr numeric, debit_status text, beneficiary_credit_status text, merchant_confirmation_status text, failure_reason text, failed_at timestamptz)`; `payment_reversals(reversal_id text, transaction_id text, reversed_at timestamptz, reversed_amount_inr numeric, reversal_status text)` | On-us versus off-us, debited but not credited, absent merchant confirmation, on-time reversal, late reversal, and missing reversal. |
| Compensation and reporting | `compensation_payments(compensation_id text, transaction_id text, paid_at timestamptz, amount_inr numeric, status text)`; `fraud_claims(claim_id text, transaction_id text, quarter_end date, claim_ref text, submitted_at timestamptz, reimbursement_claimed_inr numeric, recovered_inr numeric, audit_verified boolean)` | No compensation, underpayment, correct payment, recovery after payment, and duplicate quarterly claims. Document the calculation basis and rates in policy or regulatory evidence. |
| Disclosures | `loan_disclosures(disclosure_id text, facility_id text, document_type text, document_version text, disclosed_at timestamptz, prepayment_charge_disclosed boolean, disclosed_charge_amount_inr numeric)` | Sanction letter, agreement and KFS coverage, missing required disclosure, and fee inconsistent with disclosed terms. |

### Add an operational field dictionary

For each field capture `table_name`, `column_name`, `business_definition`, `data_type`, `nullable`, `allowed_values`, `unit`, `timezone_or_calendar`, `owner_system_id`, and `derivation` for computed facts. For example, define whether `cheque_handed_over_on` means handover to the borrower or cheque clearing. For due dates, specify which event starts the clock and whether the period uses calendar or business days. REA currently reads names, types and relationships. Passing dictionary descriptions to the model would be a separate integration.

## 3. Delivery and verification checklist

1. Apply the existing bank migration to the dedicated synthetic bank project. Use independent `BANK_PROJECT_REF` and `BANK_DATABASE_URL` settings with a read-only agent login, certificate verification, and access to the relevant `bank` tables.
2. Load the bank profile, departments and systems. Ingest versioned policies, indexed clauses, linked operational rules and embeddings. Set `CMA_BANK_ID` to the exact profile ID and align stored embeddings with the configured model identity and dimension.
3. Verify a known clause is returned with its clause ID, version and body. Verify an active linked rule appears with its rule ID, version and system. Verify an expired control and another bank’s rows cannot be treated as current evidence.
4. Add operational schema and synthetic scenarios for the chosen demo first. Start with cheque handover, prepayment disclosure and failed-payment reversal. Include success, outside scope, exactly at a boundary, beyond the boundary and missing data.
5. Verify REA can see the qualified operational columns and relevant rule version. In the test workspace, inspect the draft, run fixtures and compare actual results to expected values. Treat synthetic execution as a test of candidate logic. Demo-bank system integration and live enforcement are separate validation steps.

### Repository sources

- [Bank schema](../bank_repository/migrations/001.sql) and [dataset models](../bank_repository/models.py)
- [CMA classification](../agents/cma_agent/service.py) and [hybrid retrieval](../agents/cma_agent/retrieval.py)
- [REA data retrieval](../agents/rea_agent/runtime.py) and [REA engineering and tests](../agents/rea_agent/engineering.py)
- [Bank connection and identity checks](../bank_repository/connection.py) and [environment template](../bank_repository/bank.env.example)
