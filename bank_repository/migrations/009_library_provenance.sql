-- PRISM bank migration 009 (additive): where each control-library record came from, kept apart from the library.
-- Requires 004. Apply once, in one transaction, as the migration administrator:
--   psql "$BANK_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f bank_repository/migrations/009_library_provenance.sql
--
-- The verified library records (bank.rules, versions, clauses, systems) are not edited. This table records which
-- of them the bank's live export (bank_repository/contract/demo-bank-rules-export.json) carries and which are
-- labelled placeholders (docs/bank-rules-export-verification.md section 3, tests/fixtures/bank_reported_controls.json).
-- Nothing here is a control decision: all nine controls stay PENDING in control_implementations.
DO $guard$ BEGIN
  IF to_regclass('bank_assurance.control_implementations') IS NULL THEN
    RAISE EXCEPTION 'bank migration 009 requires 004';
  END IF;
  IF to_regclass('bank_assurance.library_provenance') IS NOT NULL THEN
    RAISE EXCEPTION 'bank migration 009 is already applied';
  END IF;
END $guard$;

CREATE TABLE bank_assurance.library_provenance (
  bank_id text NOT NULL,
  object_kind text NOT NULL CHECK (object_kind IN ('RULE','SYSTEM','DOCUMENT_VERSION','CLAUSE')),
  object_id text NOT NULL,   -- RULE and SYSTEM: id; DOCUMENT_VERSION: DOCUMENT/version; CLAUSE: DOCUMENT/version/clause
  provenance text NOT NULL CHECK (provenance IN ('EXPORT_VERIFIED','SYNTHETIC_PLACEHOLDER','REPOSITORY_FIXTURE_UNCONFIRMED')),
  detail text NOT NULL,
  source text NOT NULL,
  PRIMARY KEY (bank_id, object_kind, object_id)
);

INSERT INTO bank_assurance.library_provenance (bank_id, object_kind, object_id, provenance, detail, source)
SELECT r.bank_id, 'RULE', r.id || '/' || r.version, 'EXPORT_VERIFIED',
       'Definition and sha256 verified against the bank''s live export (' || i.definition_sha256 || ')',
       'bank_repository/contract/demo-bank-rules-export.json (verify_export.py: VERIFIED)'
FROM bank.rules r JOIN bank_assurance.control_implementations i
  ON (i.bank_id, i.rule_id, i.rule_version) = (r.bank_id, r.id, r.version) WHERE i.definition_source = 'LIVE_EXPORT';

INSERT INTO bank_assurance.library_provenance (bank_id, object_kind, object_id, provenance, detail, source)
SELECT b.id, p.kind, p.object_id, p.provenance, p.detail, s.source FROM bank.profiles b,
LATERAL (VALUES
 ('SYSTEM','grievances','SYNTHETIC_PLACEHOLDER','name and department are not in the export'),
 ('SYSTEM','liquidity','SYNTHETIC_PLACEHOLDER','name and department are not in the export'),
 ('SYSTEM','loan-origination','SYNTHETIC_PLACEHOLDER','name and department are not in the export'),
 ('SYSTEM','loan-servicing','SYNTHETIC_PLACEHOLDER','name and department are not in the export'),
 ('DOCUMENT_VERSION','GRIEVANCE/1','SYNTHETIC_PLACEHOLDER','kind, title and version dates are not in the export'),
 ('DOCUMENT_VERSION','LIQUIDITY/1','SYNTHETIC_PLACEHOLDER','kind, title and version dates are not in the export'),
 ('DOCUMENT_VERSION','PREPAY-DEMO/1','SYNTHETIC_PLACEHOLDER','kind, title and version dates are not in the export'),
 ('CLAUSE','GRIEVANCE/1/scope','SYNTHETIC_PLACEHOLDER','text of the parent clause is not in the export'),
 ('CLAUSE','LIQUIDITY/1/scope','SYNTHETIC_PLACEHOLDER','text of the parent clause is not in the export'),
 ('CLAUSE','TRANSFER/2/scope','REPOSITORY_FIXTURE_UNCONFIRMED','text is the repository fixture''s; the export does not confirm it')
) AS p(kind, object_id, provenance, detail)
CROSS JOIN LATERAL (SELECT 'tests/fixtures/bank_reported_controls.json; docs/bank-rules-export-verification.md section 3' AS source) s
;

-- Every provenance row must name a record the library really holds (a typo would otherwise pass silently).
DO $check$ BEGIN
  IF (SELECT count(*) FROM bank_assurance.library_provenance WHERE object_kind='RULE') <> 9
     OR (SELECT count(*) FROM bank_assurance.library_provenance WHERE provenance <> 'EXPORT_VERIFIED') <> 10 THEN
    RAISE EXCEPTION 'expected 9 export-verified rules and 10 other provenance rows';
  END IF;
  IF EXISTS (SELECT FROM bank_assurance.library_provenance p WHERE object_kind='SYSTEM'
             AND NOT EXISTS (SELECT FROM bank.systems s WHERE (s.bank_id, s.id) = (p.bank_id, p.object_id)))
     OR EXISTS (SELECT FROM bank_assurance.library_provenance p WHERE object_kind='DOCUMENT_VERSION'
             AND NOT EXISTS (SELECT FROM bank.versions v WHERE (v.bank_id, v.document_id || '/' || v.version) = (p.bank_id, p.object_id)))
     OR EXISTS (SELECT FROM bank_assurance.library_provenance p WHERE object_kind='CLAUSE'
             AND NOT EXISTS (SELECT FROM bank.clauses c WHERE (c.bank_id, c.document_id || '/' || c.version || '/' || c.id) = (p.bank_id, p.object_id))) THEN
    RAISE EXCEPTION 'a provenance row names a library record that does not exist';
  END IF;
END $check$;

REVOKE ALL ON bank_assurance.library_provenance FROM PUBLIC, anon, authenticated;
GRANT SELECT ON bank_assurance.library_provenance TO bank_assurance_reader, bank_controls_admin;
