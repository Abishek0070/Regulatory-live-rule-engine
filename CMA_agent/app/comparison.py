"""Finite partition proof for the provisional registry. Inputs are hydrated DSL."""
from decimal import Decimal
from itertools import product
from math import prod

FIELDS={"txn.amount":"decimal","txn.currency":"string","txn.channel":"string",
        "customer.pan_verified":"boolean"}


class Unsupported(ValueError):
    pass


def leaves(expr):
    if not isinstance(expr,dict):
        raise Unsupported("Invalid expression")
    if len(expr)==1 and next(iter(expr)) in ("AND","OR"):
        children=next(iter(expr.values()))
        if not isinstance(children,list) or not children:
            raise Unsupported("Empty predicate")
        for child in children:
            yield from leaves(child)
    elif set(expr)=={"field","operator","value"}:
        field,op,value=expr["field"],expr["operator"],expr["value"]
        if field not in FIELDS or op not in ("EQ","GTE"):
            raise Unsupported("Field/operator outside local registry")
        kind=FIELDS[field]
        if kind=="decimal":
            if type(value) not in (int,Decimal) or Decimal(value)*100 != (Decimal(value)*100).to_integral_value():
                raise Unsupported("Amount must be exact INR minor units")
        elif op!="EQ" or type(value)!={"string":str,"boolean":bool}[kind]:
            raise Unsupported("Parameter type mismatch")
        yield field,value
    else:
        raise Unsupported("Unsupported DSL structure")


def matches(expr,point):
    if "AND" in expr:
        return all(matches(x,point) for x in expr["AND"])
    if "OR" in expr:
        return any(matches(x,point) for x in expr["OR"])
    actual=point[expr["field"]]
    return actual==expr["value"] if expr["operator"]=="EQ" else actual>=expr["value"]


def compare(required,existing,*,inventory_complete,policy_consistent):
    """Caller supplies all in-scope effective rules and verified policy evidence."""
    if not inventory_complete or not policy_consistent:
        return "NEEDS_REVIEW",None
    domains={}
    try:
        for rule in [required,*existing]:
            if set(rule)!={"profile","actions","when"} or rule["profile"]!="synthetic-v1":
                raise Unsupported("Unsupported profile or exceptions")
            if rule["actions"]!=[{"name":"BLOCK","parameters":{}}]:
                raise Unsupported("Unsupported action semantics")
            for field,value in leaves(rule["when"]):
                values=domains.setdefault(field,set())
                if field=="txn.amount":
                    step=Decimal("0.01")
                    values.update([Decimal(value)-step,Decimal(value),Decimal(value)+step])
                elif FIELDS[field]=="boolean":
                    values.update([True,False])
                else:
                    values.update([None,value])
    except Unsupported:
        return "NEEDS_REVIEW",None
    if prod(map(len,domains.values()))>100000:
        return "NEEDS_REVIEW",None
    overlap=False
    witness=None
    excessive=False
    required_seen=False
    for values in product(*domains.values()):
        point=dict(zip(domains,values))
        wanted=matches(required["when"],point)
        covered=any(matches(r["when"],point) for r in existing)
        required_seen |= wanted
        excessive |= covered and not wanted
        overlap |= covered and wanted
        if wanted and not covered and witness is None:
            witness=point
    if not required_seen or excessive:
        return "NEEDS_REVIEW",None
    if witness is None:
        return "FULL",None
    if overlap:
        return "PARTIAL",witness
    return ("NEEDS_REVIEW" if existing else "NEW"),witness
