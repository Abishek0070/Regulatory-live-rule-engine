"""Reference evaluator for genuine REA PrismDsl rules.

This implementation is written independently of REA's ``PrismEvaluator`` and works on the
rule JSON exactly as REA publishes it. That independence is what lets tests use REA's evaluator
as a differential oracle. For every rule that passes REA's validator, it reproduces REA's
observable result: decision, ordered actions with parameters, and per-leaf results. The full
semantics are in docs/prism-rule-semantics.md.

It applies no bank policy. A missing input makes a condition false, exactly as in REA. Whether
missing data holds an operation, and how shadow samples are counted, is decided by the
enforcement layer (approved decisions D2 and D6, implemented in a later phase). Rule priority is
carried through untouched; no precedence between rules is defined here (D15 is open).
"""
from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

MATCH, NO_MATCH = "MATCH", "NO_MATCH"
OPERATORS = ("EQ", "GT", "GTE", "LT", "LTE", "IN")
LOGICAL_OPERATORS = ("AND", "OR")

_ORDER = {
    "EQ": lambda a, b: a == b,
    "GT": lambda a, b: a > b,
    "GTE": lambda a, b: a >= b,
    "LT": lambda a, b: a < b,
    "LTE": lambda a, b: a <= b,
}


class UnsupportedRule(ValueError):
    """The rule uses a construct outside the supported REA grammar.

    REA's evaluator quietly returns False for an unknown operator. This evaluator refuses
    instead, so an unvalidated rule can never be treated as merely not matching.
    """


@dataclass(frozen=True)
class Evaluation:
    decision: str                              # MATCH or NO_MATCH
    actions: list[dict[str, Any]]              # ordered {"action_type", "parameters"}; empty on NO_MATCH
    leaves: dict[str, bool] = field(default_factory=dict)  # "condition[i]" in depth-first order, as in REA

    @property
    def matched(self) -> bool:
        return self.decision == MATCH


def is_real_number(value: Any) -> bool:
    """int, float or Decimal, but never bool (REA treats bool as non-numeric)."""
    return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)


def _as_decimal(value: int | float | Decimal) -> Decimal:
    # Floats convert through their shortest repr, exactly as REA does: Decimal(str(0.1)) == Decimal("0.1").
    if isinstance(value, Decimal):
        return value
    return Decimal(value) if isinstance(value, int) else Decimal(str(value))


def compare(operator: str, actual: Any, expected: Any) -> bool:
    """One condition: ``actual`` is the input value, ``expected`` the rule's constant."""
    if operator not in OPERATORS:
        raise UnsupportedRule(f"Unsupported operator {operator!r}")
    if actual is None:
        return False
    if operator == "IN":
        return isinstance(expected, list) and any(compare("EQ", actual, item) for item in expected)
    if type(actual) is not type(expected) and not (is_real_number(actual) and is_real_number(expected)):
        return False
    if isinstance(actual, Decimal) or isinstance(expected, Decimal):
        actual, expected = _as_decimal(actual), _as_decimal(expected)
        if not (actual.is_finite() and expected.is_finite()):
            return False
    try:
        return bool(_ORDER[operator](actual, expected))
    except (TypeError, ValueError, ArithmeticError):
        return False


def _visit(node: Any, record: Mapping, leaves: dict[str, bool]) -> bool:
    if not isinstance(node, Mapping):
        raise UnsupportedRule("A condition node must be an object")
    kind = node.get("type")
    if kind == "condition":
        result = compare(node["operator"], record.get(node["field"]), node["value"])
        leaves[f"condition[{len(leaves)}]"] = result
        return result
    if kind == "group":
        operator, children = node.get("logical_operator"), node.get("children")
        if operator not in LOGICAL_OPERATORS:
            raise UnsupportedRule(f"Unsupported logical operator {operator!r}")
        if not isinstance(children, list) or not children:
            raise UnsupportedRule("A group needs at least one child")
        results = [_visit(child, record, leaves) for child in children]  # every leaf is visited, as in REA
        return all(results) if operator == "AND" else any(results)
    raise UnsupportedRule(f"Unsupported condition node type {kind!r}")


def _rule(document: Mapping) -> Mapping:
    # Accepts a full PrismDsl document ({"dsl_schema_version", "rule"}) or a loaded Candidate.
    document = getattr(document, "_document", document)
    rule = document.get("rule") if isinstance(document, Mapping) else None
    if not isinstance(rule, Mapping):
        raise UnsupportedRule("Expected a PrismDsl document with a 'rule' object")
    return rule


def evaluate_conditions(conditions: Mapping, record: Mapping) -> tuple[bool, dict[str, bool]]:
    if not isinstance(record, Mapping):
        raise TypeError("The input record must be a mapping of qualified field names to values")
    leaves: dict[str, bool] = {}
    return _visit(conditions, record, leaves), leaves


def evaluate(document: Mapping, record: Mapping) -> Evaluation:
    """Evaluate one rule against one flat record keyed by qualified field name (``table.column``).

    Evaluating a candidate is a test. It never reads or changes ``status`` or
    ``configuration.enabled`` and grants no deployment authorization.
    """
    rule = _rule(document)
    matched, leaves = evaluate_conditions(rule["conditions"], record)
    actions = [{"action_type": a["action_type"], "parameters": copy.deepcopy(dict(a.get("parameters", {})))}
               for a in rule["actions"]] if matched else []
    return Evaluation(MATCH if matched else NO_MATCH, actions, leaves)


def referenced_fields(document_or_conditions: Mapping) -> list[str]:
    """Qualified fields the rule reads, in first-use order."""
    node = document_or_conditions
    if hasattr(node, "_document") or "rule" in node:
        node = _rule(node)["conditions"]
    seen: list[str] = []

    def walk(n):
        if n.get("type") == "condition":
            if n["field"] not in seen:
                seen.append(n["field"])
        else:
            for child in n.get("children", []):
                walk(child)
    walk(node)
    return seen


def absent_fields(document: Mapping, record: Mapping) -> list[str]:
    """Referenced fields that are absent or None in ``record``. An observation only: the
    enforcement layer decides what that means (D2)."""
    return [name for name in referenced_fields(document) if record.get(name) is None]
