from collections import defaultdict
from contextlib import ExitStack
from datetime import date
import json
import os
from typing import Literal

from pydantic import BaseModel, Field

from bank_repository.connection import connect
from bank_repository.models import ClauseKey, Predicate, Profile, System
from bank_repository.providers import Embeddings
from .retrieval_cache import retrieval_cache
from .timing import measure, timings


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


def _key(clause: ClauseKey) -> tuple[str, int, str]:
    return clause.document_id, clause.version, clause.id


def _fetch(conn, label, sql, params):
    sample = timings.get()
    if sample is not None:
        sample["SQL queries"] = sample.get("SQL queries", 0) + 1
    with measure(label, sample):
        return conn.execute(sql, params).fetchall()


_KEYS = """SELECT document_id,version,id
    FROM jsonb_to_recordset(%(keys)s::jsonb) AS k(document_id text,version integer,id text)"""


def _batch_rules(conn, params):
    rows = _fetch(conn, "Rule retrieval", """
        WITH matched AS (""" + _KEYS + """)
        SELECT m.document_id AS match_document,m.version AS match_version,m.id AS match_id,
               r.id,r.version,r.system_id,r.effective_from,r.effective_to,r.definition
        FROM matched m JOIN bank.rule_clauses l
          ON (l.document_id,l.version,l.clause_id)=(m.document_id,m.version,m.id)
        JOIN bank.rules r ON (l.bank_id,l.rule_id,l.rule_version)=(r.bank_id,r.id,r.version)
        WHERE l.bank_id=%(bank)s AND r.effective_from<=%(as_of)s
          AND (r.effective_to IS NULL OR r.effective_to>%(as_of)s)
          AND NOT EXISTS (SELECT FROM bank.rules newer WHERE newer.bank_id=r.bank_id
              AND newer.id=r.id AND newer.version>r.version AND newer.effective_from<=%(as_of)s)
        ORDER BY r.id,r.version
    """, params)
    rules = defaultdict(list)
    for row in rows:
        owner = row.pop("match_document"), row.pop("match_version"), row.pop("match_id")
        rules[owner].append(LinkedRule.model_validate(row))
    return rules


def get_linked_rules(bank_id: str, key: ClauseKey, as_of: date) -> list[LinkedRule]:
    with ExitStack() as stack:
        with measure("DB connection"):
            conn = stack.enter_context(connect())
        params = dict(bank=bank_id, as_of=as_of, keys=json.dumps([{
            "document_id": key.document_id, "version": key.version, "id": key.id,
        }]))
        return _batch_rules(conn, params).get(_key(key), [])


def _batch_context(conn, params):
    rows = _fetch(conn, "Context retrieval", """
        WITH RECURSIVE matched AS (""" + _KEYS + """), parents AS (
            SELECT m.document_id,m.version,m.id,c.parent_id
            FROM matched m JOIN bank.clauses c USING(document_id,version,id)
            WHERE c.bank_id=%(bank)s
            UNION
            SELECT p.document_id,p.version,p.id,c.parent_id
            FROM parents p JOIN bank.clauses c
              ON (c.document_id,c.version,c.id)=(p.document_id,p.version,p.parent_id)
            WHERE c.bank_id=%(bank)s
        ), context_keys(match_document,match_version,match_id,document_id,version,id) AS (
            SELECT document_id,version,id,document_id,version,parent_id
            FROM parents WHERE parent_id IS NOT NULL
            UNION
            SELECT m.document_id,m.version,m.id,r.target_document,r.target_version,r.target_clause
            FROM matched m JOIN bank.clause_refs r
              ON (r.document_id,r.version,r.clause_id)=(m.document_id,m.version,m.id)
            WHERE r.bank_id=%(bank)s
            UNION
            SELECT m.document_id,m.version,m.id,c.document_id,c.version,c.id
            FROM matched m JOIN bank.clauses c
              ON (c.document_id,c.version,c.parent_id)=(m.document_id,m.version,m.id)
            WHERE c.bank_id=%(bank)s
        )
        SELECT k.match_document,k.match_version,k.match_id,c.document_id,c.version,c.id,
               v.title,c.heading,c.body,c.conditions,c.exceptions,v.effective_from,v.effective_to
        FROM context_keys k JOIN bank.clauses c USING(document_id,version,id)
        JOIN bank.versions v ON (v.bank_id,v.document_id,v.version)=(c.bank_id,c.document_id,c.version)
        WHERE c.bank_id=%(bank)s
        ORDER BY c.document_id,c.version,c.id
    """, params)
    context = defaultdict(list)
    for row in rows:
        owner = row.pop("match_document"), row.pop("match_version"), row.pop("match_id")
        context[owner].append(Evidence.model_validate(row))
    return context


