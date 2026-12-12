"""deploy/bank/verify_export.py, the offline check of the bank's exported control library.

The bank's live export (bank_repository/contract/demo-bank-rules-export.json, received 2026-12-12) is verified by
test_the_bank_export_verifies_and_pins_the_registry_and_fixture. The other tests build exports from
bank_repository/demo.json and tests/fixtures/bank_reported_controls.json in the other accepted shapes, and tamper
with them, to prove what the verifier reports.
"""
import copy
import importlib.util
import json
from pathlib import Path

import pytest

from agents.rea_agent.engineering import digest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("verify_export", ROOT / "deploy" / "bank" / "verify_export.py")
ve = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ve)
TODAY = "2026-12-12"


def dataset():
    data = json.loads((ROOT / "bank_repository" / "demo.json").read_text())
    extra = json.loads((ROOT / "tests" / "fixtures" / "bank_reported_controls.json").read_text())["additions"]
    for key in ("departments", "systems", "documents", "rules"):
        data[key] = data[key] + extra[key]
    return data


def tables(data, bank="meridian-demo"):
    """The same library as one list of rows per bank table, as a database export produces."""
    out = {"bank.rules": [], "bank.rule_clauses": [], "bank.clauses": [], "bank.versions": [], "bank.documents": [],
           "bank.systems": [dict(s, bank_id=bank) for s in data["systems"]],
           "bank.departments": [dict(d, bank_id=bank) for d in data["departments"]]}
    for d in data["documents"]:
        out["bank.documents"].append({"bank_id": bank, "id": d["id"], "kind": d["kind"]})
        out["bank.versions"].append({"bank_id": bank, "document_id": d["id"], "version": d["version"], "title": d["title"],
                                     "effective_from": d["effective_from"], "effective_to": d.get("effective_to")})
        for c in d["clauses"]:
            out["bank.clauses"].append({"bank_id": bank, "document_id": d["id"], "version": d["version"], "id": c["id"],
                                        "parent_id": c.get("parent_id"), "heading": c["heading"], "body": c["body"],
                                        "conditions": c.get("conditions", []), "exceptions": c.get("exceptions", [])})
    for r in data["rules"]:
        out["bank.rules"].append({"bank_id": bank, "id": r["id"], "version": r["version"], "system_id": r["system_id"],
                                  "effective_from": r["effective_from"], "effective_to": r.get("effective_to"),
                                  "definition": json.dumps(r["definition"])})  # jsonb exported as text
        for k in r["clauses"]:
            out["bank.rule_clauses"].append({"bank_id": bank, "rule_id": r["id"], "rule_version": r["version"],
                                             "document_id": k["document_id"], "version": k["version"], "clause_id": k["id"]})
    return out


@pytest.mark.parametrize("shape", ["dataset", "tables"])
def test_the_stand_in_library_verifies_and_the_fixture_hashes_match(shape):
    data = dataset()
    report, _ = ve.verify(data if shape == "dataset" else tables(data), today=TODAY)
    assert report["ok"], report
    by_id = {e["id"]: e for e in report["rules"]}
    assert sorted(by_id) == sorted(ve.registry())
    for rule in data["rules"]:
        assert by_id[rule["id"]]["definition_sha256"] == digest(rule["definition"])
    for rid in ("mobile-cap", "channel-cap", "pre-release", "ack-days"):
        assert "hash matches the repository fixture" in by_id[rid]["findings"]
    charge = by_id["prepayment-charge-block"]["clauses"][0]
    assert charge["conditions"] == [] and charge["exceptions"] == []
    assert "sanctioned or renewed from 1 January 2026" in charge["body"]


def problems(report):
    return report["problems"] + [p for e in report["rules"] for p in e["problems"]]


