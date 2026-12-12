"""P2 evaluation compatibility: prism_rules.evaluator against REA's own PrismEvaluator.

Every comparison checks the decision, the complete ordered action list with parameters, and the
per-leaf results. Readable examples come first; generated cases follow with fixed seeds.
"""
import math
import random
from decimal import Decimal

import pytest

from prism_rules.evaluator import UnsupportedRule, evaluate
from prism_rules_examples import EXAMPLES
from prism_rule_gen import (FIELDS, deep_chain, doc, random_actions, random_record, random_tree,
                            rea_evaluate, rea_validate)

ALERT_THEN_BLOCK = [{"action_type": "GENERATE_ALERT", "parameters": {"severity": "high"}},
                    {"action_type": "BLOCK", "parameters": {}}]


def ours(document, record):
    result = evaluate(document, record)
    return result.decision, result.actions, result.leaves


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_readable_examples_match_rea_and_the_stated_expectation(name):
    conditions, record, expected = EXAMPLES[name]
    document = doc(conditions, ALERT_THEN_BLOCK)
    assert rea_validate(document).validation_status == "PASSED"
    rea = rea_evaluate(document, record)
    assert ours(document, record) == rea
    assert rea[0] == expected
    assert rea[1] == (ALERT_THEN_BLOCK if expected == "MATCH" else [])


def test_action_parameters_are_copies_and_the_rule_is_unchanged():
    document = doc({"type": "group", "logical_operator": "AND", "children": [
        {"type": "condition", "field": "payments.attempts", "operator": "GTE", "value": 1}]}, ALERT_THEN_BLOCK)
    before = repr(document)
    result = evaluate(document, {"payments.attempts": 3})
    result.actions[0]["parameters"]["severity"] = "changed"
    assert repr(document) == before
    assert evaluate(document, {"payments.attempts": 3}).actions == ALERT_THEN_BLOCK


def test_unvalidated_operator_is_refused_where_rea_would_silently_not_match():
    # A documented, deliberate divergence on input REA's validator rejects anyway.
    document = doc({"type": "group", "logical_operator": "AND", "children": [
        {"type": "condition", "field": "payments.attempts", "operator": "GTE", "value": 1}]})
    document["rule"]["conditions"]["children"][0]["operator"] = "NE"
    assert rea_validate(document).validation_status == "FAILED"
    with pytest.raises(UnsupportedRule):
        evaluate(document, {"payments.attempts": 3})


GENERATED_SEEDS = range(40)
RULES_PER_SEED, RECORDS_PER_RULE = 150, 12


def compare_seed(seed, evaluate_ours=ours):
    """Returns (mismatches, coverage statistics) for one reproducible seed."""
    rng = random.Random(seed)
    mismatches = []
    stats = {"compared": 0, "decisions": set(), "operators": set(), "logical": set(), "multi_action": 0,
             "missing_or_null": 0, "wrong_type": 0, "decimal_input": 0, "max_depth": 0}
    for index in range(RULES_PER_SEED):
        conditions = deep_chain(rng) if index % 25 == 0 else random_tree(rng)
        document = doc(conditions, random_actions(rng), priority=rng.randint(-5, 100))
        assert rea_validate(document).validation_status == "PASSED", (seed, index)
        _note_rule(conditions, stats, 1)
        stats["multi_action"] += len(document["rule"]["actions"]) > 1
        for _ in range(RECORDS_PER_RULE):
            record = random_record(rng)
            expected = rea_evaluate(document, record)
            stats["compared"] += 1
            stats["decisions"].add(expected[0])
            stats["missing_or_null"] += any(record.get(f) is None for f in FIELDS)
            stats["wrong_type"] += any(isinstance(v, (str, list, dict)) and FIELDS[f] != "text" for f, v in record.items())
            stats["decimal_input"] += any(isinstance(v, Decimal) for v in record.values())
            if evaluate_ours(document, record) != expected:
                mismatches.append({"seed": seed, "rule": index, "document": document, "record": record,
                                   "rea": expected})
    return mismatches, stats


def _note_rule(node, stats, depth):
    stats["max_depth"] = max(stats["max_depth"], depth)
    if node["type"] == "condition":
        stats["operators"].add(node["operator"])
    else:
        stats["logical"].add(node["logical_operator"])
        for child in node["children"]:
            _note_rule(child, stats, depth + 1)


@pytest.mark.parametrize("seed", GENERATED_SEEDS)
def test_generated_rules_and_records_match_rea_exactly(seed):
    mismatches, stats = compare_seed(seed)
    assert stats["compared"] == RULES_PER_SEED * RECORDS_PER_RULE
    assert mismatches == []


def test_generated_cases_cover_the_whole_grammar_and_both_outcomes():
    _, stats = compare_seed(0)
    assert stats["operators"] == {"EQ", "GT", "GTE", "LT", "LTE", "IN"}
    assert stats["logical"] == {"AND", "OR"} and stats["max_depth"] == 8
    assert stats["decisions"] == {"MATCH", "NO_MATCH"}
    assert min(stats["multi_action"], stats["missing_or_null"], stats["wrong_type"], stats["decimal_input"]) > 0


@pytest.mark.parametrize("planted", ["bool_is_numeric", "decimal_from_binary_float", "and_short_circuit_leaves"])
def test_a_planted_semantic_bug_is_detected(planted, monkeypatch):
    """Evidence that the generated cases can tell a subtly wrong evaluator from a correct one."""
    import prism_rules.evaluator as module
    if planted == "bool_is_numeric":
        monkeypatch.setattr(module, "is_real_number", lambda v: isinstance(v, (int, float, Decimal)))
    elif planted == "decimal_from_binary_float":
        monkeypatch.setattr(module, "_as_decimal", lambda v: v if isinstance(v, Decimal) else Decimal(v))
    else:
        original = module._visit
        def short_circuit(node, record, leaves):
            if node.get("type") == "group" and node.get("logical_operator") == "AND":
                return all(original(child, record, leaves) for child in node["children"])
            return original(node, record, leaves)
        monkeypatch.setattr(module, "_visit", short_circuit)
    mismatches = [m for seed in range(3) for m in compare_seed(seed)[0]]
    assert mismatches, f"planted bug {planted} went unnoticed"
