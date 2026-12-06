"""Authored synthetic comparison cases. No labels are derived from the comparator."""
import json
from decimal import Decimal
from pathlib import Path
from app.comparison import compare


def predicate(channel,amount):
    return {"profile":"synthetic-v1","when":{"AND":[{"field":"txn.channel","operator":"EQ","value":channel},
            {"field":"txn.amount","operator":"GTE","value":amount}]},"actions":[{"name":"BLOCK","parameters":{}}]}


def cases():
    for channel in ("CASH","UPI","NEFT","RTGS","IMPS"):
        for threshold in (50000,100000):
            for label,offset,complete,consistent in (
                ("FULL",0,True,True),("PARTIAL",1,True,True),("NEW",None,True,True),
                ("NEEDS_REVIEW",-1,True,True),("NEEDS_REVIEW",None,False,True),
                ("NEEDS_REVIEW",0,True,False)):
                yield dict(channel=channel,required=threshold,existing=None if offset is None else threshold+offset,
                           complete=complete,consistent=consistent,expected=label)


def main():
    rows=list(cases())
    folder=Path("data/evaluation")
    folder.mkdir(exist_ok=True)
    (folder/"comparison_v1.json").write_text(json.dumps(rows,indent=2),encoding="utf-8")
    correct=0
    matrix={}
    for row in rows:
        existing=[] if row["existing"] is None else [predicate(row["channel"],row["existing"])]
        actual,_=compare(predicate(row["channel"],row["required"]),existing,
            inventory_complete=row["complete"],policy_consistent=row["consistent"])
        pair=(row["expected"],actual)
        matrix[pair]=matrix.get(pair,0)+1
        correct+=actual==row["expected"]
    print(correct,len(rows),matrix)


if __name__=="__main__":
    main()
