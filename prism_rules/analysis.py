"""Exact logical analysis of PrismDsl condition trees (nested AND/OR).

Method: every condition compares one field with a constant. For each field, the constants used
on it in the predicates under analysis split that field's domain into finitely many cells: each
constant, the open intervals between consecutive constants (numeric fields), one string or
boolean value equal to no constant (text), and a MISSING cell. Every input in a cell gives the
same result for every condition on that field. Evaluating one representative per cell, for every
combination of cells, therefore decides the property exactly. Representatives are evaluated with
the reference evaluator, so a reported witness is a concrete record that anyone can replay,
including through REA's own evaluator.

Domains (see docs/prism-rule-semantics.md for the full statement):
- integer, bigint, smallint: Python ints.
- numeric: Decimal inputs, as psycopg returns them. Pass ``scales={field: s}`` for a column
  with s decimal places (2 for INR). The analysis is then exact on that grid. Without a scale,
  it is exact over unbounded-precision decimals: proofs that something holds for every input stay
  valid for any scale, but a witness may carry more decimal places than the column stores.
- double precision, real: float inputs. Exact over IEEE-754 doubles: empty float intervals are
  detected and witnesses are real floats.
- text, character varying: str inputs. boolean: bool inputs.
- MISSING: absent, None, NaN or another non-finite Decimal, or a value of an unrelated type. Each
  of these makes every condition on the field false. Omitted for fields named in ``required``
  (the caller asserts that the data contract guarantees them).
Not covered: a numeric value in another representation, such as a float in an integer or
numeric field. That is a data-contract question, not a property of the rule.

Results: HOLDS and FAILS are both proved outcomes. ANALYSIS_LIMIT is inconclusive and says why
(for example CELL_LIMIT or UNKNOWN_FIELD). Nothing inconclusive is ever reported as HOLDS.
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal, localcontext
from fractions import Fraction
from itertools import product
from typing import Any

from .evaluator import OPERATORS, LOGICAL_OPERATORS, evaluate_conditions, is_real_number

HOLDS, FAILS, ANALYSIS_LIMIT = "HOLDS", "FAILS", "ANALYSIS_LIMIT"
DEFAULT_CELL_LIMIT = 200_000
KIND_BY_PG_TYPE = {
    "integer": "integer", "bigint": "integer", "smallint": "integer",
    "numeric": "decimal", "double precision": "float", "real": "float",
    "text": "text", "character varying": "text", "boolean": "boolean",
}
_ORDERING = {"GT", "GTE", "LT", "LTE"}
_ABSENT = object()  # the MISSING cell's representative: the key is left out of the record


@dataclass(frozen=True)
class AnalysisResult:
    property: str
    status: str                        # HOLDS, FAILS or ANALYSIS_LIMIT
    reason: str | None = None          # why it FAILS (e.g. ACTIONS_DIFFER) or why it is inconclusive
    witness: dict | None = None        # a concrete record demonstrating the result, where one exists
    detail: dict = field(default_factory=dict)

    @property
    def conclusive(self) -> bool:
        return self.status in (HOLDS, FAILS)

    @property
    def holds(self) -> bool:
        """True only when the property was proved."""
        return self.status == HOLDS


class _Limit(Exception):
    def __init__(self, reason: str, **detail):
        super().__init__(reason)
        self.reason, self.detail = reason, detail


def _conditions(item: Any) -> Mapping:
    item = getattr(item, "_document", item)
    if isinstance(item, Mapping) and "rule" in item:
        item = item["rule"]
    if isinstance(item, Mapping) and "conditions" in item:
        item = item["conditions"]
    if not isinstance(item, Mapping) or item.get("type") != "group":
        raise _Limit("UNSUPPORTED_CONSTRUCT", message="Expected a PrismDsl document or condition group")
    return item


def _atoms(node: Mapping, out: dict[str, list[tuple[str, Any]]]) -> None:
    kind = node.get("type")
    if kind == "condition":
        if node.get("operator") not in OPERATORS:
            raise _Limit("UNSUPPORTED_CONSTRUCT", message=f"Operator {node.get('operator')!r}")
        out.setdefault(node["field"], []).append((node["operator"], node["value"]))
    elif kind == "group" and node.get("logical_operator") in LOGICAL_OPERATORS and node.get("children"):
        for child in node["children"]:
            _atoms(child, out)
    else:
        raise _Limit("UNSUPPORTED_CONSTRUCT", message="Unsupported or empty condition node")


def _threshold(kind: str, value: Any) -> Fraction:
    if kind == "integer":
        if type(value) is not int:
            raise _Limit("CONSTANT_TYPE", message=f"{value!r} on an integer field")
        return Fraction(value)
    if not is_real_number(value) or isinstance(value, Decimal) or (isinstance(value, float) and not math.isfinite(value)):
        raise _Limit("CONSTANT_TYPE", message=f"{value!r} on a numeric field")
    if kind == "decimal" and isinstance(value, float):
        return Fraction(Decimal(str(value)))   # REA converts float constants via str() when the input is a Decimal
    return Fraction(value)                     # floats compare to float inputs by exact binary value


def _to_decimal(value: Fraction) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 400
        result = Decimal(value.numerator) / Decimal(value.denominator)
    if Fraction(result) != value:
        raise _Limit("NUMERIC_PRECISION", message="A representative has no exact decimal form")
    return result


def _float_above(a: Fraction) -> float:
    try:
        f = float(a)
    except OverflowError:
        raise _Limit("NUMERIC_RANGE", message="Constant outside the float range") from None
    while not math.isinf(f) and Fraction(f) <= a:
        f = math.nextafter(f, math.inf)
    return f


def _float_below(b: Fraction) -> float:
    try:
        f = float(b)
    except OverflowError:
        raise _Limit("NUMERIC_RANGE", message="Constant outside the float range") from None
    while not math.isinf(f) and Fraction(f) >= b:
        f = math.nextafter(f, -math.inf)
    return f


def _numeric_cells(kind: str, ts: list[Fraction], scale: int | None) -> list[Any]:
    if kind == "float":
        try:
            cells = [float(t) for t in ts if Fraction(float(t)) == t]   # a constant no float equals is an empty cell
        except OverflowError:
            raise _Limit("NUMERIC_RANGE", message="Constant outside the float range") from None
        cells.append(_float_below(ts[0]))
        for a, b in zip(ts, ts[1:]):
            f = _float_above(a)
            if not math.isinf(f) and Fraction(f) < b:
                cells.append(f)
        cells.append(_float_above(ts[-1]))
        return cells
    if kind == "integer" or scale is not None:
        step = Fraction(1, 10 ** (scale or 0))
        def value(n: int):
            return n if kind == "integer" else Decimal(n).scaleb(-(scale or 0))
        cells = [value(int(t / step)) for t in ts if (t / step).denominator == 1]
        cells.append(value(math.ceil(ts[0] / step) - 1))
        for a, b in zip(ts, ts[1:]):
            n = math.floor(a / step) + 1
            if n * step < b:
                cells.append(value(n))
        cells.append(value(math.floor(ts[-1] / step) + 1))
        return cells
    # Unscaled decimal: dense, so every open interval is non-empty.
    reps = ts + [ts[0] - 1, ts[-1] + 1] + [(a + b) / 2 for a, b in zip(ts, ts[1:])]
    return [_to_decimal(r) for r in reps]


def _cells(name: str, kind: str, atoms: list[tuple[str, Any]], required: bool, scale: int | None) -> list[Any]:
    constants: list[Any] = []
    for operator, value in atoms:
        if operator in _ORDERING and kind not in ("integer", "decimal", "float"):
            raise _Limit("OPERATOR_FOR_TYPE", field=name, message=f"{operator} on a {kind} field")
        if operator == "IN":
            if not isinstance(value, list) or not value:
                raise _Limit("UNSUPPORTED_CONSTRUCT", field=name, message="IN needs a non-empty list")
            constants.extend(value)
        else:
            constants.append(value)
    if kind in ("integer", "decimal", "float"):
        cells = _numeric_cells(kind, sorted({_threshold(kind, c) for c in constants}), scale)
    elif kind == "text":
        if any(type(c) is not str for c in constants):
            raise _Limit("CONSTANT_TYPE", field=name, message="Non-text constant on a text field")
        known = sorted(set(constants))
        cells = known + ["\u0000other:" + "|".join(known)]   # a string equal to no constant
    else:
        if any(type(c) is not bool for c in constants):
            raise _Limit("CONSTANT_TYPE", field=name, message="Non-boolean constant on a boolean field")
        cells = [True, False]
    unique = []
    for c in cells:
        if not any(type(c) is type(u) and c == u for u in unique):
            unique.append(c)
    return unique if required else unique + [_ABSENT]


def _domain(predicates: Iterable[Mapping], fields: Mapping[str, str], required: Iterable[str],
            scales: Mapping[str, int] | None, limit: int):
    atoms: dict[str, list[tuple[str, Any]]] = {}
    for p in predicates:
        _atoms(p, atoms)
    required, scales = set(required), dict(scales or {})
    names, domains, described = sorted(atoms), [], {}
    for name in names:
        if name not in fields:
            raise _Limit("UNKNOWN_FIELD", field=name, message="Field is not in the catalogue")
        kind = KIND_BY_PG_TYPE.get(fields[name])
        if kind is None:
            raise _Limit("UNSUPPORTED_FIELD_TYPE", field=name, message=f"Postgres type {fields[name]!r}")
        scale = scales.get(name)
        if scale is not None and (kind != "decimal" or type(scale) is not int or scale < 0):
            raise _Limit("UNSUPPORTED_SCALE", field=name, message="A scale applies only to numeric fields")
        cells = _cells(name, kind, atoms[name], name in required, scale)
        domains.append(cells)
        described[name] = {"kind": kind, "scale": scale, "cells": len(cells), "missing_cell": name not in required}
    total = math.prod(len(d) for d in domains)
    if total > limit:
        raise _Limit("CELL_LIMIT", cells=total, limit=limit, message="Too many cell combinations to enumerate")
    return names, domains, {"fields": described, "combinations": total}


def _records(names, domains):
    for combo in product(*domains):
        yield {n: v for n, v in zip(names, combo) if v is not _ABSENT}


def _run(prop: str, predicates, fields, required, scales, limit, check) -> AnalysisResult:
    try:
        conditions = [_conditions(p) for p in predicates]
        names, domains, detail = _domain(conditions, fields, required, scales, limit)
    except _Limit as exc:
        return AnalysisResult(prop, ANALYSIS_LIMIT, exc.reason, None, exc.detail)
    for record in _records(names, domains):
        verdict = check([evaluate_conditions(c, record)[0] for c in conditions])
        if verdict is not None:
            status, reason, outcome = verdict
            return AnalysisResult(prop, status, reason, record, {**detail, "results": outcome})
    status, reason = check(None)
    return AnalysisResult(prop, status, reason, None, detail)


def satisfiable(predicate, fields, *, required=(), scales=None, limit=DEFAULT_CELL_LIMIT) -> AnalysisResult:
    """HOLDS with a witness record that matches, or FAILS: no input can ever match (a dead rule)."""
    def check(r):
        if r is None:
            return FAILS, "UNSATISFIABLE"
        return (HOLDS, None, r) if r[0] else None
    return _run("satisfiable", [predicate], fields, required, scales, limit, check)


def overlap(a, b, fields, *, required=(), scales=None, limit=DEFAULT_CELL_LIMIT) -> AnalysisResult:
    """HOLDS with a record both predicates match, or FAILS: they never match the same record."""
    def check(r):
        if r is None:
            return FAILS, "DISJOINT"
        return (HOLDS, None, r) if r[0] and r[1] else None
    return _run("overlap", [a, b], fields, required, scales, limit, check)


def implies(a, b, fields, *, required=(), scales=None, limit=DEFAULT_CELL_LIMIT) -> AnalysisResult:
    """HOLDS: every record matching ``a`` matches ``b``. FAILS with a counterexample otherwise."""
    def check(r):
        if r is None:
            return HOLDS, None
        return (FAILS, "COUNTEREXAMPLE", r) if r[0] and not r[1] else None
    return _run("implies", [a, b], fields, required, scales, limit, check)


def equivalent(a, b, fields, *, required=(), scales=None, limit=DEFAULT_CELL_LIMIT) -> AnalysisResult:
    """HOLDS: the predicates agree on every record. FAILS with a record where they differ."""
    def check(r):
        if r is None:
            return HOLDS, None
        return (FAILS, "COUNTEREXAMPLE", r) if r[0] != r[1] else None
    return _run("equivalent", [a, b], fields, required, scales, limit, check)


def _actions(item) -> list:
    item = getattr(item, "_document", item)
    return [{"action_type": a["action_type"], "parameters": dict(a.get("parameters", {}))} for a in item["rule"]["actions"]]


def rules_equivalent(a, b, fields, *, required=(), scales=None, limit=DEFAULT_CELL_LIMIT) -> AnalysisResult:
    """Same predicate and the same ordered actions with the same parameters.

    FAILS with PREDICATES_DIFFER (and a counterexample) or ACTIONS_DIFFER (and a record both
    match, if one exists); ANALYSIS_LIMIT when the predicates could not be decided.
    """
    predicate = equivalent(a, b, fields, required=required, scales=scales, limit=limit)
    if predicate.status != HOLDS:
        reason = "PREDICATES_DIFFER" if predicate.status == FAILS else predicate.reason
        return AnalysisResult("rules_equivalent", predicate.status, reason, predicate.witness, predicate.detail)
    if _actions(a) != _actions(b):
        shared = satisfiable(a, fields, required=required, scales=scales, limit=limit)
        return AnalysisResult("rules_equivalent", FAILS, "ACTIONS_DIFFER", shared.witness,
                              {**predicate.detail, "actions": [_actions(a), _actions(b)]})
    return AnalysisResult("rules_equivalent", HOLDS, None, None, predicate.detail)
