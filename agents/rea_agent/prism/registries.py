"""Versioned registries used by deterministic T06 validation."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class FieldRegistry(ABC):
    version = "1.0"

    @abstractmethod
    def get(self, name: str) -> type | None: ...


class OperatorRegistry(ABC):
    version = "1.0"

    @abstractmethod
    def supports(self, operator: str, value_type: type) -> bool: ...


class ValueTypeRegistry(ABC):
    version = "1.0"

    @abstractmethod
    def valid(self, value: Any, expected: tuple[type, ...], operator: str) -> bool: ...


class ActionRegistry(ABC):
    version = "1.0"

    @abstractmethod
    def validate(self, action_type: str, parameters: dict[str, Any]) -> str | None: ...

    @abstractmethod
    def compatible(self, previous: str | None, current: str) -> bool: ...


class DefaultFieldRegistry(FieldRegistry):
    def __init__(self, fields=None):
        self._fields = dict(fields or {})

    def get(self, name: str) -> type | None:
        value = self._fields.get(name)
        return value[0] if value else None

    def expected_types(self, name: str) -> tuple[type, ...] | None:
        return self._fields.get(name)


class DefaultOperatorRegistry(OperatorRegistry):
    _operators = {"EQ", "NEQ", "GTE", "LTE", "GT", "LT", "IN"}

    def supports(self, operator: str, value_type: type) -> bool:
        if operator not in self._operators:
            return False
        if operator == "NEQ":
            return value_type in {str, bool, int, float}
        if operator in {"GTE", "LTE", "GT", "LT"}:
            return value_type in {int, float}
        return True


class DefaultValueTypeRegistry(ValueTypeRegistry):
    def valid(self, value: Any, expected: tuple[type, ...], operator: str) -> bool:
        if operator == "IN":
            return isinstance(value, list) and bool(value) and all(type(item) in expected for item in value)
        return type(value) in expected


class DefaultActionRegistry(ActionRegistry):
    _required = {"BLOCK": set(), "GENERATE_ALERT": {"severity"}, "ALERT": {"severity"}}

    def validate(self, action_type: str, parameters: dict[str, Any]) -> str | None:
        required = self._required.get(action_type)
        if required is None:
            return "UNKNOWN_ACTION"
        if set(parameters) - required:
            return "UNKNOWN_ACTION_PARAMETER"
        if not required.issubset(parameters):
            return "MISSING_ACTION_PARAMETER"
        if "severity" in parameters and not isinstance(parameters["severity"], str):
            return "INVALID_ACTION_PARAMETER_TYPE"
        return None

    def compatible(self, previous: str | None, current: str) -> bool:
        return not (previous == "BLOCK" and current == "BLOCK")
