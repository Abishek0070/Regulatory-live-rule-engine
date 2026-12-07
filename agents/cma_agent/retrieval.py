from datetime import date
import json
from typing import Literal

from pydantic import BaseModel, Field

from bank_repository.connection import connect
from bank_repository.models import ClauseKey, Predicate, Profile, System
from bank_repository.providers import Embeddings


class Evidence(ClauseKey):
    title: str
    heading: str
    body: str
    conditions: list[str]
    exceptions: list[str]
    effective_from: date
    effective_to: date | None


class Match(BaseModel):
    evidence: Evidence
    context: list[Evidence]


class SearchResult(BaseModel):
    status: Literal["FOUND", "INSUFFICIENT_EVIDENCE"]
    matches: list[Match]


class Search(BaseModel):
    bank_id: str
    query: str = Field(min_length=1)
    as_of: date = Field(default_factory=date.today)
    kind: Literal["policy", "sop"] | None = None
    system_id: str | None = None
    limit: int = Field(default=5, ge=1, le=25)
    max_cosine_distance: float = Field(default=0.45, ge=0, le=2)


class LinkedRule(BaseModel):
    id: str
    version: int
    system_id: str
    effective_from: date
    effective_to: date | None
    definition: Predicate


_EVIDENCE = """SELECT c.document_id,c.version,c.id,v.title,c.heading,c.body,c.conditions,c.exceptions,
 v.effective_from,v.effective_to FROM bank.clauses c JOIN bank.versions v USING(bank_id,document_id,version)"""


def get_bank_profile(bank_id: str) -> Profile | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM bank.profiles WHERE id=%s",(bank_id,)).fetchone()
    return Profile.model_validate(row) if row else None


def get_banking_systems(bank_id: str) -> list[System]:
    with connect() as conn:
        rows = conn.execute("SELECT id,name,department_id FROM bank.systems WHERE bank_id=%s ORDER BY id",(bank_id,))
        return [System.model_validate(row) for row in rows]


def _clause(conn, bank_id, key):
    row = conn.execute(_EVIDENCE + " WHERE (c.bank_id,c.document_id,c.version,c.id)=(%s,%s,%s,%s)",
                       (bank_id,key.document_id,key.version,key.id)).fetchone()
    return Evidence.model_validate(row) if row else None


def get_clause(bank_id: str, key: ClauseKey) -> Evidence | None:
    with connect() as conn:
        return _clause(conn,bank_id,key)


def get_linked_rules(bank_id: str, key: ClauseKey, as_of: date) -> list[LinkedRule]:
    with connect() as conn:
        rows = conn.execute("""
            SELECT r.id,r.version,r.system_id,r.effective_from,r.effective_to,r.definition
            FROM bank.rule_clauses l JOIN bank.rules r
              ON (l.bank_id,l.rule_id,l.rule_version)=(r.bank_id,r.id,r.version)
            WHERE (l.bank_id,l.document_id,l.version,l.clause_id)=(%s,%s,%s,%s)
              AND r.effective_from<=%s AND (r.effective_to IS NULL OR r.effective_to>%s)
              AND NOT EXISTS (SELECT FROM bank.rules newer WHERE newer.bank_id=r.bank_id
                  AND newer.id=r.id AND newer.version>r.version AND newer.effective_from<=%s)
            ORDER BY r.id,r.version
        """,(bank_id,key.document_id,key.version,key.id,as_of,as_of,as_of))
        return [LinkedRule.model_validate(row) for row in rows]


def _context(conn, bank_id, key):
    rows = conn.execute("""
        WITH RECURSIVE parents AS (
            SELECT document_id,version,parent_id FROM bank.clauses
            WHERE (bank_id,document_id,version,id)=(%(bank)s,%(doc)s,%(version)s,%(id)s)
            UNION
            SELECT c.document_id,c.version,c.parent_id FROM bank.clauses c JOIN parents p
            ON (c.document_id,c.version,c.id)=(p.document_id,p.version,p.parent_id)
            WHERE c.bank_id=%(bank)s
        )
        SELECT document_id,version,parent_id AS id FROM parents WHERE parent_id IS NOT NULL
        UNION
        SELECT target_document,target_version,target_clause FROM bank.clause_refs
            WHERE (bank_id,document_id,version,clause_id)=(%(bank)s,%(doc)s,%(version)s,%(id)s)
        UNION
        SELECT document_id,version,id FROM bank.clauses
            WHERE (bank_id,document_id,version,parent_id)=(%(bank)s,%(doc)s,%(version)s,%(id)s)
        ORDER BY 1,2,3
    """,dict(bank=bank_id,doc=key.document_id,version=key.version,id=key.id))
    return [_clause(conn,bank_id,ClauseKey.model_validate(row)) for row in rows]


