"""Live synthetic retrieval and graph test using transaction-local reader identity."""
from sqlalchemy import text
from app.db import local_admin_engine
from app.kb import search, hydrate_rule
from app.workflow import workflow
from app.rea_result import pending_result
from datetime import date
from pathlib import Path


def main():
    with local_admin_engine().connect() as conn:
        conn.exec_driver_sql("CREATE ROLE prism_smoke_read NOLOGIN")
        conn.exec_driver_sql("GRANT prism_shared_reader TO prism_smoke_read")
        conn.exec_driver_sql("INSERT INTO banking.reader_scope VALUES('prism_smoke_read','BANK-001')")
        conn.exec_driver_sql("SET LOCAL SESSION AUTHORIZATION prism_smoke_read")
        query="Synthetic requirement: block unverified CASH transfers at or above INR 50000."
        hits=search(conn,"BANK-001",query,"rules",{"rule_id":"RULE-CASH-1","rule_version":2})
        key=hits[0]["source_key"]
        rule=hydrate_rule(conn,"BANK-001",key["rule_id"],key["rule_version"],hits[0]["source_checksum"])
        print("Hybrid hit",key["rule_id"],key["rule_version"],"checksum verified")
        clause=conn.scalar(text("SELECT clause_content FROM banking.clauses WHERE document_id='SYN-CIRC-1' AND clause_id='1'"))
        policy=conn.scalar(text("SELECT section_content FROM banking.sections WHERE policy_id='POL-CASH-1'"))
        complete=conn.scalar(text("SELECT count(*) FROM banking.rules"))==40
        graph=workflow(conn,"BANK-001",inventory_complete=complete,verified_policy_consistency=policy==clause==query)
        conditions=[dict(field="txn.channel",operator="EQ",value="CASH"),
                    dict(field="txn.amount",operator="GTE",value=50000),
                    dict(field="txn.currency",operator="EQ",value="INR"),
                    dict(field="customer.pan_verified",operator="EQ",value=False)]
        required={"profile":"synthetic-v1","when":{"AND":conditions},"actions":[{"name":"BLOCK","parameters":{}}]}
        state=graph.invoke(dict(tenant="BANK-001",description=clause,as_of="2027-01-01",required=required))
        print("Live graph",state["classification"],"attempts",state["attempts"],"verified source IDs",len(state["validated_sections"]))
        assert state["classification"]=="FULL"
        assert rule["rule_dsl"]==required
        sections=[s["source_key"] for s in state["sections"] if s["chunk_id"] in state["validated_sections"]]
        assert any(s["policy_id"]==rule["policy_id"] for s in sections)
        artifact=pending_result(workflow_id="SMOKE-WF-001",task_id="SMOKE-CMA-001",correlation_id="SMOKE-CORR-001",
            tenant_id="BANK-001",obligations=[dict(obligation_id=rule["obligation_id"],classification=state["classification"],
            regulatory_source=dict(document_id=rule["document_id"],clause_id=rule["clause_id"]),
            obligation_description=clause,matched_policies=[dict(policy_id=s["policy_id"],version=s["policy_version"],
            section=s["policy_section_id"]) for s in sections],existing_rule=dict(rule_id=rule["rule_id"],version=rule["rule_version"]),
            identified_gaps=[],rule_requirements=dict(conditions=conditions,condition_logic="AND",required_action="BLOCK",severity="HIGH",
            effective_date=date(2027,1,1)),evidence=dict(regulatory_clause=rule["clause_id"],comparison_method="DETERMINISTIC"))])
        Path("data/sample_outputs/CMA_LIVE_SMOKE.json").write_text(artifact.model_dump_json(indent=2),encoding="utf-8")
        conn.rollback()


if __name__=="__main__":
    main()
