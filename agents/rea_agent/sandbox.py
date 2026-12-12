"""Bounded interpretation only: no generated code or external capabilities."""
import json
from time import monotonic
from pydantic import BaseModel, ConfigDict, Field
from .prism.evaluator import PrismEvaluator


class SandboxLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    timeout_seconds: float = Field(default=5, gt=0, le=60)
    max_cases: int = Field(default=1000, ge=1, le=100000)
    max_fixture_bytes: int = Field(default=65536, ge=1, le=1000000)
    max_rule_bytes: int = Field(default=65536, ge=1, le=1000000)
    max_depth: int = Field(default=24, ge=1, le=64)
    max_nodes: int = Field(default=2048, ge=1, le=10000)


class PrismSandbox:
    def __init__(self, limits=None):
        self.limits = limits or SandboxLimits()
        self.started = monotonic()
        self.count = 0

    def _bounded(self, value, maximum):
        pending = [(value, 0)]
        nodes = 0
        while pending:
            item, depth = pending.pop()
            nodes += 1
            if depth > self.limits.max_depth or nodes > self.limits.max_nodes:
                raise ValueError("PRISM structural limit exceeded")
            if isinstance(item, dict):
                pending.extend((v, depth+1) for v in item.values())
            elif isinstance(item, list):
                pending.extend((v, depth+1) for v in item)
            elif item is not None and type(item) not in (str, bool, int, float):
                raise ValueError("Unsupported fixture value")
        if len(json.dumps(value, allow_nan=False).encode()) > maximum:
            raise ValueError("PRISM size limit exceeded")

    def evaluate(self, dsl, fixture):
        self.count += 1
        if self.count > self.limits.max_cases or monotonic()-self.started > self.limits.timeout_seconds:
            raise ValueError("PRISM execution budget exceeded")
        self._bounded(dsl.model_dump(mode="json"), self.limits.max_rule_bytes)
        self._bounded(fixture, self.limits.max_fixture_bytes)
        result = PrismEvaluator().evaluate(dsl, fixture)
        if monotonic()-self.started > self.limits.timeout_seconds:
            raise ValueError("PRISM deadline exceeded")
        return result
