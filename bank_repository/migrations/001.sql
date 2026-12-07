CREATE SCHEMA bank;
CREATE SCHEMA bank_evaluation;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;
CREATE TABLE bank.repository_identity (project_ref text PRIMARY KEY);
CREATE TABLE bank.profiles(id text PRIMARY KEY, name text NOT NULL, profile jsonb NOT NULL);
CREATE TABLE bank.departments(bank_id text REFERENCES bank.profiles, id text, name text NOT NULL, PRIMARY KEY(bank_id,id));
CREATE TABLE bank.systems(bank_id text, id text, department_id text NOT NULL, name text NOT NULL,
 PRIMARY KEY(bank_id,id), FOREIGN KEY(bank_id,department_id) REFERENCES bank.departments);
CREATE TABLE bank.documents(bank_id text REFERENCES bank.profiles,id text,kind text NOT NULL CHECK(kind IN ('policy','sop')),
 PRIMARY KEY(bank_id,id));
CREATE TABLE bank.versions(bank_id text, document_id text, version integer CHECK(version>0),
 title text NOT NULL, effective_from date NOT NULL, effective_to date, digest text NOT NULL,
 PRIMARY KEY(bank_id,document_id,version), FOREIGN KEY(bank_id,document_id) REFERENCES bank.documents,
 CHECK(effective_to IS NULL OR effective_to>effective_from));
CREATE TABLE bank.clauses(bank_id text,document_id text,version integer,id text,parent_id text,
 heading text NOT NULL, body text NOT NULL, conditions text[] NOT NULL, exceptions text[] NOT NULL,
 search tsvector GENERATED ALWAYS AS (to_tsvector('english'::regconfig,heading||' '||body)) STORED,
 PRIMARY KEY(bank_id,document_id,version,id),
 FOREIGN KEY(bank_id,document_id,version) REFERENCES bank.versions,
 FOREIGN KEY(bank_id,document_id,version,parent_id) REFERENCES bank.clauses DEFERRABLE INITIALLY DEFERRED);
CREATE INDEX bank_clause_search ON bank.clauses USING gin(search);
CREATE TABLE bank.clause_refs(bank_id text,document_id text,version integer,clause_id text,
 target_document text,target_version integer,target_clause text,
 PRIMARY KEY(bank_id,document_id,version,clause_id,target_document,target_version,target_clause),
 FOREIGN KEY(bank_id,document_id,version,clause_id) REFERENCES bank.clauses DEFERRABLE INITIALLY DEFERRED,
 FOREIGN KEY(bank_id,target_document,target_version,target_clause) REFERENCES bank.clauses DEFERRABLE INITIALLY DEFERRED);
CREATE TABLE bank.embeddings(digest text, model text, embedding extensions.vector NOT NULL,
 PRIMARY KEY(digest,model));
CREATE TABLE bank.clause_embeddings(bank_id text,document_id text,version integer,clause_id text,digest text,model text,
 PRIMARY KEY(bank_id,document_id,version,clause_id,model),
 FOREIGN KEY(bank_id,document_id,version,clause_id) REFERENCES bank.clauses,
 FOREIGN KEY(digest,model) REFERENCES bank.embeddings);
CREATE TABLE bank.rules(bank_id text,id text,version integer CHECK(version>0),system_id text NOT NULL,
 effective_from date NOT NULL,effective_to date, definition jsonb NOT NULL,
 PRIMARY KEY(bank_id,id,version), FOREIGN KEY(bank_id,system_id) REFERENCES bank.systems,
 CHECK(effective_to IS NULL OR effective_to>effective_from),
 CHECK(jsonb_typeof(definition)='object' AND definition ?& array['field','op','value']
 AND definition->>'op' IN ('eq','lte','gte') AND jsonb_typeof(definition->'field')='string'
 AND (definition->>'op'='eq' OR jsonb_typeof(definition->'value')='number')));
CREATE TABLE bank.rule_clauses(bank_id text, rule_id text, rule_version integer,document_id text,version integer,clause_id text,
 PRIMARY KEY(bank_id,rule_id,rule_version,document_id,version,clause_id),
 FOREIGN KEY(bank_id,rule_id,rule_version) REFERENCES bank.rules,
 FOREIGN KEY(bank_id,document_id,version,clause_id) REFERENCES bank.clauses);
CREATE TABLE bank_evaluation.scenarios(bank_id text REFERENCES bank.profiles,id text, scenario jsonb NOT NULL,PRIMARY KEY(bank_id,id));
CREATE ROLE synthetic_bank_reader NOLOGIN;
CREATE ROLE synthetic_bank_ingestor NOLOGIN;
REVOKE ALL ON SCHEMA bank,bank_evaluation FROM PUBLIC,anon,authenticated;
GRANT USAGE ON SCHEMA bank,extensions TO synthetic_bank_reader,synthetic_bank_ingestor;
GRANT USAGE ON SCHEMA bank_evaluation TO synthetic_bank_ingestor;
GRANT SELECT ON ALL TABLES IN SCHEMA bank TO synthetic_bank_reader,synthetic_bank_ingestor;
GRANT INSERT ON bank.profiles,bank.departments,bank.systems,bank.documents,bank.versions,bank.clauses,
 bank.clause_refs,bank.embeddings,bank.clause_embeddings,bank.rules,bank.rule_clauses TO synthetic_bank_ingestor;
GRANT SELECT,INSERT ON bank_evaluation.scenarios TO synthetic_bank_ingestor;
