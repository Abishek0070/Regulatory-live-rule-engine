"""Bank execution evidence for a control's baseline rule, and the registry step that may mark the control
IMPLEMENTED (P6). A control's status changes only when all four kinds of evidence the P3 registry
requires are present and consistent:

1. Exact rule: the control library's definition (read through bank_controls_admin) hashes, exactly as
   REA hashes a parent rule, to the registry's definition_sha256, and its source is not USER_REPORTED.
2. Scope: confirmed and approved by two different people.
3. Bank test evidence: an execution report (both bank engines against ARA's reference evaluator over
   generated boundary vectors) stored in bank.engine_test_reports, passed, for this baseline's hash.
4. Independent verification: a verifier who did not author the baseline re-executes the report and
   obtains the same report hash.

The report is deterministic (no timings, no clock), so re-execution reproduces it byte for byte.
"""
from decimal import Decimal
import itertools

from psycopg.types.json import Jsonb

from agents.rea_agent.engineering import digest as rea_digest
from prism_rules.evaluator import evaluate as reference_evaluate

from .engines import EngineUnavailable, UnsupportedRule
from .enforcement import ENUMERATION, digest, fields_of

REPORT_SCHEMA = 1


def _constants(node, name):
    if node["type"] == "condition":
        if node["field"] != name:
            return []
        value = node["value"]
        return value if isinstance(value, list) else [value]
    return [c for child in node["children"] for c in _constants(child, name)]


def values_for(spec, constants):
    """Boundary values for one field under its contract: every enumerated value, both booleans, or each
    numeric constant of the rule with its neighbours at the contract's scale; plus missing (None)."""
    kind = spec["pg_type"]
    if kind == "boolean":
        values = [True, False]
    elif kind == "text":
        allowed = spec.get("allowed_values") or ""
        values = allowed.split(", ") if ENUMERATION.fullmatch(allowed) else sorted({c for c in constants if isinstance(c, str)})
    elif kind == "numeric":
        step = Decimal(1).scaleb(-spec["numeric_scale"])
        values = sorted({(Decimal(repr(c)) if isinstance(c, float) else Decimal(c)).quantize(step) + d
                         for c in constants if not isinstance(c, (bool, str)) for d in (-step, 0, step)} | {step})
    else:
        values = sorted({int(c) + d for c in constants if isinstance(c, int) and not isinstance(c, bool)
                         for d in (-1, 0, 1)} | {0})
    return values + [None]


def vectors(document, fields):
    """The cartesian product of the boundary values of every field the rule reads."""
    specs = {f["field"]: f for f in fields}
    conditions = document["rule"]["conditions"]
    names = sorted(fields_of(conditions))
    domains = [values_for(specs[n], _constants(conditions, n)) for n in names]
    for combination in itertools.product(*domains):
        record = dict(zip(names, combination))
        if "payments.screened" in record and "payments.screening_result" not in names:
            # Keep the generated column consistent with its source (bank migration 002).
            record["payments.screening_result"] = (None if record["payments.screened"] is None
                                                   else "CLEAR" if record["payments.screened"] else "PENDING")
        yield record


def json_safe(record):
    return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in record.items()}


def execution_report(engines, bank_id, rule, fields):
    """Run the baseline on every bank engine and on ARA's reference evaluator; report every difference."""
    document = rule["document"]
    cases, failures = [], 0
    programs = {}
    for engine in engines:
        try:
            programs[engine.artifact] = engine.compile([document])
        except (UnsupportedRule, ValueError, KeyError, TypeError, EngineUnavailable) as exc:
            programs[engine.artifact] = exc
    for record in vectors(document, fields):
        expected = reference_evaluate(document, record)
        want = {"matched": expected.matched, "actions": expected.actions}
        results = {}
        for engine in engines:
            program = programs[engine.artifact]
            if isinstance(program, Exception):
                got = {"error": type(program).__name__}
            else:
                try:
                    hits = engine.run(program, record)
                    got = {"matched": bool(hits), "actions": [dict(a) for a in hits[0][2]] if hits else []}
                except (ValueError, KeyError, TypeError, RuntimeError, EngineUnavailable) as exc:
                    got = {"error": type(exc).__name__}
            results[engine.artifact] = got
            failures += got != want
        cases.append({"record": json_safe(record), "expected": want, "results": results})
    return {"schema": REPORT_SCHEMA, "bank_id": bank_id, "rule_id": rule["rule_id"], "version": rule["version"],
            "operation": rule["operation"], "baseline_sha256": digest(document),
            "engines": sorted(e.artifact for e in engines), "reference": "prism_rules.evaluator",
            "vectors": len(cases), "failures": failures, "passed": failures == 0 and bool(cases), "cases": cases}


