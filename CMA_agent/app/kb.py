"""Shared discovery index. Supply a scoped runtime connection for search."""
import hashlib
import json
from functools import lru_cache
from sqlalchemy import text

MODEL="sentence-transformers/all-MiniLM-L6-v2"
REVISION="1110a243fdf4706b3f48f1d95db1a4f5529b4d41"


@lru_cache(maxsize=1)
def encoder():
    from sentence_transformers import SentenceTransformer
    model=SentenceTransformer(MODEL,revision=REVISION,cache_folder=".cache/models",device="cpu")
    if model.get_sentence_embedding_dimension()!=384:
        raise ValueError("Embedding dimension mismatch")
    return model


def chunks(content,model):
    tokens=model.tokenizer(content,add_special_tokens=False,return_offsets_mapping=True,
                           truncation=False,verbose=False)["offset_mapping"]
    limit=model.max_seq_length-model.tokenizer.num_special_tokens_to_add(False)
    for start in range(0,len(tokens),max(1,limit-32)):
        window=tokens[start:start+limit]
        excerpt=content[window[0][0]:window[-1][1]]
        if len(model.tokenizer(excerpt,truncation=False)["input_ids"])>model.max_seq_length:
            raise ValueError("Tokenizer boundary exceeds model budget")
        yield excerpt
        if start+limit>=len(tokens):
            break


SOURCES={
    "documents": ("document_id document_version","document_title document_content"),
    "clauses": ("document_id document_version clause_id","clause_title clause_content"),
    "sections": ("policy_id policy_version policy_section_id","section_title section_content"),
    "rules": ("rule_id rule_version","rule_name rule_description business_purpose conditions_summary actions_summary change_reason"),
    "controls": ("control_id version", "control_type description"),
    "obligations": ("obligation_id", "description"),
    "cma_coverage": ("coverage_id", "source_type source_id requirement_type regulatory_domain"),
}


def source_content(table, row, key, fields):
    if table == 'cma_coverage':
        return (' '.join(str(v) for v in key.values() if v is not None) + '\n' +
                json.dumps(row['representation'], ensure_ascii=False, sort_keys=True))
    return " ".join(str(v) for v in key.values() if v is not None)+"\n"+"\n".join(
        str(row[k]) for k in fields.split() if row[k] is not None)


def checksum(dsl):
    return hashlib.sha256(json.dumps(dsl,ensure_ascii=False,sort_keys=True,
                                     separators=(",",":"),allow_nan=False).encode()).hexdigest()


def index(conn):
    model=encoder()
    revision=REVISION
    if not revision:
        raise ValueError("Missing embedding model revision")
    pending=[]
    for table,(ids,fields) in SOURCES.items():
        for row in conn.execute(text(f"SELECT * FROM banking.{table}")).mappings():
            key={k:row[k] for k in ids.split()}
            for k in ("policy_id","document_id","clause_id","rule_status","effective_from","effective_to","document_status","effective_date"):
                if k in row:
                    key[k]=str(row[k]) if row[k] is not None else None
            content=source_content(table,row,key,fields)
            source_hash=row["checksum"] if table=="rules" else checksum(content)
            for number,excerpt in enumerate(chunks(content,model)):
                chunk_id=checksum([table,{k:row[k] for k in ids.split()},number])
                params=dict(t=row["tenant_id"],id=chunk_id,k=table,key=json.dumps(key),h=source_hash,c=excerpt,r=revision)
                old=conn.scalar(text("SELECT 1 FROM banking.chunks WHERE tenant_id=:t AND chunk_id=:id AND content=:c AND source_checksum=:h AND embedding_revision=:r"),params)
                if not old:
                    pending.append(params)
    for start in range(0,len(pending),32):
        batch=pending[start:start+32]
        vectors=model.encode([item["c"] for item in batch],normalize_embeddings=True)
        for item,vec in zip(batch,vectors,strict=True):
            item["v"]=json.dumps(vec.tolist())
        conn.execute(text("""INSERT INTO banking.chunks(tenant_id,chunk_id,source_kind,source_key,source_checksum,content,embedding_revision,embedding)
        VALUES(:t,:id,:k,CAST(:key AS jsonb),:h,:c,:r,CAST(:v AS vector))
        ON CONFLICT(tenant_id,chunk_id) DO UPDATE SET source_key=excluded.source_key,
        source_checksum=excluded.source_checksum,content=excluded.content,
        embedding_revision=excluded.embedding_revision,embedding=excluded.embedding"""),batch)
    return len(pending)