def search_policies(request: Search, embeddings: Embeddings | None = None, *, observe=None) -> SearchResult:
    provider = embeddings or Embeddings()
    if observe:
        observe('embedding')
    params = dict(bank=request.bank_id, query=request.query, as_of=request.as_of, kind=request.kind,
                  system=request.system_id, limit=request.limit, candidates=request.limit*4,
                  model=provider.identity, distance=request.max_cosine_distance,
                  vector=json.dumps(provider.embed_query(request.query)))
    if observe:
        observe('policy_retrieval')
    with connect() as conn:
        rows = conn.execute("""
            WITH current_versions AS (
              SELECT DISTINCT ON (document_id) * FROM bank.versions
              WHERE bank_id=%(bank)s AND effective_from<=%(as_of)s
              ORDER BY document_id,effective_from DESC,version DESC
            ), eligible AS (
              SELECT c.* FROM bank.clauses c JOIN current_versions v USING(bank_id,document_id,version)
              JOIN bank.documents d USING(bank_id)
              WHERE d.id=c.document_id AND (v.effective_to IS NULL OR v.effective_to>%(as_of)s)
                AND (%(kind)s::text IS NULL OR d.kind=%(kind)s)
                AND (%(system)s::text IS NULL OR EXISTS (
                  SELECT FROM bank.rule_clauses l JOIN bank.rules r
                    ON (l.bank_id,l.rule_id,l.rule_version)=(r.bank_id,r.id,r.version)
                  WHERE (l.bank_id,l.document_id,l.version,l.clause_id)=(c.bank_id,c.document_id,c.version,c.id)
                    AND r.system_id=%(system)s AND r.effective_from<=%(as_of)s
                    AND (r.effective_to IS NULL OR r.effective_to>%(as_of)s)
                    AND NOT EXISTS (SELECT FROM bank.rules newer WHERE newer.bank_id=r.bank_id
                      AND newer.id=r.id AND newer.version>r.version AND newer.effective_from<=%(as_of)s)))
            ), query_terms AS (
              SELECT DISTINCT lexeme FROM unnest(to_tsvector('english',%(query)s))
            ), term_counts AS (
              SELECT e.document_id,e.version,e.id,t.lexeme,cardinality(t.positions) AS tf
              FROM eligible e CROSS JOIN LATERAL unnest(e.search) t
            ), lengths AS (
              SELECT document_id,version,id,sum(tf) AS length FROM term_counts
              GROUP BY document_id,version,id
            ), corpus AS (
              SELECT count(*) AS n,avg(COALESCE(l.length,0)) AS avg_length
              FROM eligible e LEFT JOIN lengths l USING(document_id,version,id)
            ), query_hits AS (
              SELECT t.*,count(*) OVER (PARTITION BY t.lexeme) AS df
              FROM term_counts t JOIN query_terms q USING(lexeme)
            ), bm25 AS (
              SELECT h.document_id,h.version,h.id,
                     sum(ln(1 + (c.n-h.df+0.5)/(h.df+0.5))
                         * (h.tf*2.2)/(h.tf+1.2*(0.25+0.75*l.length/NULLIF(c.avg_length,0)))) AS score
              FROM query_hits h JOIN lengths l USING(document_id,version,id) CROSS JOIN corpus c
              GROUP BY h.document_id,h.version,h.id
              HAVING count(*)>=least(2,(SELECT count(*) FROM query_terms))
            ), lexical AS (
              SELECT document_id,version,id,row_number() OVER (ORDER BY score DESC,document_id,version,id) AS rank
              FROM bm25 ORDER BY rank LIMIT %(candidates)s
            ), distances AS (
              SELECT c.document_id,c.version,c.id,
                     e.embedding OPERATOR(extensions.<=>) %(vector)s::extensions.vector AS distance
              FROM eligible c JOIN bank.clause_embeddings ce
                ON (c.bank_id,c.document_id,c.version,c.id)=(ce.bank_id,ce.document_id,ce.version,ce.clause_id)
              JOIN bank.embeddings e USING(digest,model) WHERE ce.model=%(model)s
            ), dense AS (
              SELECT document_id,version,id,row_number() OVER (ORDER BY distance,document_id,version,id) AS rank
              FROM distances WHERE distance<=%(distance)s ORDER BY rank LIMIT %(candidates)s
            )
            SELECT document_id,version,id FROM (SELECT * FROM lexical UNION ALL SELECT * FROM dense) ranks
            GROUP BY document_id,version,id ORDER BY sum(1.0/(60+rank)) DESC,document_id,version,id LIMIT %(limit)s
        """,params).fetchall()
        matches = []
        for row in rows:
            key = ClauseKey.model_validate(row)
            matches.append(Match(evidence=_clause(conn,request.bank_id,key),
                                 context=_context(conn,request.bank_id,key)))
    return SearchResult(status="FOUND" if matches else "INSUFFICIENT_EVIDENCE",matches=matches)
