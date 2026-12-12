"""Separate execution validity from trusted historical quality evidence."""
from abc import ABC, abstractmethod
from copy import deepcopy
from hashlib import sha256
import json
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from .sandbox import PrismSandbox
from .prism.generation import Condition
from .prism.validator import DslValidator
from .prism.registries import DefaultFieldRegistry, DefaultOperatorRegistry, DefaultActionRegistry


class QualityPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    minimum_labelled_records: int = Field(default=1, ge=1)
    minimum_label_coverage: float = Field(default=1, gt=0, le=1)
    minimum_accuracy: float = Field(default=1, ge=0, le=1)
    minimum_precision: float | None = Field(default=None, ge=0, le=1)
    minimum_recall: float | None = Field(default=None, ge=0, le=1)
    require_action_labels: bool = False
    minimum_action_agreement: float = Field(default=1, ge=0, le=1)


class BacktestPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    minimum_records: int = Field(default=1, ge=1)
    maximum_error_ratio: float = Field(default=0, ge=0, le=1)
    # Legacy knobs remain parseable; match frequency is diagnostic, not quality.
    minimum_match_ratio: float = Field(default=0, ge=0, le=1)
    maximum_match_ratio: float = Field(default=1, ge=0, le=1)
    mode: Literal["quality_required", "technical_only"] = "quality_required"
    quality: QualityPolicy = Field(default_factory=QualityPolicy)


class BacktestDataSource(ABC):
    @abstractmethod
    def snapshot(self, fields, limit):
        """Return metadata and detached fixtures. Trust is server-owned."""


class FrozenBacktestSource(BacktestDataSource):
    """One snapshot per engineering invocation; raw records never enter prompts."""
    def __init__(self, source):
        self.source, self.cached = source, None

    def snapshot(self, fields, limit):
        if self.cached is None:
            selected = sorted(self.source.mapping.fields) if hasattr(self.source, "mapping") else fields
            self.cached = deepcopy(self.source.snapshot(selected, limit))
        metadata, records = deepcopy(self.cached)
        metadata["expectations_frozen"] = True
        return metadata, records


def approval_eligible(report):
    """Accepted-only legacy reports require reassessment before approval."""
    return (report.get("accepted") is True and report.get("execution_status") == "PASS"
            and report.get("quality_status") == "PASS" and report.get("mode") == "quality_required")


def _leaves(node):
    if isinstance(node, Condition):
        yield node
    else:
        for child in node.children:
            yield from _leaves(child)


