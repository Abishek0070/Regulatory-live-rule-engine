"""Workflow integration and immutable draft publication."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os

import httpx
from psycopg.types.json import Jsonb

from agents.RIA_agent.artifact_storage import read_artifact, storage_config, validate_citations
from bank_repository.connection import connect
from workflow_events import emit
from .engineering import Provider, ProviderFailure, canonical, digest, draft_new, engineer
from .intake import read_handoff


def bank_context(mapping):
    with connect() as conn:
        columns = conn.execute("""SELECT table_name,column_name,data_type FROM information_schema.columns
            WHERE table_schema='bank' ORDER BY table_name,ordinal_position""").fetchall()
        links = conn.execute("""SELECT c.conrelid::regclass::text AS origin,
            pg_get_constraintdef(c.oid) AS relationship FROM pg_constraint c
            WHERE c.contype='f' AND c.connamespace='bank'::regnamespace ORDER BY origin,relationship""").fetchall()
        evidence_ids = [e["id"] for row in mapping.selected for e in row.evidence]
        rules = conn.execute("""SELECT id,version,definition,system_id FROM bank.rules WHERE bank_id=%s
            AND ('rule:' || id || ':v' || version::text) = ANY(%s)""", (mapping.bank_id, evidence_ids)).fetchall()
    return ({f"{c['table_name']}.{c['column_name']}": c["data_type"] for c in columns},
            links, {f"rule:{r['id']}:v{r['version']}": r for r in rules})


def publish(client, key, name, value):
    data = (value if isinstance(value, str) else canonical(value)).encode()
    checksum = sha256(data).hexdigest()
    path = f"{key}/{checksum}/{name}"
    url = "/storage/v1/object/ara-handoff/" + path
    res = client.post(url, content=data, headers={"Content-Type": "text/plain" if name.endswith(".dsl") else "application/json", "x-upsert": "false"})
    if res.status_code in (400, 409):
        existing = client.get("/storage/v1/object/authenticated/ara-handoff/" + path)
        existing.raise_for_status()
        if existing.content != data:
            raise ValueError("Stored artifact differs")
    else:
        res.raise_for_status()
    return {"bucket": "ara-handoff", "object_path": path, "sha256": checksum}


def run(key, row, database, obligation_id=None):
    ref = row["cma_result"]["rea_handoff"]
    base, headers = storage_config()
    with database() as registry, httpx.Client(base_url=base, headers=headers, timeout=30, trust_env=False) as blob:
        registry.autocommit = True
        if obligation_id is None and not registry.execute("SELECT pg_try_advisory_lock(hashtextextended(%s,0)) AS locked", (str(key),)).fetchone()["locked"]:
            return
        saved = registry.execute("SELECT * FROM regulatory.rea_executions WHERE workflow_id=%s", (key,)).fetchone()
        if saved and obligation_id is None:
            if saved["input_sha256"] != ref["sha256"]:
                raise ValueError("REA input version mismatch")
            emit("REA", "REA_COMPLETED", canonical(saved["artifacts"]), key=key)
            return
        mapping = read_handoff(blob, key, ref)
        if (str(mapping.artifact_id) != str(row["artifact_id"]) or mapping.sha256 != row["handoff_sha256"]
                or str(mapping.job_id) != str(row["job_id"])):
            raise ValueError("CMA input lineage mismatch")
        if obligation_id is not None:
            selected = next((item for item in mapping.selected if item.obligation_id == obligation_id), None)
            if selected is None:
                raise ValueError("Obligation is unavailable for rule engineering")
            if selected.tag == "NEW":
                with httpx.Client(timeout=120, trust_env=False) as inference:
                    return draft_new(selected, Provider(inference))
        approved = registry.execute("SELECT object_path FROM regulatory.cma_ready WHERE artifact_id=%s AND sha256=%s",
                                    (mapping.artifact_id, mapping.sha256)).fetchone()
        if not approved:
            raise ValueError("Missing approved artifact")
        version = int(approved["object_path"].split("/")[1][1:])
        handoff = read_artifact(mapping.job_id, version, mapping.sha256, bucket="cma-handoffs")
        audit = read_artifact(mapping.job_id, version, handoff["extraction_sha256"])
        original = {str(item["obligation_id"]): item for item in audit["obligations"]}
        fields, links, rules = bank_context(mapping)
        workers = int(os.getenv("REA_WORKERS", "2"))
        retries = int(os.getenv("REA_REPAIR_RETRIES", "3"))
        if workers < 1 or retries < 0:
            raise ValueError("Invalid REA execution limits")
        with httpx.Client(timeout=120, trust_env=False) as inference:
            provider = Provider(inference)
            def process(item):
                oid = str(item.obligation_id)
                def event(stage, detail):
                    emit("REA", stage, canonical(detail), key=key)
                try:
                    source = original[oid]
                    if source["statement"] != item.statement:
                        raise ValueError("RIA and CMA statement mismatch")
                    validate_citations(source, audit["sha256"])
                    existing = [rules[e["id"]] for e in item.evidence if e["id"] in rules]
                    ctx = {**item.model_dump(mode="json"), "workflow_id": str(key), "fields": fields,
                           "document_id": audit["sha256"], "source": source, "relationships": links,
                           "citations": [source["citation"], *source.get("citations", [])], "existing_rules": existing,
                           "parents": [dict(rule_id=r["id"],version=r["version"],checksum=digest(r["definition"])) for r in existing]}
                    return engineer(ctx, provider, event, retries)
                except Exception as exc:
                    detail = {"obligation_id": oid, "error": str(exc) if isinstance(exc, ProviderFailure) else type(exc).__name__}
                    event("TECHNICAL_FAILURE", detail)
                    return {"context": item.model_dump(mode="json"), "status": "TECHNICAL_FAILURE", "report": detail}
            if obligation_id is not None:
                result = process(selected)
                return {name: result.get(name) for name in ("status", "report", "rule", "suite", "history")}
            with ThreadPoolExecutor(max_workers=workers) as pool:
                results = list(pool.map(process, mapping.selected))
        targets = {}
        for r in results:
            parent = r.get("rule", {}).get("rule", {}).get("parent_rule")
            if parent and r["status"] == "TESTED":
                targets.setdefault(parent["rule_id"], []).append(r)
        for group in targets.values():
            if len(group) > 1:
                for r in group:
                    r["status"] = "REVIEW_REQUIRED"
                    r["report"]["conflict"] = "Multiple proposals for the same rule"
        output = {"execution_id": str(key), "input": ref, "received": len(mapping.obligations),
                  "counts": {tag: sum(i.tag == tag for i in mapping.selected) for tag in ("PARTIAL","NEW")},
                  "model": provider.model, "prompt_version": provider.version, "results": results}
        tested = [r for r in results if r["status"] == "TESTED"]
        files = {"rule_dsl.json": [r["rule"] for r in tested], "rules.dsl": "\n\n".join(r["report"]["dsl"] for r in tested),
                 "rea_output.json": output}
        for name, field in (("test_results","tests"),("coverage_report","coverage"),("validation_report","validation")):
            files[name+".json"] = {r["context"]["obligation_id"]: r["report"].get(field) for r in results}
        files["test_cases.json"] = {r["context"]["obligation_id"]: json.loads(r["suite"]) for r in results if "suite" in r}
        artifacts = {name: publish(blob, key, name, value) for name,value in files.items()}
        with registry.transaction():
            entries = []
            for r in tested:
                candidate = r["rule"]["rule"]
                checksum = digest(r["rule"])
                registry.execute("""INSERT INTO regulatory.rea_candidates VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'TESTED_DRAFT')""",
                    (key,r["context"]["obligation_id"],candidate["rule_id"],candidate["version"],Jsonb(r["rule"]),
                     r["report"]["dsl"],Jsonb({**r,"model":provider.model,"prompt_version":provider.version}),checksum))
                entries.append({"rule_id":candidate["rule_id"],"version":candidate["version"],"sha256":checksum})
            artifacts["ara_handoff.json"] = publish(blob,key,"ara_handoff.json",{"execution_id":str(key),"candidates":entries,"evidence":artifacts})
            registry.execute("INSERT INTO regulatory.rea_executions VALUES (%s,%s,%s)",(key,ref["sha256"],Jsonb(artifacts)))
        emit("REA","REA_COMPLETED",canonical(artifacts),key=key)
