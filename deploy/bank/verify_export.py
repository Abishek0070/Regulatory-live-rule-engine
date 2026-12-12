"""Verify the bank's exported control library against PRISM's registry assumptions. Offline and read-only.

    python deploy/bank/verify_export.py EXPORT.json [--bank-id meridian-demo] [--report OUT.json]
                                        [--registry-sql OUT.sql] [--fixture OUT.json]

EXPORT.json is the read-only export of the bank project's control library (no customer data). Two shapes are read:
  * dataset: {"departments", "systems", "documents" (with nested "clauses"), "rules" (with "clauses" keys)}, as in
    bank_repository/demo.json or tests/fixtures/bank_reported_controls.json ("additions");
  * tables:  {"rules", "rule_clauses", "clauses", optional "versions", "documents", "systems", "departments"}, one list
    of rows per bank table (a "bank." prefix on a key is ignored), as a DBeaver or psql JSON export produces;
  * rules with linked clauses: a list of bank.rules rows, each with "linked_clauses" holding the full bank.clauses
    rows it links (a json_agg export). It carries no document, version, system or department metadata, and no clause
    that is only a parent; those are reported as gaps, not guessed.
Anything else is refused with the keys it found; nothing is guessed.

A rule stored in bank.rules is not thereby enforced. The report keeps three states apart: the definition the library
stores (this export), the registry status (PENDING until the CHECK's four kinds of evidence exist; IMPLEMENTED after),
and IN_FORCE (a rule ARA put in force through a signed release on a bank instance). The export proves only the first.

For every rule version it reports REA's parent checksum, digest(definition) from agents/rea_agent/engineering.py (the
value bank_assurance.control_implementations.definition_sha256 must hold), and checks:
  * the definition format bank.rules accepts (field, op in eq/lte/gte, numeric value for ordered comparisons);
  * the four repository-fixture hashes and the five user-reported conditions in bank_repository/contract/control_registry.sql
    and tests/fixtures/bank_reported_controls.json;
  * the field against the P3 field contract (bank_assurance.field_contract) and its type;
  * linked clauses: every rule version links at least one clause the export contains; conditions and exceptions are
    listed for human review (the prepayment applicability conditions in particular).
Exit status 0 only if no problem was found. --registry-sql and --fixture write NEW files (never over an existing one):
a proposed registry with every control still PENDING, and a replacement for the provisional test fixture.
"""
import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from agents.rea_agent.engineering import digest  # noqa: E402  REA's own checksum, so the hashes are REA's

REGISTRY = ROOT / "bank_repository" / "contract" / "control_registry.sql"
REPORTED = ROOT / "tests" / "fixtures" / "bank_reported_controls.json"
REPOSITORY_FIXTURE = ROOT / "bank_repository" / "demo.json"
OPS = {"eq", "lte", "gte"}
# The P3 field contract (bank_repository/migrations/004_assurance_contract.sql, MIGRATION_PACK_P3.md section 2):
# rule -> (operation, qualified field REA discovers, PostgreSQL type).
CONTRACT = {
    "ack-days": ("dispute.ack_sla", "card_dispute_sla.ack_days", "integer"),
    "channel-cap": ("payment.release", "payments.amount_inr", "numeric"),
    "mobile-cap": ("payment.release", "payments.amount_inr", "numeric"),
    "pre-release": ("payment.release", "payments.screened", "boolean"),
    "grievance-ack": ("grievance.sla", "grievance_sla.ack_business_days", "integer"),
    "grievance-escalation": ("grievance.sla", "grievance_sla.escalation_business_days", "integer"),
    "liquidity-reviewed": ("liquidity.daily_review", "liquidity_review_status.reviewed_same_business_day", "boolean"),
    "prepayment-charge-block": ("loan.prepayment_charge",
                                "prepayment_charge_check.eligible_personal_floating_rate_prepayment_charge_inr", "numeric"),
    "prepayment-disclosure-check": ("loan.disbursement",
                                    "loan_disclosure_status.prepayment_terms_disclosed_in_sanction_and_agreement", "boolean"),
}
ROW = re.compile(r"\('(?P<bank>[a-z0-9-]+)','(?P<id>[a-z0-9-]+)',(?P<version>\d+),'(?P<source>[A-Z_]+)',"
                 r"(?:'(?P<sha>[0-9a-f]{64})'|NULL),\s*'(?P<operation>[a-z._]+)',\s*'(?P<scope>(?:[^']|'')*)',\s*"
                 r"'(?P<status>[A-Z_]+)','(?P<reason>(?:[^']|'')*)'\)", re.S)


