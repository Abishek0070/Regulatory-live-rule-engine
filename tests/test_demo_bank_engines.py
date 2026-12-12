"""P6 item 1: the Demo Bank's two engines, implemented independently, against ARA's reference evaluator
(prism_rules) and REA's own evaluator, on native REA rule JSON. No database.

engine-v1 interprets each condition tree; engine-v2 compiles closures behind a top-level equality index.
Every comparison checks the match and the complete ordered action list with parameters.
"""
from decimal import Decimal
import itertools
import random

import pytest

from demo_bank.engines import IndexedEngine, InterpretedEngine, UnsupportedRule, bank_engines, holds
from demo_bank.enforcement import Enforcement, alerts_of, input_problem, outcome_of
from prism_rules.evaluator import evaluate as reference
from prism_rule_gen import (cond, deep_chain, doc, group, random_actions, random_record, random_tree,
                            rea_evaluate, rea_validate)

SEEDS = [11, 23, 37, 41, 59, 61]
RULES_PER_SEED, RECORDS_PER_RULE = 60, 40
ALERT_LOW = {"action_type": "ALERT", "parameters": {"severity": "low"}}
GEN_HIGH = {"action_type": "GENERATE_ALERT", "parameters": {"severity": "high"}}
BLOCK = {"action_type": "BLOCK", "parameters": {}}


def expected(document, record):
    result = reference(document, record)
    return result.matched, result.actions


def engine_result(engine, document, record):
    hits = engine.run(engine.compile([document]), record)
    return bool(hits), (hits[0][2] if hits else [])


@pytest.mark.parametrize("seed", SEEDS)
def test_generated_rules_match_the_reference_and_rea_on_both_engines(seed):
    """Random REA-valid rules (nested AND/OR to depth 8, every operator, 1-3 ordered actions) on records
    with boundary values, other numeric representations, missing, null and wrong-typed values."""
    rng = random.Random(seed)
    engines, compared, decisions = bank_engines(), 0, set()
    for index in range(RULES_PER_SEED):
        conditions = deep_chain(rng) if index % 20 == 0 else random_tree(rng)
        document = doc(conditions, random_actions(rng), priority=rng.randint(-5, 100))
        assert rea_validate(document).validation_status == "PASSED"
        for _ in range(RECORDS_PER_RULE):
            record = random_record(rng)
            want = expected(document, record)
            rea_decision, rea_actions, _ = rea_evaluate(document, record)
            assert want == (rea_decision == "MATCH", rea_actions)  # the reference itself agrees with REA
            for engine in engines:
                assert engine_result(engine, document, record) == want, (engine.artifact, seed, index, record)
            compared += 1
            decisions.add(want[0])
    assert compared == RULES_PER_SEED * RECORDS_PER_RULE and decisions == {True, False}


@pytest.mark.parametrize("seed", SEEDS[:3])
def test_rule_sets_return_every_match_in_rule_set_order(seed):
    """Several rules in one program (engine-v2 indexes some, not others): the same matches, in order."""
    rng = random.Random(seed)
    for _ in range(40):
        documents = []
        for n in range(rng.randint(2, 6)):
            tree = random_tree(rng)
            if rng.random() < .5:  # give engine-v2 something to index
                tree = group("AND", cond("payments.origin_channel", "EQ", rng.choice(["MOBILE", "BRANCH"])), tree)
            documents.append(doc(tree, random_actions(rng), rule_id=f"r{n}", version=rng.randint(1, 3)))
        for _ in range(25):
            record = random_record(rng)
            want = [(d["rule"]["rule_id"], d["rule"]["version"], reference(d, record).actions)
                    for d in documents if reference(d, record).matched]
            for engine in bank_engines():
                assert engine.run(engine.compile(documents), record) == want


