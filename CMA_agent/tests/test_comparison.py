from app.comparison import compare


def rule(amount):
    return {"profile":"synthetic-v1","when":{"AND":[{"field":"txn.amount","operator":"GTE","value":amount},{"field":"txn.channel","operator":"EQ","value":"CASH"}]},"actions":[{"name":"BLOCK","parameters":{}}]}


def check(existing,complete=True):
    return compare(rule(50000),existing,inventory_complete=complete,policy_consistent=True)


def test_cash_coverage():
    assert check([rule(50000)])[0]=="FULL"
    status,point=check([rule(100000)])
    assert status=="PARTIAL" and 50000<=point["txn.amount"]<100000
    assert check([])[0]=="NEW"
    assert check([],False)[0]=="NEEDS_REVIEW"
    assert check([rule(49999)])[0]=="NEEDS_REVIEW"


def test_unsupported_and_nested():
    nested=rule(50000)
    nested["when"]={"OR":[nested["when"],nested["when"]]}
    assert check([nested])[0]=="FULL"
    nested["exceptions"]=["unknown exemption"]
    assert check([nested])[0]=="NEEDS_REVIEW"
