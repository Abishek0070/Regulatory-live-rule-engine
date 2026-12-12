"""A deliberately small, deterministic PRISM evaluator.

It interprets only the validated PRISM condition and action registries.  It
never evaluates Python, executes DSL-provided code, or performs side effects.
"""
from __future__ import annotations

import copy
import math
from decimal import Decimal, InvalidOperation
from typing import Any

from .outcomes import ActionOutcome
from .generation import Condition, ConditionGroup, ConditionNode, PrismDsl
from .outcomes import TestDecision


class EvaluationResult:
    def __init__(
        self,
        decision: TestDecision,
        actions: list[str],
        leaves: dict[str, bool],
        action_details: list[ActionOutcome] | None = None,
    ):
        self.decision, self.actions, self.leaves = decision, actions, leaves
        self.action_details = (
            list(action_details)
            if action_details is not None
            else [ActionOutcome(action_type=name) for name in actions]
        )


def _is_real_number(value: Any) -> bool:
    return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)


def _to_decimal(value: int | float | Decimal) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    return Decimal(str(value))


def _compare(operator: str, actual: Any, expected: Any) -> bool:
    if actual is None:
        return False
    # Inequality is only defined for valid scalars, not as negation of a failed
    # comparison. Missing/null, structures and non-finite values never match.
    if operator == "NEQ":
        for value in (actual, expected):
            if type(value) not in (str, bool, int, float, Decimal):
                return False
            if isinstance(value, float) and not math.isfinite(value):
                return False
    if operator == "IN" and not isinstance(expected, list):
        return False
    if operator != "IN" and type(actual) is not type(expected) and not (
        _is_real_number(actual) and _is_real_number(expected)
    ):
        return False
    if operator != "IN" and (isinstance(actual, Decimal) or isinstance(expected, Decimal)):
        if not (_is_real_number(actual) and _is_real_number(expected)):
            return False
        try:
            actual_dec = _to_decimal(actual)
            expected_dec = _to_decimal(expected)
            if not (actual_dec.is_finite() and expected_dec.is_finite()):
                return False
            actual, expected = actual_dec, expected_dec
        except (InvalidOperation, ValueError):
            return False
    try:
        if operator == "EQ": return actual == expected
        if operator == "NEQ": return actual != expected
        if operator == "GTE": return actual >= expected
        if operator == "LTE": return actual <= expected
        if operator == "GT": return actual > expected
        if operator == "LT": return actual < expected
        if operator == "IN": return any(_compare("EQ", actual, item) for item in expected)
    except (TypeError, ValueError):
        return False
    return False


class PrismEvaluator:
    def evaluate(self, dsl: PrismDsl, input_data: dict[str, Any]) -> EvaluationResult:
        leaves: dict[str, bool] = {}
        counter = [0]

        def visit(node: ConditionNode) -> bool:
            if isinstance(node, Condition):
                key = f"condition[{counter[0]}]"
                counter[0] += 1
                result = _compare(node.operator, input_data.get(node.field), node.value)
                leaves[key] = result
                return result
            values = [visit(child) for child in node.children]
            if node.logical_operator == "AND": return all(values)
            if node.logical_operator == "OR": return any(values)
            return False

        matched = visit(dsl.rule.conditions)
        decision = TestDecision.MATCH if matched else TestDecision.NO_MATCH
        actions = [action.action_type for action in dsl.rule.actions] if matched else []
        action_details = (
            [
                ActionOutcome(
                    action_type=action.action_type,
                    parameters=copy.deepcopy(action.parameters),
                )
                for action in dsl.rule.actions
            ]
            if matched
            else []
        )
        return EvaluationResult(decision, actions, leaves, action_details=action_details)
