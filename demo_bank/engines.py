"""The Demo Bank's two execution-engine artifacts for native REA rule JSON (PrismDsl).

Both execute the rule documents exactly as REA published them (nested AND/OR groups; EQ, GT, GTE,
LT, LTE and IN; ordered actions with parameters). They are written independently of each other and
of prism_rules (ARA's reference evaluator), so routing traffic between them is a real software
migration, and the reference comparison in enforcement.py can catch a defect in either one:

- engine-v1 (current): an interpreter that walks each rule's condition tree for every operation.
- engine-v2 (target): compiles each rule into closures once, and indexes rules by a top-level
  text equality so it evaluates only rules that can match.

Value semantics (docs/prism-rule-semantics.md): a missing or null input makes a condition false;
booleans are never numbers; values of different types never compare equal; exact decimals are
compared as decimals (a float constant through its shortest repr), anything else natively. Rule
priority is carried, never interpreted (D15 open), and an engine returns matches in the order of
the rule set it was given. An engine only executes the rules it is given: the Central Regulatory
Enforcement Layer decides which rule set applies.
"""
from decimal import Decimal, InvalidOperation
import operator


class EngineUnavailable(Exception):
    pass


class UnsupportedRule(ValueError):
    pass


ORDERED = {"EQ": operator.eq, "GT": operator.gt, "GTE": operator.ge, "LT": operator.lt, "LTE": operator.le}


def _number(value):
    return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)


def _exact(value):
    if isinstance(value, Decimal):
        return value
    return Decimal(value) if isinstance(value, int) else Decimal(repr(value))


def holds(op, actual, constant):
    """One comparison of an input value with a rule constant."""
    if actual is None:
        return False
    if op == "IN":
        return isinstance(constant, list) and any(holds("EQ", actual, item) for item in constant)
    test = ORDERED.get(op)
    if test is None:
        raise UnsupportedRule(f"Operator {op!r} is not supported")
    if not (type(actual) is type(constant) or (_number(actual) and _number(constant))):
        return False
    if isinstance(actual, Decimal) or isinstance(constant, Decimal):
        try:
            actual, constant = _exact(actual), _exact(constant)
        except (InvalidOperation, ValueError):
            return False
        if not (actual.is_finite() and constant.is_finite()):
            return False
    try:
        return bool(test(actual, constant))
    except (TypeError, ValueError, ArithmeticError):
        return False


def _check(node):
    """Reject anything outside REA's grammar when a rule set is loaded, never at run time."""
    if not isinstance(node, dict):
        raise UnsupportedRule("A condition node must be an object")
    if node.get("type") == "condition":
        if node.get("operator") not in (*ORDERED, "IN") or not isinstance(node.get("field"), str):
            raise UnsupportedRule(f"Unsupported condition {node.get('operator')!r}")
        return
    if node.get("type") != "group" or node.get("logical_operator") not in ("AND", "OR"):
        raise UnsupportedRule("Unsupported condition node")
    if not isinstance(node.get("children"), list) or not node["children"]:
        raise UnsupportedRule("A group needs at least one child")
    for child in node["children"]:
        _check(child)


def rule_of(document):
    rule = document.get("rule") if isinstance(document, dict) else None
    if not isinstance(rule, dict):
        raise UnsupportedRule("Expected a PrismDsl document")
    _check(rule["conditions"])
    actions = [{"action_type": a["action_type"], "parameters": dict(a.get("parameters") or {})}
               for a in rule["actions"]]
    if not actions:
        raise UnsupportedRule("A rule needs at least one action")
    return rule, actions


class Engine:
    artifact = ""
    implementation = ""

    def __init__(self):
        self.retired = False
        self.fault = None  # demonstration and test fault injection: None, "error" or "wrong"

    def compile(self, documents):
        if self.retired:
            raise EngineUnavailable(f"{self.artifact} is retired")
        return self._compile([(rule_of(d), d) for d in documents])

    def run(self, program, record):
        """[(rule_id, version, actions)] of every matching rule, in rule-set order."""
        if self.retired:
            raise EngineUnavailable(f"{self.artifact} is retired")
        if self.fault == "error":
            raise RuntimeError(f"Injected fault in {self.artifact}")
        matches = self._run(program, record)
        if self.fault == "wrong":  # a defective engine: every result differs from the reference
            return [] if matches else program.first
        return matches

    def describe(self):
        return {"artifact": self.artifact, "implementation": self.implementation, "retired": self.retired,
                "fault": self.fault}


class _Program:
    def __init__(self, **values):
        self.__dict__.update(values)


class InterpretedEngine(Engine):
    artifact, implementation = "engine-v1", "Interpreter: walks every rule's condition tree in order"

    def _compile(self, rules):
        program = [(r["rule_id"], r["version"], r["conditions"], actions) for (r, actions), _ in rules]
        first = [(program[0][0], program[0][1], [{"action_type": "BLOCK", "parameters": {}}])] if program else []
        return _Program(rules=program, first=first)

    def _walk(self, node, record):
        if node["type"] == "condition":
            return holds(node["operator"], record.get(node["field"]), node["value"])
        results = [self._walk(child, record) for child in node["children"]]
        return all(results) if node["logical_operator"] == "AND" else any(results)

    def _run(self, program, record):
        return [(rule_id, version, [dict(a, parameters=dict(a["parameters"])) for a in actions])
                for rule_id, version, conditions, actions in program.rules if self._walk(conditions, record)]


class IndexedEngine(Engine):
    artifact, implementation = "engine-v2", "Compiled closures with a top-level equality index"

    @staticmethod
    def _closure(node):
        if node["type"] == "condition":
            field, op, constant = node["field"], node["operator"], node["value"]
            return lambda record: holds(op, record.get(field), constant)
        parts = tuple(IndexedEngine._closure(child) for child in node["children"])
        if node["logical_operator"] == "AND":
            return lambda record: all(part(record) for part in parts)
        return lambda record: any(part(record) for part in parts)

    def _compile(self, rules):
        compiled, index, always = [], {}, []
        for position, ((rule, actions), _) in enumerate(rules):
            conditions = rule["conditions"]
            compiled.append((rule["rule_id"], rule["version"], self._closure(conditions), tuple(actions)))
            # A rule whose top-level AND requires field == text can only match records with that value.
            key = None
            if conditions["type"] == "group" and conditions["logical_operator"] == "AND":
                key = next(((c["field"], c["value"]) for c in conditions["children"]
                            if c.get("type") == "condition" and c["operator"] == "EQ" and isinstance(c["value"], str)),
                           None)
            if key:
                index.setdefault(key[0], {}).setdefault(key[1], []).append(position)
            else:
                always.append(position)
        first = [(compiled[0][0], compiled[0][1], [{"action_type": "BLOCK", "parameters": {}}])] if compiled else []
        return _Program(rules=compiled, index=index, always=always, first=first)

    def _run(self, program, record):
        selected = set(program.always)
        for field, values in program.index.items():
            value = record.get(field)
            if isinstance(value, str):
                selected.update(values.get(value, ()))
        matches = []
        for position in sorted(selected):
            rule_id, version, test, actions = program.rules[position]
            if test(record):
                matches.append((rule_id, version, [{"action_type": a["action_type"],
                                                     "parameters": dict(a["parameters"])} for a in actions]))
        return matches


def bank_engines():
    return [InterpretedEngine(), IndexedEngine()]