def test_nested_or_truth_table_matches_rea():
    conditions = group("AND", cond("payments.transaction_scope", "EQ", "DOMESTIC"), group(
        "OR", cond("payments.origin_channel", "EQ", "MOBILE"), group(
            "AND", cond("payments.amount_inr", "GT", 75000), group(
                "OR", cond("payments.screened", "EQ", False), cond("payments.origin_channel", "IN", ["BRANCH", "ATM"])))))
    document = doc(conditions, [ALERT_LOW, BLOCK])
    fields = {"payments.transaction_scope": ["DOMESTIC", "INTERNATIONAL", None],
              "payments.origin_channel": ["MOBILE", "BRANCH", "ATM", "INTERNET", None],
              "payments.amount_inr": [Decimal("75000.00"), Decimal("75000.01"), None],
              "payments.screened": [True, False, None]}
    matches = 0
    for combination in itertools.product(*fields.values()):
        record = dict(zip(fields, combination))
        rea_decision, rea_actions, _ = rea_evaluate(document, record)
        want = (rea_decision == "MATCH", rea_actions)
        assert expected(document, record) == want
        for engine in bank_engines():
            assert engine_result(engine, document, record) == want, (engine.artifact, record)
        matches += want[0]
    assert 0 < matches < 3 * 5 * 3 * 3


@pytest.mark.parametrize("operator,limit,amount,match", [
    ("GT", 75000, "75000.00", False), ("GT", 75000, "75000.01", True), ("GT", 75000, "74999.99", False),
    ("GTE", 75000.01, "75000.00", False), ("GTE", 75000.01, "75000.01", True),
    ("GT", 100000, "100000.00", False), ("GT", 100000, "100000.01", True),
    ("LTE", 100000, "100000.00", True), ("LT", 100000, "99999.99", True), ("LT", 100000, "100000.00", False),
    ("EQ", 75000, "75000.00", True), ("EQ", 75000.5, "75000.50", True), ("EQ", 0.3, "0.30", True)])
def test_exact_inr_boundaries(operator, limit, amount, match):
    """INR amounts are exact Decimals at scale 2 (bank migration 002); the comparison is exact."""
    document = doc(group("AND", cond("payments.origin_channel", "EQ", "MOBILE"),
                         cond("payments.amount_inr", operator, limit)))
    record = {"payments.origin_channel": "MOBILE", "payments.amount_inr": Decimal(amount)}
    assert expected(document, record)[0] is match
    assert rea_evaluate(document, record)[0] == ("MATCH" if match else "NO_MATCH")
    for engine in bank_engines():
        assert engine_result(engine, document, record)[0] is match


def test_ordered_actions_and_how_actions_combine():
    """Actions keep REA's order within a rule. Across rules: BLOCK > ALERT > ALLOW, and alerts are recorded
    in (rule ID, version, action index) order whatever the rule-set order or REA priority (D15 open)."""
    record = {"payments.origin_channel": "MOBILE"}
    first = doc(group("AND", cond("payments.origin_channel", "EQ", "MOBILE")), [GEN_HIGH, ALERT_LOW, BLOCK],
                rule_id="z-rule", priority=1)
    second = doc(group("AND", cond("payments.origin_channel", "EQ", "MOBILE")), [ALERT_LOW],
                 rule_id="a-rule", priority=99)
    for engine in bank_engines():
        hits = engine.run(engine.compile([first, second]), record)
        assert [h[0] for h in hits] == ["z-rule", "a-rule"]
        assert hits[0][2] == [GEN_HIGH, ALERT_LOW, BLOCK]
        reordered = engine.run(engine.compile([second, first]), record)
        assert outcome_of(hits) == outcome_of(reordered) == "BLOCK"
        assert alerts_of(hits) == alerts_of(reordered) == [
            {"rule_id": "a-rule", "version": 1, "action_index": 0, **ALERT_LOW},
            {"rule_id": "z-rule", "version": 1, "action_index": 0, **GEN_HIGH},
            {"rule_id": "z-rule", "version": 1, "action_index": 1, **ALERT_LOW}]
        assert outcome_of(engine.run(engine.compile([second]), record)) == "ALERT"
        assert outcome_of(engine.run(engine.compile([second]), {"payments.origin_channel": "BRANCH"})) == "ALLOW"


