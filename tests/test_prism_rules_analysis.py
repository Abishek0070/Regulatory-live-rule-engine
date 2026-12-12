"""P2 logical analysis: readable cases, explicit limits, and a brute-force cross-check.

The brute-force check is independent of prism_rules. Truth is computed with REA's own evaluator
over small explicit domains that contain a member of every cell, then compared with the analysis.
"""
import math
import random
from decimal import Decimal
from itertools import product

import pytest

from prism_rules import analysis as A
from prism_rule_gen import cond, doc, group, random_tree, rea_predicate

F = {"p.n": "integer", "p.amt": "numeric", "p.f": "double precision", "p.ch": "text", "p.b": "boolean",
     "p.day": "date"}
ALERT = [{"action_type": "ALERT", "parameters": {"severity": "high"}}]
BLOCK = [{"action_type": "BLOCK", "parameters": {}}]


def replay(predicate, record):
    return rea_predicate(predicate)(record)


# ---------- readable cases ----------

def test_contradictory_conjunction_is_unsatisfiable():
    r = A.satisfiable(group("AND", cond("p.n", "GT", 5), cond("p.n", "LT", 3)), F)
    assert (r.status, r.reason, r.witness) == (A.FAILS, "UNSATISFIABLE", None)


def test_one_contradictory_branch_leaves_the_rule_live():
    p = group("OR", group("AND", cond("p.n", "GT", 5), cond("p.n", "LT", 3)), cond("p.ch", "EQ", "A"))
    r = A.satisfiable(p, F)
    assert r.status == A.HOLDS and replay(p, r.witness)


def test_both_branches_contradictory_is_unsatisfiable():
    p = group("OR", group("AND", cond("p.n", "GT", 5), cond("p.n", "LT", 3)),
              group("AND", cond("p.ch", "EQ", "A"), cond("p.ch", "EQ", "B")))
    assert A.satisfiable(p, F).status == A.FAILS


def test_overlapping_thresholds_overlap_and_imply_one_way():
    low, high = group("AND", cond("p.amt", "GT", 50000)), group("AND", cond("p.amt", "GT", 75000))
    o = A.overlap(low, high, F)
    assert o.status == A.HOLDS and replay(low, o.witness) and replay(high, o.witness)
    assert A.implies(high, low, F).status == A.HOLDS
    r = A.implies(low, high, F)
    assert r.status == A.FAILS and replay(low, r.witness) and not replay(high, r.witness)


def test_disjoint_ranges_do_not_overlap():
    r = A.overlap(group("AND", cond("p.n", "LT", 10)), group("AND", cond("p.n", "GTE", 10)), F)
    assert (r.status, r.reason) == (A.FAILS, "DISJOINT")


def test_same_records_with_different_actions_are_not_equivalent_rules():
    p = group("AND", cond("p.ch", "EQ", "MOBILE"), cond("p.amt", "GT", 100000))
    assert A.equivalent(p, p, F).status == A.HOLDS
    r = A.rules_equivalent(doc(p, BLOCK), doc(p, ALERT), F)
    assert (r.status, r.reason) == (A.FAILS, "ACTIONS_DIFFER") and replay(p, r.witness)
    reordered = [ALERT[0], BLOCK[0]], [BLOCK[0], ALERT[0]]
    assert A.rules_equivalent(doc(p, reordered[0]), doc(p, reordered[1]), F).reason == "ACTIONS_DIFFER"
    assert A.rules_equivalent(doc(p, BLOCK), doc(p, BLOCK), F).status == A.HOLDS


def test_restructured_predicates_are_proved_equivalent():
    a = group("AND", group("OR", cond("p.ch", "EQ", "A"), cond("p.ch", "EQ", "B")), cond("p.n", "GTE", 2))
    b = group("OR", group("AND", cond("p.ch", "EQ", "A"), cond("p.n", "GTE", 2)),
              group("AND", cond("p.n", "GTE", 2), cond("p.ch", "IN", ["B"])))
    assert A.equivalent(a, b, F).status == A.HOLDS


