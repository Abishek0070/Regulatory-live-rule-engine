"""Fixed synthetic query labels authored independently of search ranking."""
from app.db import engine
from app.kb import search

CASES=[
    ("cardholder CARD transfer missing verification INR 50000","POL-CARD-EVAL"),
    ("unverified cash transfer 50000 INR","POL-CASH-1"),
    ("UPI transfer 100000 verification","POL-UPI-2"),
    ("NEFT unverified transfer 150000 INR","POL-NEFT-3"),
    ("RTGS unverified transfer 200000 INR","POL-RTGS-4"),
    ("unverified IMPS transfer 100000 INR","POL-IMPS-2")]

if __name__=="__main__":
    with engine().connect() as conn:
        hits=0
        for query,expected in CASES:
            actual=[r["source_key"]["policy_id"] for r in search(conn,"BANK-001",query,"sections",limit=5)]
            hits+=expected in actual
            print(expected,actual)
        print("Recall@5",hits,"/",len(CASES))
