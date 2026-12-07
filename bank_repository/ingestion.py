import hashlib
import json

from psycopg import sql
from psycopg.types.json import Jsonb

from .connection import connect
from .models import Dataset
from .providers import Embeddings


def content_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def insert(conn, schema, table, columns, values):
    conn.execute(sql.SQL("INSERT INTO {} ({}) VALUES ({}) ON CONFLICT DO NOTHING").format(
        sql.Identifier(schema, table), sql.SQL(",").join(map(sql.Identifier, columns)),
        sql.SQL(",").join(sql.Placeholder() for _ in values)), values)


def clause_text(clause):
    return "\n".join([clause.heading, clause.body, *clause.conditions, *clause.exceptions])


def ingest(dataset: Dataset, embeddings: Embeddings):
    with connect("BANK_INGEST_DATABASE_URL") as conn:
        bank = dataset.bank.id
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (bank,))
        insert(conn, "bank", "profiles", ("id","name","profile"), (bank,dataset.bank.name,Jsonb(dataset.bank.profile)))
        for department in dataset.departments:
            insert(conn,"bank","departments",("bank_id","id","name"),(bank,department.id,department.name))
        for system in dataset.systems:
            insert(conn,"bank","systems",("bank_id","id","department_id","name"),
                   (bank,system.id,system.department_id,system.name))
        for doc in dataset.documents:
            key = (bank,doc.id,doc.version)
            digest = content_hash(json.dumps(doc.model_dump(mode="json"),sort_keys=True))
            insert(conn,"bank","documents",("bank_id","id","kind"),(bank,doc.id,doc.kind))
            if conn.execute("SELECT kind FROM bank.documents WHERE bank_id=%s AND id=%s", (bank,doc.id)).fetchone()["kind"] != doc.kind:
                raise ValueError("Document type changed")
            insert(conn,"bank","versions",("bank_id","document_id","version","title","effective_from","effective_to","digest"),
                   (*key,doc.title,doc.effective_from,doc.effective_to,digest))
            stored = conn.execute("SELECT digest FROM bank.versions WHERE (bank_id,document_id,version)=(%s,%s,%s)", key).fetchone()
            if stored["digest"] != digest:
                raise ValueError("Policy version already has different content; create a new version")
            for clause in doc.clauses:
                ck = (*key,clause.id)
                insert(conn,"bank","clauses",("bank_id","document_id","version","id","parent_id","heading","body","conditions","exceptions"),
                       (*ck,clause.parent_id,clause.heading,clause.body,clause.conditions,clause.exceptions))
                for ref in clause.references:
                    insert(conn,"bank","clause_refs",("bank_id","document_id","version","clause_id","target_document","target_version","target_clause"),
                           (*ck,ref.document_id,ref.version,ref.id))
                text = clause_text(clause)
                hash_key = (content_hash(text),embeddings.identity)
                if not conn.execute("SELECT 1 FROM bank.embeddings WHERE digest=%s AND model=%s",hash_key).fetchone():
                    conn.execute("INSERT INTO bank.embeddings VALUES (%s,%s,%s::extensions.vector) ON CONFLICT DO NOTHING",
                                 (*hash_key,json.dumps(embeddings.embed(text))))
                insert(conn,"bank","clause_embeddings",("bank_id","document_id","version","clause_id","digest","model"),(*ck,*hash_key))
        for rule in dataset.rules:
            key = (bank,rule.id,rule.version)
            definition = rule.definition.model_dump()
            fields = (rule.system_id,rule.effective_from,rule.effective_to,definition)
            created = conn.execute("""
                INSERT INTO bank.rules VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT DO NOTHING RETURNING id
            """, (*key,*fields[:3],Jsonb(definition))).fetchone()
            links = {(ref.document_id,ref.version,ref.id) for ref in rule.clauses}
            if not created:
                row = conn.execute("SELECT system_id,effective_from,effective_to,definition FROM bank.rules WHERE (bank_id,id,version)=(%s,%s,%s)",key).fetchone()
                existing = conn.execute("SELECT document_id,version,clause_id FROM bank.rule_clauses WHERE (bank_id,rule_id,rule_version)=(%s,%s,%s)",key).fetchall()
                if tuple(row.values()) != fields or {tuple(link.values()) for link in existing} != links:
                    raise ValueError("Rule version already has different content; create a new version")
            for link in sorted(links):
                insert(conn,"bank","rule_clauses",("bank_id","rule_id","rule_version","document_id","version","clause_id"),(*key,*link))
        for case in dataset.scenarios:
            insert(conn,"bank_evaluation","scenarios",("bank_id","id","scenario"),(bank,case.id,Jsonb(case.model_dump())))
