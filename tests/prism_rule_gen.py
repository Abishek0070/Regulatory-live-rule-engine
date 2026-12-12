"""Reproducible generators and REA oracles for the prism_rules tests (P2).

Every generated rule is checked with REA's own validator before use, so the differential tests
compare only rules REA itself accepts. Records deliberately mix boundary values, other numeric
representations, missing and null values, and wrong types.
"""
import math
import random
from decimal import Decimal

from agents.rea_agent.prism.evaluator import PrismEvaluator
from agents.rea_agent.prism.generation import PrismDsl
from agents.rea_agent.prism.registries import DefaultActionRegistry, DefaultOperatorRegistry
from agents.rea_agent.prism.validator import DslValidator
from prism_rules.contract import field_registry

FIELDS = {
    "payments.amount_inr": "numeric",
    "payments.attempts": "integer",
    "payments.score": "double precision",
    "payments.origin_channel": "text",
    "payments.screened": "boolean",
}
CONSTANTS = {
    "numeric": [0, 1, 2.5, 0.1, 0.3, 75000, 75000.5, 99999.99, 100000],
    "integer": [0, 1, 2, 3, 5, 10],
    "double precision": [0.1, 0.3, 0.5, 1.0, 2],
    "text": ["MOBILE", "BRANCH", "INTERNET", "ATM"],
    "boolean": [True, False],
}
ORDERING = ["GT", "GTE", "LT", "LTE"]
ABSENT = object()


def cond(field, operator, value):
    return {"type": "condition", "field": field, "operator": operator, "value": value}


def group(operator, *children):
    return {"type": "group", "logical_operator": operator, "children": list(children)}


def doc(conditions, actions=None, *, rule_id="rule-1", version=1, priority=5, enabled=False, classification="NEW"):
    """A PrismDsl document in REA's published normal form (REA's own model_dump)."""
    return PrismDsl.model_validate({"rule": {
        "rule_id": rule_id, "version": version, "classification": classification,
        "metadata": {"name": "Test rule", "description": "Test", "effective_date": "2027-01-01",
                     "severity": "High", "priority": priority},
        "conditions": conditions,
        "actions": actions or [{"action_type": "BLOCK", "parameters": {}}],
        "configuration": {"enabled": enabled},
        "traceability": {"obligation_id": "obligation-1",
                         "regulatory_source": {"document_id": "doc", "clause_id": "r"},
                         "evidence_references": ["r"]}}}).model_dump(mode="json")


def rea_validate(document, fields=FIELDS):
    validator = DslValidator(field_registry(fields), DefaultOperatorRegistry(), DefaultActionRegistry())
    return validator.validate(document)[1]


def rea_evaluate(document, record):
    """REA's own evaluator, as REA's execute stage calls it."""
    result = PrismEvaluator().evaluate(PrismDsl.model_validate(document), record)
    return result.decision.value, [a.model_dump() for a in result.action_details], dict(result.leaves)


def rea_predicate(conditions):
    """A REA-evaluated predicate (MATCH or not) for brute-force truth tables."""
    model = PrismDsl.model_validate(doc(conditions))
    evaluator = PrismEvaluator()
    return lambda record: evaluator.evaluate(model, record).decision.value == "MATCH"


def random_condition(rng, fields=FIELDS, constants=CONSTANTS):
    name = rng.choice(sorted(fields))
    kind = fields[name]
    pool = constants[kind]
    numeric = kind in ("numeric", "integer", "double precision", "real", "bigint", "smallint")
    operator = rng.choice((["EQ", "IN"] + ORDERING * 2) if numeric else ["EQ", "IN"])
    if operator == "IN":
        return cond(name, "IN", rng.sample(pool, rng.randint(1, min(3, len(pool)))))
    return cond(name, operator, rng.choice(pool))


def random_tree(rng, depth=1, max_depth=5, fields=FIELDS, constants=CONSTANTS):
    width = rng.randint(1, 3)
    children = []
    for _ in range(width):
        if depth < max_depth and rng.random() < 0.35:
            children.append(random_tree(rng, depth + 1, max_depth, fields, constants))
        else:
            children.append(random_condition(rng, fields, constants))
    return group(rng.choice(["AND", "OR"]), *children)


def random_actions(rng):
    actions, previous = [], None
    for _ in range(rng.randint(1, 3)):
        kind = rng.choice(["BLOCK", "ALERT", "GENERATE_ALERT"])
        if kind == "BLOCK" and previous == "BLOCK":
            kind = "ALERT"
        actions.append({"action_type": kind, "parameters": {} if kind == "BLOCK" else
                        {"severity": rng.choice(["low", "high", "CRITICAL"])}})
        previous = kind
    return actions


def deep_chain(rng, depth=8):
    """A rule nested to REA's maximum depth (8), alternating AND/OR."""
    node = random_condition(rng)
    for level in range(depth - 1):
        node = group("AND" if level % 2 else "OR", node, random_condition(rng))
    return node


def values_for(rng, kind, constants):
    """Boundary-focused values for a field, plus missing, null and wrong-typed ones."""
    out = []
    for c in constants:
        if kind == "numeric":
            d = Decimal(str(c))
            out += [d, d + Decimal("0.01"), d - Decimal("0.01"), Decimal(str(c)) * 1, float(c),
                    math.nextafter(float(c), math.inf), int(c) if float(c).is_integer() else c]
        elif kind == "integer":
            out += [c, c - 1, c + 1, float(c), c + 0.5, Decimal(c)]
        elif kind == "double precision":
            f = float(c)
            out += [f, math.nextafter(f, math.inf), math.nextafter(f, -math.inf), Decimal(str(c)), c]
        elif kind == "text":
            out += [c, c.lower(), c + " "]
        else:
            out += [c]
    out += [None, ABSENT, "1", True, False, 1, 0, [1], {"v": 1}, float("nan"), float("inf"), -float("inf"),
            Decimal("NaN"), Decimal("Infinity"), "OTHER"]
    return out


def random_record(rng, fields=FIELDS, constants=CONSTANTS):
    record = {}
    for name, kind in fields.items():
        value = rng.choice(values_for(rng, kind, constants[kind]))
        if value is not ABSENT:
            record[name] = value
    return record