class Refused(Exception):
    pass


def registry():
    return {m["id"]: {"version": int(m["version"]), "source": m["source"], "sha256": m["sha"],
                      "operation": m["operation"], "scope": m["scope"].replace("''", "'")}
            for m in ROW.finditer(REGISTRY.read_text(encoding="utf-8"))}


def reported():
    rules = json.loads(REPORTED.read_text(encoding="utf-8"))["additions"]["rules"]
    return {r["id"]: r["definition"] for r in rules}


def _tables(raw):
    tables = {}
    for key, rows in raw.items():
        name = key.split(".")[-1].strip().lower()
        if isinstance(rows, list):
            tables[name] = rows
    return tables


def _array(value, where, problems):
    if value is None:
        return []
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return value
    problems.append(f"{where}: not a JSON array of text ({type(value).__name__}); export text[] columns as JSON arrays")
    return []


def _linked(raw, bank_id):
    """A list of bank.rules rows with their linked bank.clauses rows embedded."""
    problems, clauses, rules = [], {}, []
    for r in raw:
        if r.get("bank_id", bank_id) != bank_id:
            continue
        keys = []
        for c in r.get("linked_clauses") or []:
            key = (c.get("document_id"), c.get("version"), c.get("id"))
            if c.get("bank_id", bank_id) != bank_id:
                problems.append(f"{r.get('id')} v{r.get('version')}: linked clause {key} belongs to another bank")
                continue
            if key in clauses and {k: v for k, v in clauses[key].items()} != c:
                problems.append(f"clause {key[0]} v{key[1]} {key[2]} is exported twice with different content")
            clauses[key] = c
            keys.append(key)
        definition = r.get("definition")
        if isinstance(definition, str):
            try:
                definition = json.loads(definition)
            except ValueError:
                problems.append(f"{r.get('id')} v{r.get('version')}: definition is not JSON")
        rules.append({"id": r.get("id"), "version": r.get("version"), "system_id": r.get("system_id"),
                      "effective_from": r.get("effective_from"), "effective_to": r.get("effective_to"),
                      "definition": definition, "links": keys})
    gaps = ["the export carries no document, document-version, system or department rows: their metadata (kind, "
            "title, version dates, system names, departments) must come from the bank"]
    return {"rules": rules, "clauses": clauses, "documents": {}, "problems": problems, "gaps": gaps,
            "systems": [], "departments": [], "shape": "rules_with_linked_clauses"}


def normalise(raw, bank_id):
    """The export as {rules: [...], clauses: {(doc, version, id): clause}, systems, departments, documents}."""
    if isinstance(raw, list) and raw and all(isinstance(r, dict) and "linked_clauses" in r for r in raw):
        return _linked(raw, bank_id)
    if isinstance(raw, dict) and "additions" in raw:
        raw = raw["additions"]
    if not isinstance(raw, dict):
        raise Refused(f"unrecognised export: top level is {type(raw).__name__}, not an object of tables")
    t = _tables(raw)
    if "rules" not in t:
        raise Refused(f"unrecognised export: no rules table (keys: {sorted(raw)})")
    mine = lambda rows: [r for r in rows if r.get("bank_id", bank_id) == bank_id]  # noqa: E731
    problems, clauses, documents = [], {}, {}
    nested = any("clauses" in r for r in t["rules"])
    if nested:  # dataset shape
        for d in mine(t.get("documents", [])):
            documents[(d["id"], d["version"])] = {k: d.get(k) for k in ("id", "version", "kind", "title", "effective_from",
                                                                          "effective_to")}
            for c in d.get("clauses", []):
                clauses[(d["id"], d["version"], c["id"])] = c
        links = {(r["id"], r["version"]): [(k["document_id"], k["version"], k["id"]) for k in r.get("clauses", [])]
                 for r in mine(t["rules"])}
    else:  # one list per bank table
        for c in mine(t.get("clauses", [])):
            clauses[(c["document_id"], c["version"], c["id"])] = c
        kinds = {d["id"]: d.get("kind") for d in mine(t.get("documents", []))}
        for v in mine(t.get("versions", [])):
            documents[(v["document_id"], v["version"])] = {"id": v["document_id"], "version": v["version"],
                                                           "kind": kinds.get(v["document_id"]), "title": v.get("title"),
                                                           "effective_from": v.get("effective_from"),
                                                           "effective_to": v.get("effective_to")}
        links = {}
        for link in mine(t.get("rule_clauses", [])):
            links.setdefault((link["rule_id"], link["rule_version"]), []).append(
                (link["document_id"], link["version"], link["clause_id"]))
        if "rule_clauses" not in t:
            problems.append("export has no rule_clauses table: linked clauses cannot be verified")
    rules = []
    for r in mine(t["rules"]):
        definition = r.get("definition")
        if isinstance(definition, str):
            try:
                definition = json.loads(definition)
            except ValueError:
                problems.append(f"{r.get('id')} v{r.get('version')}: definition is not JSON")
        rules.append({"id": r.get("id"), "version": r.get("version"), "system_id": r.get("system_id"),
                      "effective_from": r.get("effective_from"), "effective_to": r.get("effective_to"),
                      "definition": definition, "links": links.get((r.get("id"), r.get("version")), [])})
    return {"rules": rules, "clauses": clauses, "documents": documents, "problems": problems, "gaps": [],
            "systems": mine(t.get("systems", [])), "departments": t.get("departments", []),
            "shape": "dataset" if nested else "tables"}