def verify_index(conn, tenant):
    """Check every current source chunk against the stored tenant index."""
    model = encoder()
    actual = {row["chunk_id"]: row for row in conn.execute(text("""SELECT chunk_id,source_kind,
        source_checksum,content,embedding_revision FROM banking.chunks WHERE tenant_id=:t"""),
        {"t": tenant}).mappings()}
    expected = set()
    for table, (ids, fields) in SOURCES.items():
        for row in conn.execute(text(f"SELECT * FROM banking.{table} WHERE tenant_id=:t"),
                                {"t": tenant}).mappings():
            key = {k: row[k] for k in ids.split()}
            for k in ("policy_id","document_id","clause_id","rule_status","effective_from",
                      "effective_to","document_status","effective_date"):
                if k in row:
                    key[k] = str(row[k]) if row[k] is not None else None
            content = source_content(table,row,key,fields)
            source_hash = row["checksum"] if table == "rules" else checksum(content)
            for number, excerpt in enumerate(chunks(content,model)):
                identity = checksum([table,{k:row[k] for k in ids.split()},number])
                expected.add(identity)
                stored = actual.get(identity)
                if not stored or (stored["source_kind"],stored["source_checksum"],stored["content"],
                                  stored["embedding_revision"]) != (table,source_hash,excerpt,REVISION):
                    return False
    return bool(expected) and expected == set(actual)


def search(conn,tenant,query,kind,filters=None,limit=5):
    if kind not in SOURCES or not 1<=limit<=30:
        raise ValueError("Invalid search scope")
    model=encoder()
    params=dict(t=tenant,k=kind,q=query,f=json.dumps(filters or {}),n=limit,r=REVISION,
                v=json.dumps(model.encode(query,normalize_embeddings=True).tolist()))
    return conn.execute(text("""WITH scoped AS MATERIALIZED (
        SELECT * FROM banking.chunks WHERE tenant_id=:t AND source_kind=:k AND source_key @> CAST(:f AS jsonb) AND embedding_revision=:r
    ), semantic AS (SELECT chunk_id,row_number() OVER (ORDER BY embedding <=> CAST(:v AS vector),chunk_id) rank FROM scoped ORDER BY rank LIMIT 30),
    lexical AS (SELECT chunk_id,row_number() OVER (ORDER BY ts_rank(lexemes,plainto_tsquery('simple',:q)) DESC,chunk_id) rank
        FROM scoped WHERE lexemes @@ plainto_tsquery('simple',:q) ORDER BY rank LIMIT 30),
    fused AS (SELECT chunk_id,sum(1.0/(60+rank)) score FROM (SELECT * FROM semantic UNION ALL SELECT * FROM lexical) ranks GROUP BY chunk_id)
    SELECT chunk_id,source_key,source_checksum,content,score FROM fused JOIN scoped USING(chunk_id)
    ORDER BY score DESC,chunk_id LIMIT :n"""),params).mappings().all()


def hydrate_rule(conn,tenant,rule_id,version,expected_hash):
    row=conn.execute(text("""SELECT * FROM banking.rules WHERE tenant_id=:t AND rule_id=:id AND rule_version=:v"""),
                     dict(t=tenant,id=rule_id,v=version)).mappings().one()
    if checksum(row["rule_dsl"])!=row["checksum"] or row["checksum"]!=expected_hash:
        raise ValueError("Rule snapshot checksum mismatch")
    return row
