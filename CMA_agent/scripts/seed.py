"""Version 1 synthetic fixtures. Run with python -m scripts.seed."""
import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import MetaData, Table, func, select
from sqlalchemy.dialects.postgresql import insert
from app.db import local_admin_engine


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def records(tenant):
    yield "bank_profiles",dict(institution_name=f"Synthetic {tenant}",supported_channels=["CASH","UPI","NEFT","RTGS","IMPS"])
    start = date(2026, 1, 1)
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for domain, channel in enumerate(("CASH","UPI","NEFT","RTGS","IMPS"), 1):
        doc = f"SYN-CIRC-{domain}"
        quotes = {str(i): f"Synthetic requirement: block unverified {channel} transfers at or above INR {50000*i}." for i in range(1, 5)}
        content = "\n".join(quotes.values())
        yield "documents", dict(document_id=doc, document_version=1, document_title=f"Synthetic {channel} safeguards",document_reference=doc, issuing_authority="Fictional Payments Council",document_type="CIRCULAR",publication_date=start,effective_date=start,document_content=content,document_status="ACTIVE",document_checksum=digest(content),document_uri=f"synthetic://{tenant}/{doc}")
        for i, quote in quotes.items():
            oid = f"{doc}-{i}"
            yield "clauses", dict(document_id=doc,document_version=1,clause_id=i,clause_title=f"Tier {i}",clause_content=quote)
            yield "obligations", dict(obligation_id=oid,document_id=doc,document_version=1,clause_id=i,description=quote)
            pid = f"POL-{channel}-{i}"
            yield "policies", dict(policy_id=pid,policy_name=f"Synthetic {channel} tier {i}")
            yield "policy_versions", dict(policy_id=pid,policy_version="1.0",policy_description=quote,policy_status="ACTIVE",document_id=doc,document_version=1,effective_from=start,updated_at=now)
            yield "sections", dict(policy_id=pid,policy_version="1.0",policy_section_id=i,section_title="Transaction safeguards",section_content=quote)
            rid = f"RULE-{channel}-{i}"
            yield "controls",dict(control_id=f"CTRL-{channel}-{i}",version=1,policy_id=pid,
                policy_version="1.0",policy_section_id=i,control_type="MANUAL",
                description=f"Review {channel} tier {i} blocked transfers against section {i}.")
            for version in (1,2):
                amount = int(i)*50000*(2 if version==1 else 1)
                leaves = [dict(field="txn.channel",operator="EQ",value=channel),dict(field="txn.amount",operator="GTE",value=amount),dict(field="txn.currency",operator="EQ",value="INR"),dict(field="customer.pan_verified",operator="EQ",value=False)]
                dsl = dict(profile="synthetic-v1",when={"AND":leaves},actions=[{"name":"BLOCK","parameters":{}}])
                boundary = date(2027,1,1)
                yield "rules", dict(rule_id=rid,rule_version=version,rule_name=f"{channel} tier {i}",rule_description=quote,business_purpose="Protect unverified transfers",rule_status="HISTORICAL" if version==1 else "ACTIVE",rule_dsl=dsl,conditions_summary=f"Unverified {channel} transfers from INR {amount}",actions_summary="Block qualifying transfers",policy_id=pid,policy_version="1.0",policy_section_id=i,obligation_id=oid,document_id=doc,document_version=1,clause_id=i,effective_from=start if version==1 else boundary,effective_to=boundary if version==1 else None,parent_rule_id=rid if version==2 else None,parent_version=1 if version==2 else None,change_reason="Initial synthetic baseline" if version==1 else "Lower synthetic threshold",checksum=digest(dsl),created_at=now,updated_at=now)
    for name, typ in (("txn.channel","string"),("txn.amount","decimal"),("txn.currency","string"),("customer.pan_verified","boolean")):
        yield "fields", dict(field_id=name,schema_version=1,is_active=True,field_name=name,data_type=typ,description="Synthetic transaction field",allowed_operators=["EQ","GTE"] if typ=="decimal" else ["EQ"],sensitivity_level="INTERNAL")
    for op, types in (("EQ",["string","decimal","boolean"]),("GTE",["decimal"])):
        yield "operators",dict(operator_id=op,registry_version=1,is_active=True,operator_name=op,supported_data_types=types,parameter_schema={"type":["string","number","boolean"] if op=="EQ" else "number"})
    yield "actions",dict(action_id="BLOCK",registry_version=1,is_active=True,action_name="BLOCK",description="Synthetic blocking decision",parameter_schema={"type":"object","additionalProperties":False},supported_rule_types=["TRANSACTION_RULE"])
    # Authored boundary oracle for tier-one INR cash cases, independent of rule execution.
    cases=[("49999.99","CASH",False,"ALLOW"),("50000","CASH",False,"BLOCK"),("50000.01","CASH",False,"BLOCK"),("75000","CASH",True,"ALLOW"),("12.50","UPI",False,"ALLOW"),("950000","RTGS",False,"BLOCK")]
    rows=[]
    for j in range(18000):
        amount,channel,verified,outcome=cases[j%len(cases)]
        rows.append(dict(dataset_id="SYN-T08",dataset_version=1,transaction_id=f"T{j:05}",customer_id=f"C{j%701}",account_id=f"A{j%997}",transaction_amount=Decimal(amount),currency="INR",transaction_type="TRANSFER",transaction_channel=channel,transaction_timestamp=now.replace(year=2027)+timedelta(minutes=7*j),source_account=f"A{j%997}",destination_account=f"B{j%467}",country="IN",risk_category=("LOW","HIGH")[j%2],pan_verified=verified,expected_outcome=outcome))
    manifest=[{k:str(v) for k,v in row.items()} for row in rows]
    yield "datasets",dict(dataset_id="SYN-T08",dataset_version=1,generation_seed=0,checksum=digest(manifest))
    for row in rows:
        yield "transactions",row


def main():
    with local_admin_engine().begin() as conn:
        metadata=MetaData()
        for tenant in ("BANK-001","BANK-002"):
            batches={}
            for table,row in records(tenant):
                batches.setdefault(table,[]).append(dict(tenant_id=tenant,**row))
            for name,rows in batches.items():
                table=Table(name,metadata,schema="banking",autoload_with=conn,extend_existing=True)
                # Explicit nulls for optional columns keep batch shapes consistent.
                statement=insert(table).on_conflict_do_nothing(index_elements=list(table.primary_key))
                conn.execute(statement,rows)
                print(tenant,name,conn.scalar(select(func.count()).select_from(table).where(table.c.tenant_id==tenant)))


if __name__=="__main__":
    main()
