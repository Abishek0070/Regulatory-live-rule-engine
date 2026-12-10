"""Deterministic PrismDsl-to-text DSL serializer (T09.2).

Converts validated ``PrismDsl`` models (or validated ``DraftRulePackage``s) into
canonical, human-readable text DSL without calling any LLM, regenerating logic,
or mutating rule semantics. Upstream T06 validation remains the caller's
responsibility when passing ``PrismDsl`` directly.
"""
from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
import math
from typing import Any

from .generation import (
    Condition,
    ConditionGroup,
    ConditionNode,
    DraftRulePackage,
    PrismDsl,
    RuleAction,
)
from .registries import (
    ActionRegistry,
    DefaultActionRegistry,
    DefaultFieldRegistry,
    DefaultOperatorRegistry,
    DefaultValueTypeRegistry,
    FieldRegistry,
    OperatorRegistry,
    ValueTypeRegistry,
)


class DslSerializationError(Exception):
    """Raised when a PrismDsl or DraftRulePackage cannot be safely serialized."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _escape_string(value: str) -> str:
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", "\\r")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def _format_value(value: Any, *, allow_list: bool = False) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise DslSerializationError("UNSUPPORTED_VALUE", "Non-finite Decimal value is not supported.")
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise DslSerializationError("UNSUPPORTED_VALUE", "Non-finite float value is not supported.")
        return repr(value)
    if isinstance(value, str):
        return _escape_string(value)
    if isinstance(value, list):
        if not allow_list:
            raise DslSerializationError("UNSUPPORTED_VALUE", "List values are only supported with the IN operator.")
        rendered_items = [_format_value(item, allow_list=False) for item in value]
        return "[" + ", ".join(rendered_items) + "]"
    raise DslSerializationError(
        "UNSUPPORTED_VALUE",
        f"Unsupported DSL value type '{type(value).__name__}'.",
    )


class PrismDslSerializer:
    """Deterministic serializer converting validated PrismDsl JSON into text DSL."""

    def __init__(
        self,
        fields: FieldRegistry | None = None,
        operators: OperatorRegistry | None = None,
        actions: ActionRegistry | None = None,
        value_types: ValueTypeRegistry | None = None,
    ) -> None:
        self.fields = fields or DefaultFieldRegistry()
        self.operators = operators or DefaultOperatorRegistry()
        self.actions = actions or DefaultActionRegistry()
        self.value_types = value_types or DefaultValueTypeRegistry()

    @staticmethod
    def _extract_dsl(source: PrismDsl | DraftRulePackage) -> PrismDsl:
        if isinstance(source, DraftRulePackage):
            if source.generation_status != "DRAFT_GENERATED":
                raise DslSerializationError(
                    "UNVALIDATED_PACKAGE",
                    f"Cannot serialize package with generation_status '{source.generation_status}'.",
                )
            if source.validation_report.validation_status != "PASSED":
                raise DslSerializationError(
                    "UNVALIDATED_PACKAGE",
                    f"Cannot serialize package with validation_status '{source.validation_report.validation_status}'.",
                )
            if source.rule_dsl is None:
                raise DslSerializationError("MISSING_RULE_DSL", "DraftRulePackage has no rule_dsl.")
            return source.rule_dsl
        if isinstance(source, PrismDsl):
            return source
        raise DslSerializationError(
            "INVALID_INPUT",
            f"Expected PrismDsl or DraftRulePackage, got '{type(source).__name__}'.",
        )

    def _serialize_condition(self, node: ConditionNode, *, is_root: bool = False) -> str:
        if isinstance(node, Condition):
            expected_type = self.fields.get(node.field)
            if expected_type is None:
                raise DslSerializationError(
                    "UNSUPPORTED_FIELD",
                    f"Field '{node.field}' is not registered.",
                )
            if not self.operators.supports(node.operator, expected_type):
                raise DslSerializationError(
                    "UNSUPPORTED_OPERATOR",
                    f"Operator '{node.operator}' is not supported for field '{node.field}'.",
                )
            expected_tuple = getattr(self.fields, "expected_types", lambda _n: (expected_type,))(node.field)
            if not isinstance(node.value, Decimal):
                if expected_tuple and not self.value_types.valid(node.value, expected_tuple, node.operator):
                    raise DslSerializationError(
                        "UNSUPPORTED_VALUE",
                        f"Value for field '{node.field}' with operator '{node.operator}' is invalid.",
                    )
            elif expected_tuple and int not in expected_tuple and float not in expected_tuple:
                raise DslSerializationError(
                    "UNSUPPORTED_VALUE",
                    f"Decimal value is not valid for non-numeric field '{node.field}'.",
                )
            formatted_val = _format_value(node.value, allow_list=(node.operator == "IN"))
            return f"{node.field} {node.operator} {formatted_val}"

        if isinstance(node, ConditionGroup):
            if node.logical_operator not in {"AND", "OR"}:
                raise DslSerializationError(
                    "UNSUPPORTED_LOGICAL_OPERATOR",
                    f"Logical operator '{node.logical_operator}' is not supported.",
                )
            if not node.children:
                raise DslSerializationError(
                    "EMPTY_CONDITION_GROUP",
                    "ConditionGroup must contain at least one child.",
                )
            parts = [self._serialize_condition(child, is_root=False) for child in node.children]
            joined = f" {node.logical_operator} ".join(parts)
            return joined if is_root else f"({joined})"

        raise DslSerializationError(
            "UNSUPPORTED_CONDITION_NODE",
            f"Unsupported condition node '{type(node).__name__}'.",
        )

    def _serialize_actions(self, actions: list[RuleAction]) -> str:
        if not actions:
            raise DslSerializationError("MISSING_ACTIONS", "Rule must define at least one action.")
        rendered: list[str] = []
        previous: str | None = None
        for action in actions:
            err = self.actions.validate(action.action_type, action.parameters)
            if err:
                raise DslSerializationError(
                    "UNSUPPORTED_ACTION",
                    f"Action '{action.action_type}' failed validation ({err}).",
                )
            if not self.actions.compatible(previous, action.action_type):
                raise DslSerializationError(
                    "INCOMPATIBLE_ACTION_SEQUENCE",
                    f"Action '{action.action_type}' cannot follow '{previous}'.",
                )
            previous = action.action_type
            params = ", ".join(
                f"{key}={_format_value(action.parameters[key], allow_list=False)}"
                for key in sorted(action.parameters)
            )
            rendered.append(f"{action.action_type}({params})")
        return ", ".join(rendered)

    def serialize_rule(self, source: PrismDsl | DraftRulePackage) -> str:
        """Serialize a single validated PrismDsl or DraftRulePackage to text DSL."""
        dsl = self._extract_dsl(source)
        rule = dsl.rule

        lines = [
            f"RULE {rule.rule_id} VERSION {rule.version} {_escape_string(rule.metadata.name)}",
            f"CLASSIFICATION {rule.classification}",
        ]
        if rule.parent_rule is not None:
            lines.append(
                f"PARENT {rule.parent_rule.rule_id} VERSION {rule.parent_rule.version} "
                f"CHECKSUM {_escape_string(rule.parent_rule.checksum)}"
            )
        lines.extend(
            [
                f"PRIORITY {rule.metadata.priority}",
                f"ENABLED {'true' if rule.configuration.enabled else 'false'}",
                "",
                "WHEN (",
                f"    {self._serialize_condition(rule.conditions, is_root=True)}",
                ")",
                "",
                f"THEN {self._serialize_actions(rule.actions)}",
                "",
                f"SEVERITY {rule.metadata.severity}",
                f"EFFECTIVE_DATE {_escape_string(rule.metadata.effective_date)}",
            ]
        )
        evidence_rendered = ", ".join(
            _escape_string(ref) for ref in rule.traceability.evidence_references
        )
        lines.append(
            "TRACE "
            f"obligation={_escape_string(rule.traceability.obligation_id)} "
            f"document={_escape_string(rule.traceability.regulatory_source.document_id)} "
            f"clause={_escape_string(rule.traceability.regulatory_source.clause_id)} "
            f"evidence=[{evidence_rendered}]"
        )
        return "\n".join(lines)

    def serialize_rules(self, sources: Sequence[PrismDsl | DraftRulePackage]) -> str:
        """Deterministically compose multiple validated rules into a combined DSL string."""
        if not sources:
            raise DslSerializationError(
                "EMPTY_RULES_INPUT",
                "At least one validated rule is required for multi-rule serialization.",
            )
        extracted: list[PrismDsl] = []
        seen_ids: set[str] = set()
        for src in sources:
            dsl = self._extract_dsl(src)
            rid = dsl.rule.rule_id
            if rid in seen_ids:
                raise DslSerializationError(
                    "DUPLICATE_RULE_ID",
                    f"Duplicate rule_id '{rid}' cannot appear in combined DSL output.",
                )
            seen_ids.add(rid)
            extracted.append(dsl)

        ordered = sorted(extracted, key=lambda d: (d.rule.rule_id, d.rule.version))
        serialized = [self.serialize_rule(dsl) for dsl in ordered]
        return "\n".join(serialized)