def test_injected_faults_are_detected_and_hold():
    document = doc(group("AND", cond("payments.transaction_scope", "EQ", "DOMESTIC"), cond("payments.screened", "EQ", False)))
    record = {"payments.transaction_scope": "DOMESTIC", "payments.screened": False}
    for engine in bank_engines():
        program = engine.compile([document])
        engine.fault = "error"
        with pytest.raises(RuntimeError, match="Injected fault"):
            engine.run(program, record)
        engine.fault = "wrong"
        assert bool(engine.run(program, record)) != expected(document, record)[0]
        assert bool(engine.run(program, {**record, "payments.screened": True})) is True  # differs again
        engine.fault = None
        assert engine_result(engine, document, record) == expected(document, record)
    # Through the enforcement layer, outside any release: an engine that cannot run holds the operation.
    engines = bank_engines()
    crel = Enforcement(engines, [{"operation": "payment.release", "document": document}], tenant="t",
                       instance_id="bank-main", public_key="", fields=[
                           {"operation": "payment.release", "field": "payments.transaction_scope", "pg_type": "text",
                            "numeric_scale": None, "null_meaning": "NEVER_NULL", "applicability_field": None,
                            "allowed_values": "DOMESTIC, INTERNATIONAL"},
                           {"operation": "payment.release", "field": "payments.screened", "pg_type": "boolean",
                            "numeric_scale": None, "null_meaning": "NEVER_NULL", "applicability_field": None,
                            "allowed_values": "true, false"}])
    assert crel.decide("payment.release", record, "PAY-1")["outcome"] == "BLOCK"
    engines[0].fault = "error"
    held = crel.decide("payment.release", record, "PAY-1")
    assert (held["outcome"], held["hold"]["level"]) == ("HOLD", "OPERATION")
    assert "could not execute" in held["reason"]
    engines[0].fault = None
    missing = crel.decide("payment.release", {"payments.transaction_scope": "DOMESTIC"}, "PAY-2")
    assert missing["outcome"] == "HOLD" and missing["reason"].startswith("INCOMPLETE_INPUT")
    assert missing["incomplete_fields"] == {"payments.screened": "missing"}


def test_unsupported_grammar_is_refused_at_load_not_silently_unmatched():
    bad = doc(group("AND", cond("payments.origin_channel", "EQ", "MOBILE")))
    bad["rule"]["conditions"]["children"][0]["operator"] = "MATCHES"
    for engine in (InterpretedEngine(), IndexedEngine()):
        with pytest.raises(UnsupportedRule):
            engine.compile([bad])
    with pytest.raises(UnsupportedRule):
        holds("MATCHES", "MOBILE", "MOBILE")


def test_live_input_validation_follows_the_field_contract():
    amount = {"field": "payments.amount_inr", "pg_type": "numeric", "numeric_scale": 2, "null_meaning": "NEVER_NULL",
              "applicability_field": None, "allowed_values": None}
    channel = {"field": "payments.origin_channel", "pg_type": "text", "numeric_scale": None,
               "null_meaning": "NEVER_NULL", "applicability_field": None, "allowed_values": "MOBILE, BRANCH"}
    assert input_problem(amount, Decimal("75000.01"), {}) is None
    assert input_problem(amount, 75000.01, {}) == "not an exact decimal at the contract's scale"
    assert input_problem(amount, Decimal("75000.001"), {}) == "not an exact decimal at the contract's scale"
    assert input_problem(amount, Decimal("NaN"), {}) == "not an exact decimal at the contract's scale"
    assert input_problem(amount, None, {}) == "missing"
    assert input_problem(channel, "mobile", {}) == "outside the contract's value set"
    assert input_problem(None, "x", {}) == "not in the deployed field contract"
    applicable = {"field": "x.fee", "pg_type": "numeric", "numeric_scale": 2, "null_meaning": "NOT_APPLICABLE",
                  "applicability_field": "x.applies", "allowed_values": None}
    assert input_problem(applicable, None, {"x.applies": False}) is None
    assert input_problem(applicable, None, {"x.applies": True}) == "missing"
