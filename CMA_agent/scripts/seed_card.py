"""Add the fictional BANK-001 CARD product and its policy, without rule writes."""
import json
from pathlib import Path
from sqlalchemy import MetaData, Table, text
from sqlalchemy.dialects.postgresql import insert
from app.db import local_admin_engine
from scripts.seed import digest


def main():
    task=json.loads(Path("data/sample_inputs/verify_new.json").read_bytes())
    payload=task["payload"]
    ob=payload["obligations"][0]
    quote=ob["source_evidence"]["quote"]
    doc=dict(document_id=payload["circular_id"],document_version=1)
    clause=dict(**doc,clause_id=ob["clause_id"])
    policy=dict(policy_id="POL-CARD-EVAL",policy_version="1.0")
    day=payload["effective_date"]
    rows=[
        ("documents",dict(**doc,document_title="Synthetic CARD product safeguards",document_reference=doc["document_id"],
            issuing_authority=payload["regulator"],document_type="CIRCULAR",publication_date=day,effective_date=day,
            document_content=quote,document_status="ACTIVE",document_checksum=digest(quote),document_uri="synthetic://BANK-001/card-evaluation")),
        ("clauses",dict(**clause,clause_title="Unverified CARD transfers",clause_content=quote)),
        ("obligations",dict(**clause,obligation_id=ob["obligation_id"],description=quote)),
        ("policies",dict(policy_id=policy["policy_id"],policy_name="Synthetic CARD policy")),
        ("policy_versions",dict(**policy,**doc,policy_description=quote,policy_status="ACTIVE",effective_from=day,updated_at=day)),
        ("sections",dict(**policy,policy_section_id="1",section_title="CARD safeguards",section_content=quote))]
    with local_admin_engine().begin() as conn:
        conn.execute(text("""UPDATE banking.bank_profiles SET supported_channels=array_append(supported_channels,'CARD')
            WHERE tenant_id=:t AND NOT ('CARD'=ANY(supported_channels))"""),{"t":task["tenant_id"]})
        for name,row in rows:
            table=Table(name,MetaData(),schema="banking",autoload_with=conn)
            conn.execute(insert(table).values(tenant_id=task["tenant_id"],**row).on_conflict_do_nothing())


if __name__=="__main__":
    main()