def test_every_kind_of_divergence_is_reported():
    data = dataset()
    rules = {r["id"]: r for r in data["rules"]}
    rules["mobile-cap"]["definition"]["value"] = 100001                    # live row differs from the fixture
    rules["grievance-ack"]["definition"]["op"] = "lt"                     # unsupported operator
    rules["liquidity-reviewed"]["definition"] = {"field": "reviewed_same_business_day", "op": "gte", "value": True}
    rules["prepayment-disclosure-check"]["definition"]["field"] = "disclosed"  # a different stored definition
    rules["channel-cap"]["clauses"] = []                                   # no linked clause
    rules["ack-days"]["clauses"] = [{"document_id": "DISPUTE", "version": 9, "id": "ack"}]
    data["documents"] = [d for d in data["documents"]]
    data["rules"] = [r for r in data["rules"] if r["id"] != "pre-release"]  # a registered control is missing
    report, _ = ve.verify(data, today=TODAY)
    found = "\n".join(problems(report))
    assert not report["ok"]
    assert found.count("differs from the registered fixture hash") == 2  # mobile-cap and prepayment-disclosure-check
    for expected in ("differs from the registered fixture hash", "op 'lt' is not eq, lte or gte",
                     "an ordered comparison needs a numeric value", "links no clause",
                     "linked clause DISPUTE v9 ack is not in the export", "registered control pre-release is not in the export"):
        assert expected in found, expected


def test_contract_field_and_type_are_checked(monkeypatch):
    """With the registered hash matching, the definition must still use the contracted field with its type."""
    monkeypatch.setitem(ve.CONTRACT, "ack-days", ("dispute.ack_sla", "card_dispute_sla.ack_hours", "integer"))
    monkeypatch.setitem(ve.CONTRACT, "liquidity-reviewed",
                        ("liquidity.daily_review", "liquidity_review_status.reviewed_same_business_day", "integer"))
    report, _ = ve.verify(dataset(), today=TODAY)
    found = "\n".join(problems(report))
    assert "field 'ack_days' is not the contracted card_dispute_sla.ack_hours" in found
    assert "value True is not a number, but the contracted field is integer" in found


def test_versions_dates_and_array_columns_are_checked():
    data = tables(dataset())
    rows = data["bank.rules"]
    second = copy.deepcopy(next(r for r in rows if r["id"] == "grievance-ack"))
    second["version"] = 2
    rows.append(second)
    data["bank.rule_clauses"].append({"bank_id": "meridian-demo", "rule_id": "grievance-ack", "rule_version": 2,
                                      "document_id": "GRIEVANCE", "version": 1, "clause_id": "ack"})
    next(c for c in data["bank.clauses"] if c["id"] == "fee-block")["conditions"] = '{"met"}'  # text[] exported as text
    data["bank.rules"].append({"bank_id": "another-bank", "id": "foreign", "version": 1, "system_id": "x",
                               "effective_from": "2025-01-01", "definition": "{}"})  # other banks are ignored
    report, _ = ve.verify(data, today=TODAY)
    found = "\n".join(problems(report))
    assert "grievance-ack has more than one current version" in found
    assert "PREPAY-DEMO v1 fee-block conditions: not a JSON array of text" in found
    assert "foreign" not in {e["id"] for e in report["rules"]}
    v2 = next(e for e in report["rules"] if e["id"] == "grievance-ack" and e["version"] == 2)
    assert "registry assumes v1; export has v2" in v2["findings"]


def test_unrecognised_exports_are_refused_not_guessed():
    for raw in ([{"id": "x"}], {"select * from something": []}):
        with pytest.raises(ve.Refused, match="unrecognised export"):
            ve.verify(raw, today=TODAY)


def test_outputs_are_new_files_and_keep_every_control_pending(tmp_path):
    export = tmp_path / "export.json"
    export.write_text(json.dumps(tables(dataset())))
    sql_path, fixture_path, report_path = tmp_path / "registry.sql", tmp_path / "fixture.json", tmp_path / "report.json"
    assert ve.main([str(export), "--today", TODAY, "--registry-sql", str(sql_path), "--fixture", str(fixture_path),
                    "--report", str(report_path)]) == 0
    text = sql_path.read_text()
    assert text.count("'LIVE_EXPORT'") == 9 and text.count("'PENDING'") == 9 and "IMPLEMENTED" not in text.split("VALUES")[1]
    generated = json.loads(fixture_path.read_text())["additions"]
    standin = json.loads((ROOT / "tests" / "fixtures" / "bank_reported_controls.json").read_text())["additions"]
    assert [(r["id"], r["version"], r["definition"]) for r in generated["rules"]] == \
           [(r["id"], r["version"], r["definition"]) for r in standin["rules"]]
    assert {d["id"] for d in generated["documents"]} == {d["id"] for d in standin["documents"]}
    assert ve.main([str(export), "--today", TODAY, "--report", str(report_path)]) == 2  # never overwrites