def _definition_problems(definition):
    if not isinstance(definition, dict) or set(definition) != {"field", "op", "value"}:
        return ["definition must be exactly {field, op, value}"]
    out = []
    if definition["op"] not in OPS:
        out.append(f"op {definition['op']!r} is not eq, lte or gte")
    numeric = isinstance(definition["value"], (int, float)) and not isinstance(definition["value"], bool)
    if definition["op"] in {"lte", "gte"} and not numeric:
        out.append("an ordered comparison needs a numeric value")
    return out


def _type_problem(pg_type, value):
    if pg_type == "boolean" and not isinstance(value, bool):
        return f"value {value!r} is not boolean, but the contracted field is boolean"
    if pg_type in {"integer", "numeric"} and (isinstance(value, bool) or not isinstance(value, (int, float))):
        return f"value {value!r} is not a number, but the contracted field is {pg_type}"
    if pg_type == "integer" and isinstance(value, float) and not value.is_integer():
        return f"value {value!r} is fractional, but the contracted field is integer"
    return None


def _current(rule, today):
    start = rule["effective_from"]
    end = rule["effective_to"]
    return (start is None or str(start) <= today) and (end is None or str(end) > today)


def verify(raw, bank_id="meridian-demo", today=None):
    today = today or date.today().isoformat()
    data = normalise(raw, bank_id)
    expected, conditions = registry(), reported()
    report = {"bank_id": bank_id, "checked_on": today, "shape": data["shape"], "rules": [],
              "problems": list(data["problems"]), "gaps": list(data["gaps"]),
              "enforcement": "The export shows what bank.rules stores. It does not show that any rule is enforced: every "
                             "control stays PENDING in the registry until its evidence exists, and IN_FORCE is only "
                             "what ARA put in force on a bank instance through a signed release."}
    seen = {}
    for rule in data["rules"]:
        rid, version, definition = rule["id"], rule["version"], rule["definition"]
        problems = _definition_problems(definition)
        sha = digest(definition) if not problems else None
        entry = {"id": rid, "version": version, "system_id": rule["system_id"],
                 "effective_from": rule["effective_from"], "effective_to": rule["effective_to"],
                 "current": _current(rule, today), "definition": definition, "definition_sha256": sha,
                 "states": {"stored_in_library": True, "registry": "PENDING (unchanged by this export)",
                            "in_force": "not established by this export"},
                 "clauses": [], "findings": [], "problems": problems}
        seen.setdefault(rid, []).append(entry)
        registered = expected.get(rid)
        if registered is None:
            entry["findings"].append("not one of the nine registered controls")
        else:
            entry["registry"] = registered
            if version != registered["version"]:
                entry["findings"].append(f"registry assumes v{registered['version']}; export has v{version}")
            if registered["sha256"] and sha and version == registered["version"]:
                if sha == registered["sha256"]:
                    entry["findings"].append("hash matches the repository fixture")
                else:
                    problems.append(f"hash {sha} differs from the registered fixture hash {registered['sha256']}")
            if rid in conditions and not problems and definition != conditions[rid]:
                entry["findings"].append(f"condition differs from tests/fixtures/bank_reported_controls.json {conditions[rid]}")
            operation, field, pg_type = CONTRACT[rid]
            entry["contract"] = {"operation": operation, "field": field, "pg_type": pg_type}
            if not problems:
                if definition["field"] != field.split(".")[1]:
                    problems.append(f"field {definition['field']!r} is not the contracted {field}; the contract and "
                                    "derived views must change before this control can be bound")
                elif (issue := _type_problem(pg_type, definition["value"])):
                    problems.append(issue)
        if not rule["links"]:
            problems.append("links no clause (rule_clauses)")
        for key in rule["links"]:
            clause = data["clauses"].get(tuple(key))
            if clause is None:
                problems.append(f"linked clause {key[0]} v{key[1]} {key[2]} is not in the export")
                continue
            where = f"{key[0]} v{key[1]} {key[2]}"
            entry["clauses"].append({"document_id": key[0], "version": key[1], "id": key[2],
                                     "parent_id": clause.get("parent_id"), "heading": clause.get("heading"),
                                     "body": clause.get("body"),
                                     "conditions": _array(clause.get("conditions"), where + " conditions", problems),
                                     "exceptions": _array(clause.get("exceptions"), where + " exceptions", problems)})
            if not (clause.get("body") or "").strip():
                problems.append(f"linked clause {where} has no body")
            parent = clause.get("parent_id")
            if parent and (key[0], key[1], parent) not in data["clauses"]:
                gap = f"clause {where} has parent {parent!r}, which the export does not include"
                if gap not in report["gaps"]:
                    report["gaps"].append(gap)
        report["rules"].append(entry)
    for rid in expected:
        if rid not in seen:
            report["problems"].append(f"registered control {rid} is not in the export")
        elif sum(e["current"] for e in seen[rid]) > 1:
            report["problems"].append(f"{rid} has more than one current version")
    report["ok"] = not report["problems"] and not any(e["problems"] for e in report["rules"])
    return report, data


