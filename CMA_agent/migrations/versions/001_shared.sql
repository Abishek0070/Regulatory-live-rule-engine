CREATE SCHEMA banking;
CREATE ROLE prism_shared_reader NOLOGIN;
GRANT USAGE ON SCHEMA banking TO prism_shared_reader;
CREATE TABLE banking.reader_scope (login name PRIMARY KEY, tenant_id text NOT NULL);
GRANT SELECT ON banking.reader_scope TO prism_shared_reader;
ALTER TABLE banking.reader_scope ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_scope ON banking.reader_scope FOR SELECT USING (login = session_user);
CREATE TABLE banking.documents (
  tenant_id text NOT NULL,
  document_id text,
  document_version integer CHECK(document_version > 0),
  document_title text NOT NULL,
  document_reference text NOT NULL,
  issuing_authority text NOT NULL,
  document_type text NOT NULL,
  publication_date date NOT NULL,
  effective_date date NOT NULL,
  document_content text NOT NULL,
  document_status text NOT NULL,
  document_checksum text NOT NULL,
  document_uri text NOT NULL,
  PRIMARY KEY (tenant_id,document_id,document_version)
);
ALTER TABLE banking.documents ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped_read ON banking.documents FOR SELECT TO prism_shared_reader USING (tenant_id = (SELECT tenant_id FROM banking.reader_scope WHERE login = session_user));
GRANT SELECT ON banking.documents TO prism_shared_reader;
CREATE TABLE banking.clauses (
  tenant_id text NOT NULL,
  document_id text,
  document_version integer,
  clause_id text,
  clause_title text NOT NULL,
  clause_content text NOT NULL,
  PRIMARY KEY (tenant_id,document_id,document_version,clause_id),
  FOREIGN KEY (tenant_id,document_id,document_version) REFERENCES banking.documents (tenant_id,document_id,document_version)
);
ALTER TABLE banking.clauses ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped_read ON banking.clauses FOR SELECT TO prism_shared_reader USING (tenant_id = (SELECT tenant_id FROM banking.reader_scope WHERE login = session_user));
GRANT SELECT ON banking.clauses TO prism_shared_reader;
CREATE TABLE banking.policies (
  tenant_id text NOT NULL,
  policy_id text,
  policy_name text NOT NULL,
  PRIMARY KEY (tenant_id,policy_id)
);
ALTER TABLE banking.policies ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped_read ON banking.policies FOR SELECT TO prism_shared_reader USING (tenant_id = (SELECT tenant_id FROM banking.reader_scope WHERE login = session_user));
GRANT SELECT ON banking.policies TO prism_shared_reader;
CREATE TABLE banking.policy_versions (
  tenant_id text NOT NULL,
  policy_id text,
  policy_version text,
  policy_description text NOT NULL,
  policy_status text NOT NULL,
  document_id text NOT NULL,
  document_version integer NOT NULL,
  effective_from date NOT NULL,
  effective_to date CHECK(effective_to > effective_from),
  updated_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id,policy_id,policy_version),
  FOREIGN KEY (tenant_id,policy_id) REFERENCES banking.policies (tenant_id,policy_id),
  FOREIGN KEY (tenant_id,document_id,document_version) REFERENCES banking.documents (tenant_id,document_id,document_version)
);
ALTER TABLE banking.policy_versions ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped_read ON banking.policy_versions FOR SELECT TO prism_shared_reader USING (tenant_id = (SELECT tenant_id FROM banking.reader_scope WHERE login = session_user));
GRANT SELECT ON banking.policy_versions TO prism_shared_reader;
CREATE TABLE banking.sections (
  tenant_id text NOT NULL,
  policy_id text,
  policy_version text,
  policy_section_id text,
  section_title text NOT NULL,
  section_content text NOT NULL,
  PRIMARY KEY (tenant_id,policy_id,policy_version,policy_section_id),
  FOREIGN KEY (tenant_id,policy_id,policy_version) REFERENCES banking.policy_versions (tenant_id,policy_id,policy_version)
);
ALTER TABLE banking.sections ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped_read ON banking.sections FOR SELECT TO prism_shared_reader USING (tenant_id = (SELECT tenant_id FROM banking.reader_scope WHERE login = session_user));
GRANT SELECT ON banking.sections TO prism_shared_reader;
CREATE TABLE banking.obligations (
  tenant_id text NOT NULL,
  obligation_id text,
  document_id text NOT NULL,
  document_version integer NOT NULL,
  clause_id text NOT NULL,
  description text NOT NULL,
  PRIMARY KEY (tenant_id,obligation_id),
  FOREIGN KEY (tenant_id,document_id,document_version,clause_id) REFERENCES banking.clauses (tenant_id,document_id,document_version,clause_id),
  UNIQUE(tenant_id,obligation_id,document_id,document_version,clause_id)
);
ALTER TABLE banking.obligations ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped_read ON banking.obligations FOR SELECT TO prism_shared_reader USING (tenant_id = (SELECT tenant_id FROM banking.reader_scope WHERE login = session_user));
GRANT SELECT ON banking.obligations TO prism_shared_reader;
CREATE TABLE banking.rules (
  tenant_id text NOT NULL,
  rule_id text,
  rule_version integer CHECK(rule_version > 0),
  rule_name text NOT NULL,
  rule_description text NOT NULL,
  business_purpose text NOT NULL,
  rule_status text NOT NULL,
  rule_dsl jsonb NOT NULL CHECK(jsonb_typeof(rule_dsl)='object'),
  conditions_summary text NOT NULL,
  actions_summary text NOT NULL,
  policy_id text NOT NULL,
  policy_version text NOT NULL,
  policy_section_id text NOT NULL,
  obligation_id text NOT NULL,
  document_id text NOT NULL,
  document_version integer NOT NULL,
  clause_id text NOT NULL,
  effective_from date NOT NULL,
  effective_to date CHECK(effective_to > effective_from),
  parent_rule_id text,
  parent_version integer,
  change_reason text NOT NULL,
  checksum text NOT NULL,
  created_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id,rule_id,rule_version),
  FOREIGN KEY (tenant_id,policy_id,policy_version,policy_section_id) REFERENCES banking.sections (tenant_id,policy_id,policy_version,policy_section_id),
  FOREIGN KEY (tenant_id,obligation_id,document_id,document_version,clause_id) REFERENCES banking.obligations (tenant_id,obligation_id,document_id,document_version,clause_id),
  CHECK ((parent_rule_id IS NULL) = (parent_version IS NULL)),
  FOREIGN KEY(tenant_id,parent_rule_id,parent_version) REFERENCES banking.rules
);
ALTER TABLE banking.rules ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped_read ON banking.rules FOR SELECT TO prism_shared_reader USING (tenant_id = (SELECT tenant_id FROM banking.reader_scope WHERE login = session_user));
GRANT SELECT ON banking.rules TO prism_shared_reader;
CREATE TABLE banking.datasets (
  tenant_id text NOT NULL,
  dataset_id text,
  dataset_version integer,
  generation_seed integer NOT NULL,
  checksum text NOT NULL,
  PRIMARY KEY (tenant_id,dataset_id,dataset_version)
);
ALTER TABLE banking.datasets ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped_read ON banking.datasets FOR SELECT TO prism_shared_reader USING (tenant_id = (SELECT tenant_id FROM banking.reader_scope WHERE login = session_user));
GRANT SELECT ON banking.datasets TO prism_shared_reader;
CREATE TABLE banking.transactions (
  tenant_id text NOT NULL,
  dataset_id text,
  dataset_version integer,
  transaction_id text,
  customer_id text NOT NULL,
  account_id text NOT NULL,
  transaction_amount numeric(18,2) NOT NULL,
  currency text NOT NULL,
  transaction_type text NOT NULL,
  transaction_channel text NOT NULL,
  transaction_timestamp timestamptz NOT NULL,
  source_account text NOT NULL,
  destination_account text NOT NULL,
  country text NOT NULL,
  risk_category text NOT NULL,
  pan_verified boolean NOT NULL,
  expected_outcome text NOT NULL,
  PRIMARY KEY (tenant_id,dataset_id,dataset_version,transaction_id),
  FOREIGN KEY (tenant_id,dataset_id,dataset_version) REFERENCES banking.datasets (tenant_id,dataset_id,dataset_version)
);
ALTER TABLE banking.transactions ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped_read ON banking.transactions FOR SELECT TO prism_shared_reader USING (tenant_id = (SELECT tenant_id FROM banking.reader_scope WHERE login = session_user));
GRANT SELECT ON banking.transactions TO prism_shared_reader;
CREATE TABLE banking.fields (
  tenant_id text NOT NULL,
  field_id text,
  schema_version integer,
  is_active boolean NOT NULL,
  field_name text NOT NULL,
  data_type text NOT NULL,
  description text NOT NULL,
  allowed_operators jsonb NOT NULL,
  sensitivity_level text NOT NULL,
  PRIMARY KEY (tenant_id,field_id,schema_version)
);
ALTER TABLE banking.fields ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped_read ON banking.fields FOR SELECT TO prism_shared_reader USING (tenant_id = (SELECT tenant_id FROM banking.reader_scope WHERE login = session_user));
GRANT SELECT ON banking.fields TO prism_shared_reader;
CREATE TABLE banking.operators (
  tenant_id text NOT NULL,
  operator_id text,
  registry_version integer,
  is_active boolean NOT NULL,
  operator_name text NOT NULL,
  supported_data_types jsonb NOT NULL,
  parameter_schema jsonb NOT NULL,
  PRIMARY KEY (tenant_id,operator_id,registry_version)
);
ALTER TABLE banking.operators ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped_read ON banking.operators FOR SELECT TO prism_shared_reader USING (tenant_id = (SELECT tenant_id FROM banking.reader_scope WHERE login = session_user));
GRANT SELECT ON banking.operators TO prism_shared_reader;
CREATE TABLE banking.actions (
  tenant_id text NOT NULL,
  action_id text,
  registry_version integer,
  is_active boolean NOT NULL,
  action_name text NOT NULL,
  description text NOT NULL,
  parameter_schema jsonb NOT NULL,
  supported_rule_types jsonb NOT NULL,
  PRIMARY KEY (tenant_id,action_id,registry_version)
);
ALTER TABLE banking.actions ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped_read ON banking.actions FOR SELECT TO prism_shared_reader USING (tenant_id = (SELECT tenant_id FROM banking.reader_scope WHERE login = session_user));
GRANT SELECT ON banking.actions TO prism_shared_reader;
CREATE TABLE banking.chunks (
  tenant_id text NOT NULL,
  chunk_id text,
  source_kind text NOT NULL,
  source_key jsonb NOT NULL,
  source_checksum text NOT NULL,
  content text NOT NULL,
  embedding vector(384) NOT NULL,
  embedding_revision text NOT NULL,
  lexemes tsvector GENERATED ALWAYS AS (to_tsvector('simple',content)) STORED,
  PRIMARY KEY (tenant_id,chunk_id)
);
ALTER TABLE banking.chunks ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped_read ON banking.chunks FOR SELECT TO prism_shared_reader USING (tenant_id = (SELECT tenant_id FROM banking.reader_scope WHERE login = session_user));
GRANT SELECT ON banking.chunks TO prism_shared_reader;
CREATE INDEX chunks_lexical ON banking.chunks USING gin(lexemes);