@pytest.mark.parametrize("field, a, b, scales, expected", [
    ("p.n", ("GT", 4), ("GTE", 5), None, A.HOLDS),                         # integers: nothing lies between 4 and 5
    ("p.amt", ("GT", 4), ("GTE", 4.01), {"p.amt": 2}, A.HOLDS),            # two decimal places: nothing between 4.00 and 4.01
    ("p.amt", ("GT", 4), ("GTE", 4.01), None, A.FAILS),                    # unbounded decimals: 4.005 lies between
    ("p.amt", ("LTE", 99999.99), ("LT", 100000), {"p.amt": 2}, A.HOLDS),   # INR cap stated two ways
    ("p.amt", ("LTE", 99999.99), ("LT", 100000), None, A.FAILS),
    ("p.f", ("GT", 4.0), ("GTE", math.nextafter(4.0, math.inf)), None, A.HOLDS),  # adjacent doubles
    ("p.f", ("GT", 0.1), ("GTE", 0.2), None, A.FAILS),
])
def test_numeric_precision_decides_equivalence_exactly(field, a, b, scales, expected):
    pa, pb = group("AND", cond(field, *a)), group("AND", cond(field, *b))
    r = A.equivalent(pa, pb, F, scales=scales)
    assert r.status == expected
    if expected == A.FAILS:
        assert replay(pa, r.witness) != replay(pb, r.witness)


def test_missing_data_is_part_of_the_domain_unless_the_contract_guarantees_the_field():
    gt = group("AND", cond("p.n", "GT", 5))
    assert A.implies(gt, group("OR", cond("p.n", "GT", 5), cond("p.ch", "EQ", "A")), F).status == A.HOLDS
    r = A.implies(gt, group("AND", cond("p.n", "GT", 5), cond("p.b", "IN", [True, False])), F)
    assert r.status == A.FAILS and "p.b" not in r.witness            # the counterexample is a missing flag
    assert A.implies(gt, group("AND", cond("p.n", "GT", 5), cond("p.b", "IN", [True, False])), F,
                     required={"p.b"}).status == A.HOLDS


# ---------- explicit, inconclusive limits ----------

@pytest.mark.parametrize("predicate, kwargs, reason", [
    (group("AND", *[cond(f, "IN", v) for f, v in [("p.n", list(range(40))), ("p.amt", list(range(40))),
                                                  ("p.ch", [str(i) for i in range(40)])]]), {"limit": 10_000}, "CELL_LIMIT"),
    (group("AND", cond("p.unknown", "EQ", 1)), {}, "UNKNOWN_FIELD"),
    (group("AND", cond("p.day", "EQ", "2027-01-01")), {}, "UNSUPPORTED_FIELD_TYPE"),
    (group("AND", cond("p.ch", "GT", "A")), {}, "OPERATOR_FOR_TYPE"),
    (group("AND", cond("p.n", "NE", 1)), {}, "UNSUPPORTED_CONSTRUCT"),
    (group("XOR", cond("p.n", "EQ", 1)), {}, "UNSUPPORTED_CONSTRUCT"),
    (group("AND", cond("p.n", "GT", 1.5)), {}, "CONSTANT_TYPE"),
    (group("AND", cond("p.n", "GT", 1)), {"scales": {"p.n": 2}}, "UNSUPPORTED_SCALE"),
])
def test_undecidable_requests_are_reported_as_analysis_limit_never_as_a_pass(predicate, kwargs, reason):
    for result in (A.satisfiable(predicate, F, **kwargs), A.equivalent(predicate, predicate, F, **kwargs),
                   A.implies(predicate, predicate, F, **kwargs), A.overlap(predicate, predicate, F, **kwargs),
                   A.rules_equivalent(doc(predicate), doc(predicate), F, **kwargs)):
        assert (result.status, result.reason) == (A.ANALYSIS_LIMIT, reason)
        assert not result.holds and not result.conclusive


def test_the_cell_limit_reports_the_size_it_would_have_needed():
    p = group("AND", cond("p.n", "IN", list(range(40))), cond("p.amt", "IN", list(range(40))))
    r = A.equivalent(p, p, F, limit=100)
    assert r.detail["cells"] > 100 and r.detail["limit"] == 100


# ---------- brute force over explicit small domains ----------

BF = {"t.n": "integer", "t.amt": "numeric", "t.f": "double precision", "t.ch": "text", "t.b": "boolean"}
BF_CONSTANTS = {"integer": [0, 1, 3, 5, 9, 10], "numeric": [0, 1, 2.5, 0.1, 0.3, 1.5, 3],
                "double precision": [0.1, 0.3, 0.5, 1.0, 2], "text": ["A", "B", "C"], "boolean": [True, False]}