def _sql(text):
    return "'" + str(text).replace("'", "''") + "'"


def registry_sql(report, export_sha):
    """A proposed registry from the export: every control PENDING, the hash REA will compute for its live row."""
    rows = []
    for e in sorted(report["rules"], key=lambda e: (e["id"], e["version"])):
        if "registry" not in e or not e["current"] or e["problems"]:
            continue
        reason = (f"Definition verified against the live export (export sha256 {export_sha}); scope confirmation and "
                  "baseline rule (P4); bank execution evidence (P6); independent verification.")
        rows.append(f" ({_sql(report['bank_id'])},{_sql(e['id'])},{e['version']},'LIVE_EXPORT',{_sql(e['definition_sha256'])},\n"
                    f"  {_sql(e['contract']['operation'])},\n  {_sql(e['registry']['scope'])},\n  'PENDING',{_sql(reason)})")
    head = ("-- PROPOSED registry generated by deploy/bank/verify_export.py from a live export. Review before use; it\n"
            "-- replaces bank_repository/contract/control_registry.sql only after approval. Every control stays PENDING:\n"
            "-- IMPLEMENTED still needs confirmed scope, bank execution evidence and independent verification (CHECK).\n"
            "-- Scope statements are carried from the current registry and must be re-read against the exported clauses.\n"
            "INSERT INTO bank_assurance.control_implementations\n"
            " (bank_id, rule_id, rule_version, definition_source, definition_sha256, operation, scope_statement, status, pending_reason)\nVALUES\n")
    return head + ",\n".join(rows) + ";\n"