def record_report(operator_conn, report):
    """Store the report as bank evidence (bank runtime login); returns its hash."""
    sha = digest(report)
    operator_conn.execute("""INSERT INTO bank.engine_test_reports(bank_id, report_sha256, rule_id, rule_version,
                                 baseline_sha256, passed, report) VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                          (report["bank_id"], sha, report["rule_id"], report["version"], report["baseline_sha256"],
                           report["passed"], Jsonb(report)))
    return sha


def contract_fields(conn, operation, contract_version=1):
    return [{"operation": r["operation"], "field": r["qualified_field"], "pg_type": r["pg_type"],
             "numeric_scale": r["numeric_scale"], "null_meaning": r["null_meaning"],
             "applicability_field": r["applicability_field"], "allowed_values": r["allowed_values"], "units": r["units"]}
            for r in conn.execute("""SELECT * FROM bank_assurance.field_contract WHERE contract_version=%s
                                     AND operation=%s ORDER BY qualified_field""", (contract_version, operation))]


def implement(controls_conn, bank_id, rule, *, engines, report_sha256, scope_confirmed_by, scope_approved_by,
              baseline_author, verified_by):
    """Mark a control IMPLEMENTED with its baseline (controls login, one transaction). Refuses unless the
    four kinds of evidence are present and consistent; changes nothing on refusal."""
    people = (scope_confirmed_by, scope_approved_by, baseline_author, verified_by)
    if any(not isinstance(p, str) or not p.strip() for p in people):
        raise ValueError("Scope confirmation, scope approval, baseline author and verifier must all be named")
    if scope_confirmed_by == scope_approved_by:
        raise ValueError("Scope must be confirmed and approved by two different people")
    if verified_by == baseline_author:
        raise ValueError("The verifier must not be the baseline's author")
    with controls_conn.transaction():
        row = controls_conn.execute("""SELECT * FROM bank_assurance.control_implementations
                                       WHERE bank_id=%s AND rule_id=%s AND rule_version=%s FOR UPDATE""",
                                    (bank_id, rule["rule_id"], rule["version"])).fetchone()
        if row is None:
            raise ValueError("Control is not in the implementation registry")
        if row["operation"] != rule["operation"]:
            raise ValueError("Baseline operation differs from the registry's confirmed operation")
        library = controls_conn.execute("SELECT definition FROM bank.rules WHERE bank_id=%s AND id=%s AND version=%s",
                                        (bank_id, rule["rule_id"], rule["version"])).fetchone()
        if (row["definition_source"] == "USER_REPORTED" or library is None or row["definition_sha256"] is None
                or rea_digest(library["definition"]) != row["definition_sha256"]):
            raise ValueError("Control library definition does not match the registry's definition hash")
        stored = controls_conn.execute("""SELECT * FROM bank.engine_test_reports WHERE bank_id=%s AND report_sha256=%s""",
                                       (bank_id, report_sha256)).fetchone()
        baseline_sha = digest(rule["document"])
        if (stored is None or not stored["passed"] or stored["baseline_sha256"] != baseline_sha
                or (stored["rule_id"], stored["rule_version"]) != (rule["rule_id"], rule["version"])):
            raise ValueError("No passed bank execution report for this baseline")
        fields = contract_fields(controls_conn, rule["operation"])
        if digest(execution_report(engines, bank_id, rule, fields)) != report_sha256:
            raise ValueError("Independent re-execution did not reproduce the bank execution report")
        controls_conn.execute("""UPDATE bank_assurance.control_implementations SET status='IMPLEMENTED',
                                     pending_reason=NULL, scope_confirmed_by=%s, scope_approved_by=%s,
                                     baseline_rule_id=%s, baseline_version=%s, baseline_sha256=%s, baseline_author=%s,
                                     bank_test_report_sha256=%s, verified_by=%s
                                 WHERE bank_id=%s AND rule_id=%s AND rule_version=%s""",
                              (scope_confirmed_by, scope_approved_by, rule["rule_id"], rule["version"], baseline_sha,
                               baseline_author, report_sha256, verified_by, bank_id, rule["rule_id"], rule["version"]))
    return {"rule_id": rule["rule_id"], "version": rule["version"], "status": "IMPLEMENTED",
            "baseline_sha256": baseline_sha, "bank_test_report_sha256": report_sha256}