SCALES = {"t.amt": 1}
_FLOATS = sorted({float(c) for c in BF_CONSTANTS["double precision"]})
GRID = {
    "t.n": list(range(-2, 13)),
    "t.amt": [Decimal(i).scaleb(-1) for i in range(-3, 34)],
    "t.f": sorted({*(_FLOATS), *(math.nextafter(c, math.inf) for c in _FLOATS),
                   *(math.nextafter(c, -math.inf) for c in _FLOATS), *((a + b) / 2 for a, b in zip(_FLOATS, _FLOATS[1:])),
                   -1.0, 3.0}),
    "t.ch": ["A", "B", "C", "D"],
    "t.b": [True, False],
}
MISSING_LIKE = {"t.n": [None, "3", True], "t.amt": [None, "1.5", Decimal("NaN"), False],
                "t.f": [None, float("nan"), "0.5"], "t.ch": [None, 1], "t.b": [None, 1, "true"]}
_ABSENT = object()


def _records(fields, required):
    axes = [GRID[f] + ([] if f in required else [_ABSENT] + MISSING_LIKE[f]) for f in fields]
    return [{f: v for f, v in zip(fields, combo) if v is not _ABSENT} for combo in product(*axes)]


def _pairs(seed):
    """30 reproducible predicate pairs over two fields each; a third assume both fields present."""
    rng = random.Random(1000 + seed)
    for index in range(30):
        fields = sorted(rng.sample(sorted(BF), 2))
        sub = {f: BF[f] for f in fields}
        required = set(fields) if index % 3 == 0 else set()
        a, b = (random_tree(rng, max_depth=3, fields=sub, constants=BF_CONSTANTS) for _ in range(2))
        if index % 4 == 0:
            b = a if rng.random() < 0.5 else group("AND", a, b)    # make HOLDS outcomes common too
        yield index, fields, required, a, b


def test_brute_force_pairs_exercise_both_outcomes_of_every_property():
    seen = set()
    for seed in range(6):
        for _, _, required, a, b in _pairs(seed):
            seen |= {("satisfiable", A.satisfiable(a, BF, required=required, scales=SCALES).status),
                     ("overlap", A.overlap(a, b, BF, required=required, scales=SCALES).status),
                     ("implies", A.implies(a, b, BF, required=required, scales=SCALES).status),
                     ("equivalent", A.equivalent(a, b, BF, required=required, scales=SCALES).status)}
    assert seen == {(p, s) for p in ("satisfiable", "overlap", "implies", "equivalent") for s in (A.HOLDS, A.FAILS)}


@pytest.mark.parametrize("seed", range(6))
def test_analysis_agrees_with_brute_force_truth_tables(seed):
    checked = {"satisfiable": 0, "overlap": 0, "implies": 0, "equivalent": 0}
    outcomes = set()
    for index, fields, required, a, b in _pairs(seed):
        records = _records(fields, required)
        pa, pb = rea_predicate(a), rea_predicate(b)
        ta, tb = [pa(r) for r in records], [pb(r) for r in records]
        truth = {"satisfiable": any(ta), "overlap": any(x and y for x, y in zip(ta, tb)),
                 "implies": all(not x or y for x, y in zip(ta, tb)), "equivalent": ta == tb}
        results = {"satisfiable": A.satisfiable(a, BF, required=required, scales=SCALES),
                   "overlap": A.overlap(a, b, BF, required=required, scales=SCALES),
                   "implies": A.implies(a, b, BF, required=required, scales=SCALES),
                   "equivalent": A.equivalent(a, b, BF, required=required, scales=SCALES)}
        for name, result in results.items():
            assert result.conclusive, (seed, index, name, result)
            assert result.holds == truth[name], (seed, index, name, a, b, result)
            outcomes.add((name, result.status))
            checked[name] += 1
            if result.witness is not None:
                w = result.witness
                assert {"satisfiable": lambda: pa(w), "overlap": lambda: pa(w) and pb(w),
                        "implies": lambda: pa(w) and not pb(w), "equivalent": lambda: pa(w) != pb(w)}[name]()
    assert all(n == 30 for n in checked.values())
    assert {s for _, s in outcomes} == {A.HOLDS, A.FAILS}