def fixture(report, data, export_sha):
    """tests/fixtures-style additions for the five user-reported controls, from the export.

    Every rule value, and every linked clause with its heading, body, parent, conditions and exceptions, is copied
    exactly. Metadata the export does not carry (system names and departments, document kind, title and version dates,
    the text of a parent clause that is not itself linked) is filled with a labelled placeholder and listed in
    "placeholders", so the local library can still be ingested (bank.clauses has a foreign key to its parent)."""
    in_repository = {r["id"] for r in json.loads(REPOSITORY_FIXTURE.read_text(encoding="utf-8"))["rules"]}
    wanted = [e for e in report["rules"] if "registry" in e and e["id"] not in in_repository and e["current"]]
    placeholders = []
    systems = {s["id"]: s for s in data["systems"]}
    departments = {d["id"]: d for d in data["departments"]}
    used_systems = []
    for sid in sorted({e["system_id"] for e in wanted}):
        if sid in systems:
            used_systems.append({k: systems[sid][k] for k in ("id", "name", "department_id")})
        else:
            used_systems.append({"id": sid, "name": f"{sid} (name not in the export)", "department_id": "not-exported"})
            placeholders.append(f"system {sid}: name and department")
    used_departments = []
    for did in sorted({s["department_id"] for s in used_systems}):
        if did in departments:
            used_departments.append({"id": did, "name": departments[did]["name"]})
        else:
            used_departments.append({"id": did, "name": "Department not in the export"})
    docs = {}
    for e in wanted:
        for c in e["clauses"]:
            key = (c["document_id"], c["version"])
            meta = data["documents"].get(key)
            if meta is None and key not in docs:
                meta = {"id": key[0], "version": key[1], "kind": "policy", "title": key[0],
                        "effective_from": min(str(x["effective_from"]) for x in wanted
                                              if any((k["document_id"], k["version"]) == key for k in x["clauses"]))}
                placeholders.append(f"document {key[0]} v{key[1]}: kind, title and version dates")
            doc = docs.setdefault(key, {**(meta or {}), "clauses": []})
            if any(x["id"] == c["id"] for x in doc["clauses"]):
                continue
            doc["clauses"].append({k: c[k] for k in ("id", "heading", "body", "conditions", "exceptions")}
                                  | ({"parent_id": c["parent_id"]} if c["parent_id"] else {}))
    for (doc_id, version), doc in docs.items():
        present = {c["id"] for c in doc["clauses"]}
        for parent in sorted({c["parent_id"] for c in doc["clauses"] if c.get("parent_id")} - present):
            known = data["clauses"].get((doc_id, version, parent))
            if known:
                doc["clauses"].insert(0, {k: known.get(k) or ([] if k in ("conditions", "exceptions") else known.get(k))
                                          for k in ("id", "heading", "body", "conditions", "exceptions")})
            else:
                doc["clauses"].insert(0, {"id": parent, "heading": parent, "conditions": [], "exceptions": [],
                                          "body": f"Parent clause {parent!r} of {doc_id} v{version} is linked by the bank's "
                                                  "export, but its text was not exported (local test placeholder)."})
                placeholders.append(f"clause {doc_id} v{version} {parent}: text (parent of a linked clause)")
    return {"provenance": f"Generated by deploy/bank/verify_export.py from the bank's live export (sha256 {export_sha}). "
                          "Rule IDs, versions, system IDs, effective dates, definitions and linked clauses (IDs, versions, "
                          "headings, bodies, parents, conditions, exceptions) are the exported values. Everything listed "
                          "in placeholders is not in the export and is labelled local test metadata.",
            "placeholders": placeholders,
            "additions": {
                "departments": used_departments,
                "systems": used_systems,
                "documents": [{k: v for k, v in d.items() if v is not None} for _, d in sorted(docs.items())],
                "rules": [{"id": e["id"], "version": e["version"], "system_id": e["system_id"],
                           "effective_from": e["effective_from"], **({"effective_to": e["effective_to"]} if e["effective_to"] else {}),
                           "definition": e["definition"],
                           "clauses": [{"document_id": c["document_id"], "version": c["version"], "id": c["id"]}
                                       for c in e["clauses"]]} for e in wanted]}}


def _new_file(path, text):
    path = Path(path)
    if path.exists():
        raise Refused(f"{path} exists; write to a new path (existing work is never overwritten)")
    path.write_text(text, encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("export")
    parser.add_argument("--bank-id", default="meridian-demo")
    parser.add_argument("--today")
    parser.add_argument("--report")
    parser.add_argument("--registry-sql")
    parser.add_argument("--fixture")
    args = parser.parse_args(argv)
    body = Path(args.export).read_bytes()
    export_sha = hashlib.sha256(body).hexdigest()
    try:
        report, data = verify(json.loads(body.decode("utf-8-sig")), args.bank_id, args.today)
        report["export_sha256"] = export_sha
        if args.report:
            _new_file(args.report, json.dumps(report, indent=1, default=str))
        if args.registry_sql:
            _new_file(args.registry_sql, registry_sql(report, export_sha))
        if args.fixture:
            _new_file(args.fixture, json.dumps(fixture(report, data, export_sha), indent=1, default=str))
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    for e in report["rules"]:
        flag = "OK " if not e["problems"] else "BAD"
        print(f"{flag} {e['id']} v{e['version']} {'current' if e['current'] else 'not current'} "
              f"sha256 {e['definition_sha256'] or '-'}")
        for line in e["findings"] + e["problems"]:
            print(f"     {line}")
        for c in e["clauses"]:
            print(f"     clause {c['document_id']} v{c['version']} {c['id']}: conditions {c['conditions']} exceptions {c['exceptions']}")
    for line in report["problems"]:
        print(f"BAD {line}")
    for line in report["gaps"]:
        print(f"GAP {line}")
    print(report["enforcement"])
    print("VERIFIED" if report["ok"] else "NOT VERIFIED")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
