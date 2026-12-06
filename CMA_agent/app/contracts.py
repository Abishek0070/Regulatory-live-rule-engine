"""Validate provisional logical payloads after transport authentication."""
import json
from decimal import Decimal
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from app.ria_input import parse_ria, adapt


def _validator(name):
    path = Path(__file__).parent / "schemas" / f"{name}.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


TASK = _validator("task")
REPORT = _validator("report")


def validate_task(raw: bytes, tenant: str, workflow: str) -> dict:
    def unique_object(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("Duplicate JSON key")
            obj[key] = value
        return obj

    def reject_constant(value):
        raise ValueError("Invalid numeric constant")

    task = json.loads(raw, parse_float=Decimal, parse_constant=reject_constant,
                      object_pairs_hook=unique_object)
    if "ria_input" in task:
        parse_ria(task["ria_input"])
        if (task.get("tenant_id"), task.get("workflow_id")) != (tenant, workflow):
            raise PermissionError("Authenticated scope mismatch")
        expected=adapt(task["ria_input"],tenant=tenant,workflow=workflow,task_id=task["task_id"])
        comparable = json.loads(json.dumps(task, default=float))
        if comparable != expected:
            raise ValueError("RIA adaptation differs from validated source")
        return expected
    TASK.validate(task)
    if (task["tenant_id"], task["workflow_id"]) != (tenant, workflow):
        raise PermissionError("Authenticated scope mismatch")
    seen = set()
    for obligation in task["payload"]["obligations"]:
        identity = obligation["obligation_id"]
        if identity in seen:
            raise ValueError("Repeated obligation ID")
        seen.add(identity)
        if obligation["source_evidence"]["clause"] != obligation["clause_id"]:
            raise ValueError("Clause reference mismatch")
    return task
