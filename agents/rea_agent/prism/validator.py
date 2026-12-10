"""Deterministic PRISM DSL validation and semantic comparison."""
from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from .generation import ChangeDiff, ConditionGroup, PrismDsl, ValidationIssue, ValidationReport
from .registries import ActionRegistry, DefaultValueTypeRegistry, FieldRegistry, OperatorRegistry, ValueTypeRegistry


class DslValidator:
    def __init__(self, fields: FieldRegistry, operators: OperatorRegistry, actions: ActionRegistry, value_types: ValueTypeRegistry | None = None, max_depth: int = 8):
        self.fields, self.operators, self.actions, self.value_types, self.max_depth = fields, operators, actions, value_types or DefaultValueTypeRegistry(), max_depth

    def validate(self, raw: dict[str, Any]) -> tuple[PrismDsl | None, ValidationReport]:
        issues: list[ValidationIssue] = []
        try:
            dsl = PrismDsl.model_validate(raw)
        except ValidationError as exc:
            for error in exc.errors():
                path = "$." + ".".join(str(x) for x in error.get("loc", ()))
                issues.append(ValidationIssue(error_code="INVALID_DSL_STRUCTURE", json_path=path, message="DSL structure is invalid."))
            return None, self._report(issues)
        if dsl.rule.classification == "NEW" and dsl.rule.parent_rule is not None:
            issues.append(ValidationIssue(error_code="UNEXPECTED_PARENT_RULE", json_path="$.rule.parent_rule", message="NEW rules cannot contain parent_rule."))
        if dsl.rule.classification in {"FULL", "PARTIAL"} and dsl.rule.parent_rule is None:
            issues.append(ValidationIssue(error_code="MISSING_PARENT_RULE", json_path="$.rule.parent_rule", message="FULL and PARTIAL rules require parent_rule."))
        self._condition(dsl.rule.conditions, "$.rule.conditions", 1, issues)
        previous = None
        for index, action in enumerate(dsl.rule.actions):
            path = f"$.rule.actions[{index}]"
            error = self.actions.validate(action.action_type, action.parameters)
            if error:
                issues.append(ValidationIssue(error_code=error, json_path=path, message="Action is not valid for the configured action registry."))
            if not self.actions.compatible(previous, action.action_type):
                issues.append(ValidationIssue(error_code="INCOMPATIBLE_ACTION_SEQUENCE", json_path=path, message="Action sequence is not compatible."))
            previous = action.action_type
        return dsl, self._report(issues)

    def _condition(self, node: Any, path: str, depth: int, issues: list[ValidationIssue]) -> None:
        if depth > self.max_depth:
            issues.append(ValidationIssue(error_code="MAX_CONDITION_DEPTH", json_path=path, message="Condition nesting exceeds the configured limit."))
            return
        if isinstance(node, ConditionGroup):
            if node.logical_operator not in {"AND", "OR"}:
                issues.append(ValidationIssue(error_code="UNKNOWN_LOGICAL_OPERATOR", json_path=f"{path}.logical_operator", message="Logical operator is not registered."))
            for index, child in enumerate(node.children):
                self._condition(child, f"{path}.children[{index}]", depth + 1, issues)
            return
        expected = getattr(self.fields, "expected_types", lambda _name: None)(node.field)
        if expected is None or self.fields.get(node.field) is None:
            issues.append(ValidationIssue(error_code="UNKNOWN_FIELD", json_path=f"{path}.field", message="Field is not registered."))
            return
        if not self.operators.supports(node.operator, expected[0] if isinstance(expected, tuple) else expected):
            issues.append(ValidationIssue(error_code="UNKNOWN_OPERATOR", json_path=f"{path}.operator", message="Operator is not registered or incompatible."))
        if expected and not self.value_types.valid(node.value, expected, node.operator):
            issues.append(ValidationIssue(error_code="INVALID_VALUE_TYPE", json_path=f"{path}.value", message="Condition value has an invalid type."))

    def _report(self, issues: list[ValidationIssue]) -> ValidationReport:
        return ValidationReport(validation_status="FAILED" if issues else "PASSED", errors=issues, registry_versions={"fields": self.fields.version, "operators": self.operators.version, "actions": self.actions.version})


def _normalize(node: Any) -> Any:
    if isinstance(node, dict):
        return tuple((key, _normalize(value)) for key, value in sorted(node.items()) if key not in {"status", "version", "rule_id", "parent_rule"})
    if isinstance(node, list):
        return tuple(_normalize(value) for value in node)
    return node


def compare_semantics(original: dict[str, Any], proposed: dict[str, Any]) -> ChangeDiff:
    old_rule = original.get("rule", {})
    new_rule = proposed.get("rule", {})
    old_conditions = _normalize(old_rule.get("conditions"))
    new_conditions = _normalize(new_rule.get("conditions"))
    old_actions = _normalize(old_rule.get("actions"))
    new_actions = _normalize(new_rule.get("actions"))
    if old_conditions == new_conditions and old_actions == new_actions:
        return ChangeDiff(unchanged_elements=["rule.conditions", "rule.actions"])
    return ChangeDiff(modified_elements=["rule.conditions", "rule.actions"], unchanged_elements=["rule.metadata", "rule.configuration"], justifications=[{"path": "rule.conditions", "reason": "Approved obligation requirements"}])
