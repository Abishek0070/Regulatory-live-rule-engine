"""PRISM draft engineering. Each graph invocation owns one obligation."""
from hashlib import sha256
import json
from typing import Literal, TypedDict
from uuid import NAMESPACE_URL, uuid5

import httpx
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field

from .prism.evaluator import PrismEvaluator, _compare
from .prism.generation import Condition, PrismDsl
from .prism.registries import DefaultActionRegistry, DefaultFieldRegistry, DefaultOperatorRegistry
from .prism.serializer import PrismDslSerializer
from .prism.validator import DslValidator
from .config import ReaSettings
from .context_security import build_model_context
from .providers import create_provider, ProviderFailure, ProviderOutputError
from .sandbox import PrismSandbox
from .backtesting import backtest, FrozenBacktestSource
from .prompt_registry import prompt


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()


class Instance(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Assessment(Instance):
    executable: bool
    reason: str = Field(min_length=1)
    dependencies: list[str]


class Case(Instance):
    id: str = Field(min_length=1)
    scenario: str = Field(min_length=1)
    justification: str = Field(min_length=1)
    fixture: dict
    expected: Literal["MATCH", "NO_MATCH"]
    actions: list[dict]


class Suite(Instance):
    cases: list[Case] = Field(min_length=2)


class State(TypedDict, total=False):
    context: dict
    suite: str
    rule: dict
    attempts: int
    report: dict
    status: str


TYPES = {"text": (str,), "character varying": (str,), "boolean": (bool,),
         "integer": (int,), "bigint": (int,), "smallint": (int,), "numeric": (int, float),
         "double precision": (int, float), "real": (int, float)}


class Provider:
    def __init__(self, client):
        self.settings = ReaSettings.from_env()
        self.adapter = create_provider(client, self.settings.provider)
        self.model = self.settings.provider.model
        self.version = self.settings.prompt_version

    def __call__(self, instruction, data, schema):
        safe, _metadata = build_model_context(data, policy=self.settings.security)
        if len(canonical(safe)) > self.settings.context_character_budget:
            raise ProviderFailure("REA context exceeds configured budget")
        for attempt in range(self.settings.structured_output_retries + 1):
            try:
                return schema.model_validate_json(self.adapter.generate(instruction, safe, schema))
            except (ProviderOutputError, ValueError) as exc:
                if isinstance(exc, ProviderFailure) and not isinstance(exc, ProviderOutputError):
                    raise
                if attempt == self.settings.structured_output_retries:
                    raise ProviderFailure("Structured output retry budget exhausted") from None
                # Do not echo potentially secret-bearing invalid output or validation input.
                instruction += "\nThe previous response was invalid. Return only valid JSON conforming exactly to the supplied schema."


class FixtureCondition(Instance):
    field: str
    operator: Literal["EQ", "LT", "LTE", "GT", "GTE", "IN"]
    value: str | bool | int | float | list[str | bool | int | float]


class FixtureOutcome(Instance):
    decision: Literal["APPLICABLE", "NOT_APPLICABLE", "DATA_ERROR"]
    outputs: dict[str, str | bool | int | float] = Field(default_factory=dict)


class ProposedTest(Instance):
    id: str = Field(min_length=1)
    scenario: str = Field(min_length=1)
    justification: str = Field(min_length=1)
    fixture: dict
    expected: FixtureOutcome


class ProposedRule(Instance):
    name: str = Field(min_length=1)
    inputs: dict[str, str]
    applicability: str = Field(min_length=1)
    decision_logic: str = Field(min_length=1)
    assumptions: list[str]
    conditions: list[FixtureCondition] = Field(default_factory=list)
    output_fields: dict[str, str] = Field(default_factory=dict)
    unsupported_reason: str | None = None
    test_cases: list[ProposedTest] = Field(min_length=2)


def evaluate_proposed(draft, fixture):
    for condition in draft.conditions:
        value = fixture.get(condition.field)
        if type(value) not in (str, int, float, bool):
            return FixtureOutcome(decision="DATA_ERROR")
        if not _compare(condition.operator, value, condition.value):
            return FixtureOutcome(decision="NOT_APPLICABLE")
    outputs = {name: fixture.get(field) for name, field in draft.output_fields.items()}
    if any(type(value) not in (str, int, float, bool) for value in outputs.values()):
        return FixtureOutcome(decision="DATA_ERROR")
    return FixtureOutcome(decision="APPLICABLE", outputs=outputs)


def leaves(node):
    if isinstance(node, Condition):
        yield node
    else:
        for child in node.children:
            yield from leaves(child)


def engineer(context, generate, emit, retries=None, *, settings=None, backtest_source=None, frozen_suite=None):
    """One initial draft plus max_internal_repairs; retries is a legacy override.

    Each draft call independently allows the provider's structured-output retries.
    Human rejection rounds have a separate limit and reuse the frozen suite.
    """
    configured = settings is not None
    settings = settings or ReaSettings()
    max_internal_repairs = settings.max_internal_repairs if retries is None else ReaSettings(max_internal_repairs=retries).max_internal_repairs
    fields = DefaultFieldRegistry({field: TYPES[kind] for field, kind in context["fields"].items() if kind in TYPES})
    validator = DslValidator(fields, DefaultOperatorRegistry(), DefaultActionRegistry())
    history = []
    history_source = FrozenBacktestSource(backtest_source) if backtest_source is not None else None
    oid = context["obligation_id"]

    def event(stage, **detail):
        emit(stage, {"obligation_id": oid, **detail})

    def assess(state):
        event("OBLIGATION_STARTED", context=context)
        event("CONTEXT_RETRIEVED")
        inputs = {k: v for k, v in context.items() if k not in {"gaps", "rationale", "tag"}}
        inputs["fields"] = {name: kind for name, kind in context["fields"].items() if fields.get(name)}
        verdict = generate(prompt("assessment", settings.prompt_version), inputs, Assessment)
        allowed = verdict.executable and bool(context["citations"]) and bool(verdict.dependencies) and all(fields.get(d) for d in verdict.dependencies)
        reasons = []
        if not context["citations"]:
            reasons.append("Regulatory source citations are missing.")
        if verdict.executable and (not verdict.dependencies or any(not fields.get(d) for d in verdict.dependencies)):
            reasons.append("The proposed inputs could not be bound to supported banking fields.")
        verdict = Assessment(executable=bool(allowed), reason=" ".join(reasons) or verdict.reason,
                             dependencies=[d for d in verdict.dependencies if fields.get(d)])
        event("FEASIBILITY_ASSESSED", assessment=verdict.model_dump())
        return {"status": "READY" if allowed else "REVIEW_REQUIRED", "report": verdict.model_dump()}

    def tests(state):
        if frozen_suite is not None:
            Suite.model_validate_json(frozen_suite)
            return {"suite": frozen_suite}
        suite = generate(prompt("tests", settings.prompt_version), context, Suite)
        if len({case.id for case in suite.cases}) != len(suite.cases):
            raise ValueError("Duplicate test IDs")
        if len(suite.cases) > settings.max_test_cases:
            raise ValueError("Independent test count exceeds configured limit")
        if {case.expected for case in suite.cases} != {"MATCH", "NO_MATCH"}:
            raise ValueError("Independent tests must exercise both decisions")
        if any(case.expected == "NO_MATCH" and case.actions for case in suite.cases):
            raise ValueError("An unmatched PRISM rule cannot emit actions")
        raw = suite.model_dump()
        event("TEST_CASES_GENERATED", **raw)
        return {"suite": canonical(raw)}

    def draft(state):
        attempt = state.get("attempts", 0) + 1
        data = dict(context)
        if history:
            event("RULE_REPAIR_STARTED", attempt=attempt)
            data["previous_attempt"] = history[-1]
        strategy = context.get("strategy")
        instruction = prompt(strategy or "NEW", settings.prompt_version)
        if history:
            instruction += prompt("repair", settings.prompt_version)
        if context.get("rejection_feedback"):
            instruction += prompt("rejection", settings.prompt_version)
        try:
            candidate = generate(instruction, data, PrismDsl)
        except (ProviderFailure, ValueError):
            return {"rule": {}, "attempts": attempt}
        rule = candidate.rule
        rule.rule_id = str(uuid5(NAMESPACE_URL, context["workflow_id"] + "/" + oid))
        rule.version = 1
        rule.configuration.enabled = False
        raw = candidate.model_dump(mode="json")
        event("RULE_DRAFTED" if attempt == 1 else "RULE_REVISED", attempt=attempt, prism=raw)
        return {"rule": raw, "attempts": attempt}

    def execute(state):
        sandbox = PrismSandbox(settings.sandbox)
        dsl, validation = validator.validate(state["rule"])
        errors = [i.model_dump() for i in validation.errors]
        if dsl is None:
            report = {"validation": errors, "tests": [], "coverage": {}, "suite_hash": digest(json.loads(state["suite"]))}
            report["metrics"] = settings.test_policy.evaluate(report, state["attempts"])
            history.append({"rule": state["rule"], "report": report})
            event("RULE_VALIDATED", errors=errors)
            return {"report": report, "status": "TEST_FAILED"}
        rule = dsl.rule
        trace = rule.traceability
        refs = {str(c.get("ref")) for c in context["citations"] if c.get("ref")}
        if (trace.obligation_id != oid or trace.regulatory_source.document_id != context["document_id"]
                or trace.regulatory_source.clause_id not in refs or not set(trace.evidence_references) <= refs):
            errors.append({"error_code": "INVALID_LINEAGE"})
        if rule.classification == "FULL" or (context["tag"] == "NEW" and rule.classification != "NEW"):
            errors.append({"error_code": "INVALID_CLASSIFICATION"})
        if rule.parent_rule and rule.parent_rule.model_dump() not in context.get("parents", []):
            errors.append({"error_code": "UNVERIFIED_PARENT"})
        report = {"validation": errors, "tests": [], "coverage": {}, "suite_hash": digest(json.loads(state["suite"]))}
        event("RULE_VALIDATED", errors=errors)
        if not errors:
            report["dsl"] = PrismDslSerializer(fields=fields).serialize_rule(dsl)
            decisions = set()
            observed = {}
            fixtures = []
            for case in Suite.model_validate_json(state["suite"]).cases:
                event("TEST_STARTED", id=case.id)
                try:
                    result = sandbox.evaluate(dsl, case.fixture)
                except (ValueError, TypeError):
                    errors.append({"error_code": "EXECUTION_LIMIT_OR_DATA_ERROR", "test_id": case.id})
                    break
                actual = {"expected": result.decision.value, "actions": [a.model_dump() for a in result.action_details]}
                passed = actual == {"expected": case.expected, "actions": case.actions}
                record = {"id": case.id, "actual": actual, "passed": passed,
                          "failure_reason": None if passed else "Decision or ordered action details differ from frozen expectations"}
                report["tests"].append(record)
                event("TEST_COMPLETED", **record)
                decisions.add(result.decision.value)
                fixtures.append(case.fixture)
                for key, value in result.leaves.items():
                    observed.setdefault(key, set()).add(value)
            boundaries = []
            for leaf in leaves(rule.conditions):
                if type(leaf.value) in (int, float):
                    vals = [f[leaf.field] for f in fixtures if type(f.get(leaf.field)) in (int, float)]
                    boundaries.append(any(v < leaf.value for v in vals) and leaf.value in vals and any(v > leaf.value for v in vals))
            report["coverage"] = {"conditions": all(len(v) == 2 for v in observed.values()),
                "decisions": len(decisions) == 2, "actions": any(t["passed"] and t["actual"]["actions"] for t in report["tests"]),
                "boundaries": all(boundaries)}
            event("COVERAGE_EVALUATED", **report["coverage"])
        report["metrics"] = settings.test_policy.evaluate(report, state["attempts"])
        passed = report["metrics"]["accepted"]
        if any(e.get("error_code") == "EXECUTION_LIMIT_OR_DATA_ERROR" for e in errors):
            report["reason"] = "Independent test execution failed; investigate data or execution limits before redrafting"
            history.append({"rule": state["rule"], "report": report})
            return {"report": report, "status": "REVIEW_REQUIRED"}
        if passed and configured:
            event("BACKTEST_STARTED")
            report["backtesting"] = backtest(dsl, history_source,
                sorted({leaf.field for leaf in leaves(rule.conditions)}), settings.backtest_policy, settings.sandbox)
            passed = report["backtesting"]["accepted"]
            event("BACKTEST_COMPLETED", **report["backtesting"])
            if not passed and not report["backtesting"]["repair_eligible"]:
                report["reason"] = report["backtesting"]["reason"]
                history.append({"rule": state["rule"], "report": report})
                event("RULE_TESTED", passed=False)
                return {"report": report, "status": "REVIEW_REQUIRED"}
        history.append({"rule": state["rule"], "report": report})
        event("RULE_TESTED", passed=passed)
        return {"report": report, "status": ("AWAITING_HUMAN_REVIEW" if configured else "TESTED") if passed else "TEST_FAILED"}

    builder = StateGraph(State)
    for name, fn in (("assess", assess), ("tests", tests), ("draft", draft), ("execute", execute)):
        builder.add_node(name, fn)
    builder.add_edge(START, "assess")
    builder.add_conditional_edges("assess", lambda s: "tests" if s["status"] == "READY" else END)
    builder.add_edge("tests", "draft")
    builder.add_edge("draft", "execute")
    # attempts includes the initial generation; repairs are attempts minus one.
    builder.add_conditional_edges("execute", lambda s: "draft" if s["status"] == "TEST_FAILED" and s["attempts"] <= max_internal_repairs else END)
    try:
        result = builder.compile().invoke({"context": context}, {"recursion_limit": 10 + 3 * max_internal_repairs})
    except (ValueError, KeyError, httpx.HTTPError, IndexError, TypeError) as exc:
        result = {"status": "TECHNICAL_FAILURE", "context": context, "report": {"error": str(exc) if isinstance(exc, ProviderFailure) else type(exc).__name__}}
    if configured and result["status"] == "TEST_FAILED":
        result["status"] = "REVIEW_REQUIRED"
        result["report"]["reason"] = "Internal repair attempts exhausted"
    event(result["status"], report=result["report"])
    return {**result, "history": history}