def test_a_generated_registry_is_accepted_by_the_bank_schema(tmp_path):
    """The proposed registry satisfies migration 004's constraints, and its hashes equal REA's digest of the rows
    actually stored in bank.rules."""
    from bank_local import MIGRATIONS, LocalBank, requires_bank_cluster  # noqa: F401
    if not __import__("bank_local").ADMIN_URL:
        pytest.skip("Requires PRISM_BANK_TEST_ADMIN_URL: a disposable local PostgreSQL cluster")
    report, _ = ve.verify(dataset(), today=TODAY)
    proposed = ve.registry_sql(report, "0" * 64)
    bank = LocalBank()
    try:
        bank.migrate_001()
        for path in MIGRATIONS:
            bank.apply(path)
        bank.create_logins("ingestor", "controls")
        bank.ingest_controls()
        (tmp_path / "registry.sql").write_text(proposed)
        bank.apply(tmp_path / "registry.sql", login="controls")
        with bank.connect() as conn:
            stored = {r["id"]: digest(r["definition"]) for r in conn.execute("SELECT id, definition FROM bank.rules")}
            rows = conn.execute("SELECT rule_id, definition_source, definition_sha256, status "
                                "FROM bank_assurance.control_implementations").fetchall()
        assert len(rows) == 9
        for row in rows:
            assert row["definition_source"] == "LIVE_EXPORT" and row["status"] == "PENDING"
            assert row["definition_sha256"] == stored[row["rule_id"]]
    finally:
        bank.close()


EXPORT = ROOT / "bank_repository" / "contract" / "demo-bank-rules-export.json"
EXPORT_SHA = "9d1e3e017cac020b8c53d0a6660cee0ba3aef9765a3a00aca78e81a937fbf9d5"


def test_the_bank_export_verifies_and_pins_the_registry_and_fixture():
    import hashlib
    body = EXPORT.read_bytes()
    assert hashlib.sha256(body).hexdigest() == EXPORT_SHA  # the file is exactly the export received
    raw = json.loads(body)
    report, data = ve.verify(raw, today=TODAY)
    assert report["ok"] and report["shape"] == "rules_with_linked_clauses"
    assert sorted(e["id"] for e in report["rules"]) == sorted(ve.registry())
    registry = ve.registry()
    for e in report["rules"]:
        assert registry[e["id"]]["source"] == "LIVE_EXPORT" and registry[e["id"]]["version"] == e["version"]
        assert registry[e["id"]]["sha256"] == e["definition_sha256"] == digest(e["definition"])
        assert e["states"]["in_force"] == "not established by this export"
    assert {g for g in report["gaps"] if "parent" in g} == {
        f"clause {d} has parent 'scope', which the export does not include"
        for d in ("GRIEVANCE v1 ack", "GRIEVANCE v1 escalation", "LIQUIDITY v1 review", "TRANSFER v2 limits")}
    # The four repository-fixture controls are the same as demo.json; their hashes did not move.
    fixture_hashes = {"mobile-cap": "f2102510", "channel-cap": "926c05a2", "pre-release": "c5776701", "ack-days": "03a80033"}
    assert {e["id"]: e["definition_sha256"][:8] for e in report["rules"] if e["id"] in fixture_hashes} == fixture_hashes
    # The committed fixture is exactly what the verifier derives from the export (placeholders labelled).
    committed = json.loads((ROOT / "tests" / "fixtures" / "bank_reported_controls.json").read_text())
    assert committed == json.loads(json.dumps(ve.fixture(report, data, EXPORT_SHA)))
    exported = {r["id"]: r for r in raw}
    for rule in committed["additions"]["rules"]:
        source = exported[rule["id"]]
        assert (rule["version"], rule["system_id"], rule["effective_from"], rule["definition"]) == \
               (source["version"], source["system_id"], source["effective_from"], source["definition"])
        clauses = {(d["id"], d["version"], c["id"]): c for d in committed["additions"]["documents"] for c in d["clauses"]}
        for linked in source["linked_clauses"]:
            mine = clauses[(linked["document_id"], linked["version"], linked["id"])]
            for key in ("heading", "body", "conditions", "exceptions"):
                assert mine[key] == linked[key]
            assert mine.get("parent_id") == linked["parent_id"]
    assert len(committed["placeholders"]) == 9
