"""Small, readable evaluation examples. Each entry is (conditions, record, decision REA returns).

Both REA's evaluator and prism_rules must give this decision; when it is MATCH, the rule's
ordered actions (an alert, then BLOCK) must come back unchanged.
"""
import math
from decimal import Decimal

from prism_rule_gen import cond, group

AMT, N, SCORE, CH, SCR = ("payments.amount_inr", "payments.attempts", "payments.score",
                          "payments.origin_channel", "payments.screened")
CAP = group("AND", cond(AMT, "GT", 100000))
MOBILE_CAP_OR_UNSCREENED = group("OR", group("AND", cond(CH, "EQ", "MOBILE"), cond(AMT, "GT", 100000)),
                                 cond(SCR, "EQ", False))

EXAMPLES = {
    # OR: the first branch fails and the second matches.
    "or_first_branch_fails_second_matches": (MOBILE_CAP_OR_UNSCREENED, {CH: "BRANCH", AMT: Decimal("5"), SCR: False}, "MATCH"),
    "or_both_branches_fail": (MOBILE_CAP_OR_UNSCREENED, {CH: "BRANCH", AMT: Decimal("200000"), SCR: True}, "NO_MATCH"),
    "or_first_branch_matches": (MOBILE_CAP_OR_UNSCREENED, {CH: "MOBILE", AMT: Decimal("100000.01"), SCR: True}, "MATCH"),
    "nested_and_inside_or_inside_and": (
        group("AND", cond(N, "GTE", 1), group("OR", cond(CH, "IN", ["ATM", "BRANCH"]),
                                               group("AND", cond(SCR, "EQ", True), cond(SCORE, "LT", 0.5)))),
        {N: 2, CH: "MOBILE", SCR: True, SCORE: 0.25}, "MATCH"),
    # Every operator at, below and above a threshold.
    "gt_at_threshold": (group("AND", cond(N, "GT", 3)), {N: 3}, "NO_MATCH"),
    "gt_above": (group("AND", cond(N, "GT", 3)), {N: 4}, "MATCH"),
    "gte_at_threshold": (group("AND", cond(N, "GTE", 3)), {N: 3}, "MATCH"),
    "gte_below": (group("AND", cond(N, "GTE", 3)), {N: 2}, "NO_MATCH"),
    "lt_at_threshold": (group("AND", cond(N, "LT", 3)), {N: 3}, "NO_MATCH"),
    "lt_below": (group("AND", cond(N, "LT", 3)), {N: 2}, "MATCH"),
    "lte_at_threshold": (group("AND", cond(N, "LTE", 3)), {N: 3}, "MATCH"),
    "lte_above": (group("AND", cond(N, "LTE", 3)), {N: 4}, "NO_MATCH"),
    "eq_equal": (group("AND", cond(CH, "EQ", "MOBILE")), {CH: "MOBILE"}, "MATCH"),
    "eq_is_case_sensitive": (group("AND", cond(CH, "EQ", "MOBILE")), {CH: "mobile"}, "NO_MATCH"),
    "in_member": (group("AND", cond(CH, "IN", ["ATM", "MOBILE"])), {CH: "MOBILE"}, "MATCH"),
    "in_non_member": (group("AND", cond(CH, "IN", ["ATM", "MOBILE"])), {CH: "BRANCH"}, "NO_MATCH"),
    "in_int_matches_equal_float": (group("AND", cond(N, "IN", [1, 5])), {N: 5.0}, "MATCH"),
    # Missing and null inputs never satisfy a condition (REA semantics; bank policy is separate).
    "missing_field_fails_an_and": (CAP, {}, "NO_MATCH"),
    "null_field_fails_an_and": (CAP, {AMT: None}, "NO_MATCH"),
    "missing_first_branch_second_matches": (group("OR", cond(AMT, "GT", 1), cond(SCR, "EQ", False)), {SCR: False}, "MATCH"),
    # Wrong types never match; booleans are not numbers.
    "numeric_text_does_not_match": (CAP, {AMT: "200000"}, "NO_MATCH"),
    "bool_true_is_not_numeric_one": (group("AND", cond(N, "EQ", 1)), {N: True}, "NO_MATCH"),
    "int_one_is_not_bool_true": (group("AND", cond(SCR, "EQ", True)), {SCR: 1}, "NO_MATCH"),
    "bool_is_not_in_int_list": (group("AND", cond(N, "IN", [0, 1])), {N: True}, "NO_MATCH"),
    # Money near a boundary: Decimal inputs (as psycopg returns numeric) against JSON constants.
    "money_exactly_at_cap_is_not_over": (CAP, {AMT: Decimal("100000.00")}, "NO_MATCH"),
    "money_one_paisa_over_cap": (CAP, {AMT: Decimal("100000.01")}, "MATCH"),
    "money_eq_decimal_constant": (group("AND", cond(AMT, "EQ", 99999.99)), {AMT: Decimal("99999.99")}, "MATCH"),
    "money_lte_decimal_constant": (group("AND", cond(AMT, "LTE", 99999.99)), {AMT: Decimal("99999.990")}, "MATCH"),
    "money_gt_one_paisa_below": (group("AND", cond(AMT, "GT", 99999.99)), {AMT: Decimal("99999.98")}, "NO_MATCH"),
    "decimal_input_uses_decimal_form_of_float_constant": (group("AND", cond(AMT, "EQ", 0.3)), {AMT: Decimal("0.3")}, "MATCH"),
    "float_input_uses_binary_form_of_float_constant": (group("AND", cond(AMT, "EQ", 0.3)), {AMT: 0.1 + 0.2}, "NO_MATCH"),
    "decimal_nan_never_matches": (group("AND", cond(AMT, "LT", 1)), {AMT: Decimal("NaN")}, "NO_MATCH"),
    "decimal_infinity_never_matches": (group("AND", cond(AMT, "GT", 1)), {AMT: Decimal("Infinity")}, "NO_MATCH"),
    "float_nan_never_matches": (group("AND", cond(SCORE, "LT", 1)), {SCORE: float("nan")}, "NO_MATCH"),
    "float_infinity_compares_as_a_float": (group("AND", cond(SCORE, "GT", 1)), {SCORE: math.inf}, "MATCH"),
}