def backtest(dsl, source, fields, policy, limits):
    from .history_repository import HistorySourceError
    result = {"report_version": 2, "mode": policy.mode, "execution_status": "FAIL",
              "quality_status": "NOT_EVALUATED", "accepted": False, "repair_eligible": False,
              "records_evaluated": 0}

    def fail(code, reason):
        return {**result, "execution_reason": reason, "reason_code": code, "reason": reason,
                "quality_reason": "Execution failure prevented quality evaluation"}

    try:
        types = {}
        for leaf in _leaves(dsl.rule.conditions):
            values = leaf.value if leaf.operator == "IN" and isinstance(leaf.value, list) else [leaf.value]
            scalar_types = {type(v) for v in values}
            if not scalar_types or not scalar_types <= {str, bool, int, float}:
                return fail("INVALID_CANDIDATE", "Unsupported candidate value types")
            expected = (int, float) if scalar_types <= {int, float} else tuple(scalar_types)
            if len(expected) > 1 and expected != (int, float):
                return fail("INVALID_CANDIDATE", "Incompatible candidate value types")
            if leaf.field in types and types[leaf.field] != expected:
                return fail("INVALID_CANDIDATE", "Inconsistent candidate field types")
            types[leaf.field] = expected
        _, validation = DslValidator(DefaultFieldRegistry(types), DefaultOperatorRegistry(), DefaultActionRegistry()).validate(dsl.model_dump(mode="json"))
        if validation.errors or dsl.rule.configuration.enabled or set(fields) != set(types):
            return fail("INVALID_CANDIDATE", "Historical replay requires a validated disabled candidate and exact fields")
    except (ValueError, TypeError, AttributeError):
        return fail("INVALID_CANDIDATE", "Historical candidate validation failed")
    if source is None:
        return fail("SOURCE_CONFIGURATION", "REA_HISTORY_MAPPING is not configured")
    try:
        metadata, records = source.snapshot(fields, limits.max_cases)
    except HistorySourceError as exc:
        return fail("SOURCE_FAILURE", str(exc))
    except Exception:
        return fail("SOURCE_FAILURE", "Historical source or mapping failed; details withheld")
    if not isinstance(metadata, dict) or not isinstance(records, list) or len(records) > limits.max_cases:
        return fail("SOURCE_BOUNDS", "Invalid historical snapshot or record limit exceeded")
    result["source"] = metadata
    sandbox = PrismSandbox(limits)
    matched = errors = labelled = tp = tn = fp = fn = action_labels = action_correct = invalid_labels = 0
    actions = {}
    trusted = metadata.get("labels_trusted") is True and bool(metadata.get("label_reference"))
    for record in records:
        try:
            fixture = record["fixture"]
            if any(type(fixture.get(name)) not in types[name] for name in fields):
                raise ValueError("Missing, null or incompatible historical input")
            evaluated = sandbox.evaluate(dsl, fixture)
            positive = evaluated.decision.value == "MATCH"
            matched += positive
            for action in evaluated.actions:
                actions[action] = actions.get(action, 0) + 1
            expected = record.get("expected")
            valid_label = type(expected) is str and expected in ("MATCH", "NO_MATCH")
            if expected is not None and not valid_label:
                invalid_labels += 1
            if trusted and valid_label:
                labelled += 1
                truth = expected == "MATCH"
                tp += positive and truth
                tn += not positive and not truth
                fp += positive and not truth
                fn += not positive and truth
                expected_actions = record.get("expected_actions")
                if isinstance(expected_actions, list) and all(
                    isinstance(a, dict) and set(a) == {"action_type", "parameters"}
                    and isinstance(a["parameters"], dict) and isinstance(a["action_type"], str)
                    and DefaultActionRegistry().validate(a["action_type"], a["parameters"]) is None
                    for a in expected_actions
                ) and (truth or not expected_actions):
                    action_labels += 1
                    action_correct += expected_actions == [a.model_dump() for a in evaluated.action_details]
        except (ValueError, TypeError, KeyError, AttributeError):
            errors += 1
    total = len(records)
    def ratio(n, d): return n / d if d else None
    metrics = {"labelled_records": labelled, "label_coverage": labelled / total if total else 0,
               "invalid_labels": invalid_labels, "true_positives": tp, "true_negatives": tn,
               "false_positives": fp, "false_negatives": fn, "accuracy": ratio(tp+tn, labelled),
               "precision": ratio(tp, tp+fp), "recall": ratio(tp, tp+fn),
               "action_labelled_records": action_labels, "action_agreement": ratio(action_correct, action_labels)}
    result.update(dataset_hash=sha256(json.dumps(records, sort_keys=True, default=str).encode()).hexdigest(),
                  records_evaluated=total, applicable_matched=matched, non_applicable=total-matched-errors,
                  data_validation_errors=errors, actions_produced=actions, match_ratio=matched/total if total else 0,
                  quality_metrics=metrics)
    if labelled:
        result["labelled_accuracy"] = {"labelled_records": labelled, "correct": tp+tn, "ratio": metrics["accuracy"]}
    if total < policy.minimum_records or errors/total > policy.maximum_error_ratio:
        return fail("EXECUTION_THRESHOLDS", "Minimum records or maximum evaluation error ratio not met")
    result.update(execution_status="PASS", execution_reason="Technical execution thresholds met")
    q = policy.quality
    sufficient = (trusted and labelled >= q.minimum_labelled_records and metrics["label_coverage"] >= q.minimum_label_coverage
                  and (not q.require_action_labels or action_labels == labelled))
    thresholds = [("accuracy", q.minimum_accuracy), ("precision", q.minimum_precision), ("recall", q.minimum_recall)]
    if q.require_action_labels:
        thresholds.append(("action_agreement", q.minimum_action_agreement))
    sufficient = sufficient and all(metrics[k] is not None for k, threshold in thresholds if threshold is not None)
    if policy.mode == "technical_only":
        status, reason = "NOT_EVALUATED", "Explicit technical-only replay; not approval eligible"
    elif not sufficient:
        status, reason = "INSUFFICIENT_EVIDENCE", "Trusted labels, coverage or defined quality metrics are insufficient"
    else:
        passed = all(metrics[k] >= threshold for k, threshold in thresholds if threshold is not None)
        status = "PASS" if passed else "FAIL"
        reason = "Trusted labelled quality thresholds met" if passed else "Trusted labelled quality thresholds not met"
    result.update(quality_status=status, quality_reason=reason, reason=reason,
                  accepted=status == "PASS" and policy.mode == "quality_required",
                  repair_eligible=status == "FAIL" and errors == 0 and metadata.get("expectations_frozen") is True)
    return result