def search_policies(request: Search, embeddings: Embeddings | None = None, *, observe=None) -> SearchResult:
    result, _ = _search(request, embeddings, observe=observe, include_rules=False)
    return result


def search_policies_with_rules(
    request: Search, embeddings: Embeddings | None = None, *, observe=None,
) -> tuple[SearchResult, dict[tuple[str, int, str], list[LinkedRule]]]:
    return _search(request, embeddings, observe=observe, include_rules=True)


def _ranked_clauses(conn, params):
    return _fetch(conn, 'Hybrid retrieval', """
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
    """, params)


def _batch_clauses(conn, params):
    rows = _fetch(conn, "Clause retrieval", _EVIDENCE + """
        JOIN (""" + _KEYS + """) matched
          ON (c.document_id,c.version,c.id)=(matched.document_id,matched.version,matched.id)
        WHERE c.bank_id=%(bank)s
    """, params)
    clauses = [Evidence.model_validate(row) for row in rows]
    return {_key(clause): clause for clause in clauses}


def _cached_batch(cache, category, scope, rows, load, decode, *, default=None):
    found, missing = {}, []
    for row in rows:
        key = row["document_id"], row["version"], row["id"]
        value = cache.get(category, (*scope, *key)) if cache else None
        if value is None:
            missing.append((key, row))
        else:
            found[key] = decode(value)
    if missing:
        loaded = load([row for _, row in missing])
        for key, _ in missing:
            value = loaded[key] if default is None else loaded.get(key, default)
            found[key] = value
            if cache:
                cache.put(category, (*scope, *key), value)
    return found


def _search(request, embeddings, *, observe, include_rules):
    provider = embeddings or Embeddings()
    cache = retrieval_cache.get()
    model_key = (
        provider.identity, getattr(provider, "model", None), getattr(provider, "dimension", None),
        os.getenv("BANK_EMBEDDING_URL") if getattr(provider, "local", None) is False
        and getattr(provider, "semantic", None) is False else None,
    )
    embedding_key = (request.bank_id, model_key, request.query)
    search_key = (model_key, request.model_dump(mode="json"))
    scope = (request.bank_id, request.as_of)
    if observe:
        observe("embedding")
    vector = cache.get("embedding", embedding_key) if cache else None
    if vector is None:
        with measure("Embedding"):
            vector = provider.embed_query(request.query)
        if cache:
            cache.put("embedding", embedding_key, vector)

    params = dict(bank=request.bank_id, query=request.query, as_of=request.as_of, kind=request.kind,
                  system=request.system_id, limit=request.limit, candidates=request.limit*4,
                  model=provider.identity, distance=request.max_cosine_distance)
    if observe:
        observe("policy_retrieval")
    with ExitStack() as stack:
        conn = None

        def connection():
            nonlocal conn
            if conn is None:
                with measure("DB connection"):
                    conn = stack.enter_context(connect())
            return conn

        rows = cache.get("search", search_key) if cache else None
        if rows is None:
            rows = _ranked_clauses(connection(), dict(params, vector=json.dumps(vector)))
            if cache:
                cache.put("search", search_key, rows)

        evidence = _cached_batch(
            cache, "clause", scope, rows,
            lambda missing: _batch_clauses(connection(), dict(params, keys=json.dumps(missing))),
            Evidence.model_validate,
        )

        def load_context(missing):
            context = _batch_context(connection(), dict(params, keys=json.dumps(missing)))
            if cache:
                for clauses in context.values():
                    for clause in clauses:
                        cache.put("clause", (*scope, *_key(clause)), clause)
            return context

        context = _cached_batch(
            cache, "context", scope, rows, load_context,
            lambda values: [Evidence.model_validate(value) for value in values], default=[],
        )
        matches = []
        for row in rows:
            key = row["document_id"], row["version"], row["id"]
            matches.append(Match(evidence=evidence[key], context=context[key]))

        rules = {}
        if include_rules:
            if observe:
                observe("rule_retrieval")
            rules = _cached_batch(
                cache, "rules", scope, rows,
                lambda missing: _batch_rules(connection(), dict(params, keys=json.dumps(missing))),
                lambda values: [LinkedRule.model_validate(value) for value in values], default=[],
            )
    return SearchResult(status="FOUND" if matches else "INSUFFICIENT_EVIDENCE", matches=matches), rules
