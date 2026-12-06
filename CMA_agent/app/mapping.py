"""Map an authenticated task using one tenant-scoped, repeatable-read snapshot."""
import re
from sqlalchemy import text
from app.comparison import compare
from app.contracts import validate_task
from app.kb import checksum, hydrate_rule
from app.project import ReviewRequired, incoming_requirements
from app.rea_result import Outcome, pending_result
from app.workflow import workflow
from app import ui_trace
from app.rea_compatibility import assess as assess_rea_compatibility


def map_task(conn, raw, *, tenant, workflow_id, correlation_id, inventory_digest,
             upstream_provenance=None, development_bank_scope=None):
    """inventory_digest must come from an independent trusted inventory manifest."""
    task = validate_task(raw, tenant, workflow_id)
    if "ria_input" in task:
        from app.ria_workflow import workflow as ria_workflow
        source = task["ria_input"]
        graph = ria_workflow(conn, tenant)
        reviews = []
        for index, obligation in enumerate(source["obligations"], 1):
            try:
                state = graph.invoke({"tenant": tenant, "document": source["document"],
                                      "ria_source": source,
                                      "upstream_provenance": upstream_provenance,
                                      "development_bank_scope": development_bank_scope,
                                      "document_hash": source.get("sha256"), "obligation": obligation,
                                      "all_obligations": source["obligations"],
                                      "obligation_index": index})
                label = state.get("classification", "HUMAN_REVIEW")
                if label not in ("FULL", "PARTIAL", "NEW", "HUMAN_REVIEW"):
                    label = "HUMAN_REVIEW"
                comparisons = state.get("comparisons") or []
                references = {kind: [{"coverage_id": item["coverage_id"],
                                       "source_id": item["source_id"],
                                       "source_version": item["source_version"]}
                                     for item in comparisons if item["source_type"] == kind]
                              for kind in ("POLICY", "CONTROL", "RULE")}
                reviews.append({"obligation_id": obligation["obligation_id"],
                                "obligation_description": obligation["statement"],
                                "regulatory_source": {"regulator": source["document"]["regulator"],
                                                      "document_reference": source["document"]["source_url"],
                                                      "claimed_sha256": source.get("sha256")},
                                "source_evidence": obligation.get("citation") or {},
                                "requirement_type": (state.get("normalized") or {}).get("requirement_type"),
                                "rea_compatibility": assess_rea_compatibility(state.get("normalized")),
                                "normalized_requirement": state.get("normalized"),
                                "retrieved_evidence": state.get("candidates", []),
                                "retrieval_status": state.get("retrieval_status", "UNAVAILABLE"),
                                "registry_supported": state.get("registry_supported"),
                                "registry": state.get("registry"),
                                "comparison_eligible": state.get("comparison_eligible", False),
                                "comparison_blockers": state.get("comparison_blockers", []),
                                "matched_policies": references["POLICY"],
                                "matched_controls": references["CONTROL"],
                                "matched_rules": references["RULE"],
                                "existing_rule": references["RULE"][0] if len(references["RULE"]) == 1 else None,
                                "comparison_evidence": comparisons,
                                "routing_recommendation": "OWNER_REVIEW" if label == "HUMAN_REVIEW" else "OWNER_APPROVAL",
                                "identified_gaps": ([{"gap_type": "INSUFFICIENT_EVIDENCE",
                                                     "description": state.get("review_reason", "Comparison unavailable")}]
                                                     if label == "HUMAN_REVIEW" else
                                                     [{"gap_type": "NO_APPLICABLE_COVERAGE",
                                                       "description": "No applicable structured coverage in " +
                                                           state.get("retrieval_completeness", {}).get("declared_scope", "verified search scope")}]
                                                     if label == "NEW" else
                                                     [gap for item in comparisons for gap in item.get("gaps", [])]),
                                "classification": label, "human_review_required": label == "HUMAN_REVIEW",
                                "human_review_reason": state.get("review_reason", "") if label == "HUMAN_REVIEW" else "",
                                "comparison_status": ("COVERED" if label == "FULL" else
                                                      "PARTIALLY_COVERED" if label == "PARTIAL" else
                                                      "NOT_COVERED" if label == "NEW" else "NOT_VERIFIED"),
                                "comparison_eligible": state.get("comparison_eligible", False),
                                "comparison_blockers": state.get("comparison_blockers", []),
                                "evidence_trust": state.get("evidence_trust", "UNVERIFIED"),
                                "retrieval_completeness": state.get("retrieval_completeness", {}),
                                "comparison_attempted": state.get("comparison_attempted", False),
                                "comparison_completed": state.get("comparison_completed", False)})
            except Exception:
                reviews.append({"obligation_id": obligation["obligation_id"],
                                "obligation_description": obligation["statement"],
                                "regulatory_source": {"regulator": source["document"]["regulator"],
                                                      "document_reference": source["document"]["source_url"],
                                                      "claimed_sha256": source.get("sha256")},
                                "source_evidence": obligation.get("citation") or {},
                                "requirement_type": None, "normalized_requirement": None,
                                "rea_compatibility": assess_rea_compatibility(None),
                                "retrieved_evidence": [], "retrieval_status": "UNAVAILABLE",
                                "registry_supported": None, "classification": "HUMAN_REVIEW",
                                "registry": None,
                                "comparison_eligible": False,
                                "comparison_blockers": ["PROCESSING_DEPENDENCY_UNAVAILABLE"],
                                "evidence_trust": "UNAVAILABLE", "retrieval_completeness": {},
                                "comparison_attempted": False, "comparison_completed": False,
                                "identified_gaps": [{"gap_type": "INSUFFICIENT_EVIDENCE",
                                                     "description": "Processing dependency unavailable"}],
                                "human_review_required": True,
                                "human_review_reason": "Processing dependency unavailable"})
            ui_trace.record_obligation(index,"review" if reviews[-1]["classification"] == "HUMAN_REVIEW" else "completed")
        if all(item["classification"] == "HUMAN_REVIEW" for item in reviews):
            raise ReviewRequired("One or more RIA obligations require human review", reviews)
        from app.ria_result import CMAGenericResult, GenericProcessing
        review = any(item["classification"] == "HUMAN_REVIEW" for item in reviews)
        return CMAGenericResult(tenant_id=tenant, workflow_id=workflow_id,
            task_id=task["task_id"], correlation_id=correlation_id,
            status="REVIEW" if review else "COMPLETED",
            processing=GenericProcessing(status="REVIEW_REQUIRED" if review else "COMPLETE"),
            obligations=reviews)
    payload = task["payload"]
    day = payload["effective_date"]
    inventory = conn.execute(text("""SELECT rule_id,rule_version,checksum FROM banking.rules
        WHERE tenant_id=:tenant ORDER BY rule_id,rule_version"""), {"tenant":tenant}).all()
    if not inventory or checksum([list(r) for r in inventory]) != inventory_digest:
        raise ReviewRequired("Inventory manifest is absent or stale")
    outputs = []
    for obligation in payload["obligations"]:
        req = incoming_requirements(obligation, day)
        params = dict(t=tenant,doc=payload["circular_id"],cl=obligation["clause_id"],day=day)
        clauses = conn.execute(text("""SELECT c.clause_content FROM banking.clauses c
            JOIN banking.documents d USING(tenant_id,document_id,document_version)
            WHERE c.tenant_id=:t AND c.document_id=:doc AND c.clause_id=:cl
            AND d.effective_date<=:day AND d.document_status='ACTIVE'"""), params).scalars().all()
        if clauses != [obligation["source_evidence"]["quote"]]:
            raise ReviewRequired("Regulatory clause cannot be verified uniquely")
        leaves = [condition.model_dump() for condition in req.conditions]
        # This source grammar is owned by the synthetic seed. Other clause forms
        # require a separately validated interpreter before engineering handoff.
        parsed = re.fullmatch(r"Synthetic requirement: block unverified ([A-Z]+) transfers at or above ([A-Z]{3}) ([0-9]+)\.", clauses[0])
        if not parsed:
            raise ReviewRequired("Unsupported source-clause semantics")
        channel,currency,threshold = parsed.groups()
        permitted=conn.scalar(text("SELECT :channel=ANY(supported_channels) FROM banking.bank_profiles WHERE tenant_id=:t"),
                              {"channel":channel,"t":tenant})
        if not permitted:
            raise ReviewRequired("Bank profile does not establish product applicability")
        expected = {("txn.channel","EQ",channel),("txn.currency","EQ",currency),
                    ("txn.amount","GTE",int(threshold)),("customer.pan_verified","EQ",False)}
        if {(c["field"],c["operator"],c["value"]) for c in leaves} != expected:
            raise ReviewRequired("Normalized conditions disagree with the exact regulatory clause")
        required = {"profile":"synthetic-v1","when":{"AND":leaves},
                    "actions":[{"name":req.required_action,"parameters":{}}]}
        graph = workflow(conn,tenant,inventory_complete=True,verified_policy_consistency=True)
        state = graph.invoke(dict(tenant=tenant,description=clauses[0],required=required,as_of=day))
        label = state["classification"]
        if label not in ("FULL","PARTIAL","NEW"):
            raise ReviewRequired(state.get("reason","Coverage unresolved"))
        policies = []
        for hit in state["sections"]:
            if hit["chunk_id"] not in state["validated_sections"]:
                continue
            key=hit["source_key"]
            actual=conn.execute(text("""SELECT s.section_content FROM banking.sections s
                JOIN banking.policy_versions v USING(tenant_id,policy_id,policy_version)
                WHERE s.tenant_id=:t AND s.policy_id=:policy_id AND s.policy_version=:policy_version
                AND s.policy_section_id=:policy_section_id AND v.effective_from<=:day
                AND (v.effective_to IS NULL OR v.effective_to>:day) AND v.policy_status='ACTIVE'"""),
                {**key,**params}).scalar_one_or_none()
            if actual != clauses[0] or actual not in hit["content"]:
                raise ReviewRequired("Selected policy does not establish the regulatory requirement")
            policies.append(dict(policy_id=key["policy_id"],version=key["policy_version"],section=key["policy_section_id"]))
        if not policies:
            raise ReviewRequired("Missing policy evidence")
        target=None
        gaps=[]
        if label!="NEW":
            candidates=[]
            for rid,version,digest in inventory:
                rule=hydrate_rule(conn,tenant,rid,version,digest)
                if not (rule["effective_from"]<=req.effective_date and
                        (rule["effective_to"] is None or req.effective_date<rule["effective_to"])):
                    continue
                if rule["rule_status"] not in ("ACTIVE","HISTORICAL"):
                    continue
                if dict(policy_id=rule["policy_id"],version=rule["policy_version"],section=rule["policy_section_id"]) not in policies:
                    continue
                result,_=compare(required,[rule["rule_dsl"]],inventory_complete=True,policy_consistent=True)
                if result==label:
                    candidates.append(rule)
            if len(candidates)!=1:
                raise ReviewRequired("Single exact rule reference cannot represent this proof")
            rule=candidates[0]
            target=dict(rule_id=rule["rule_id"],version=rule["rule_version"])
            if label=="PARTIAL":
                old=rule["rule_dsl"]["when"].get("AND",[])
                if len(old)!=len(leaves) or any(set(c)!={"field","operator","value"} for c in old):
                    raise ReviewRequired("Complex gap cannot be projected")
                for cond in leaves:
                    matches=[c for c in old if (c["field"],c["operator"])==(cond["field"],cond["operator"])]
                    if len(matches)!=1:
                        raise ReviewRequired("Unrepresentable field gap")
                    if matches[0]["value"]!=cond["value"]:
                        if cond["field"]!="txn.amount":
                            raise ReviewRequired("Unsupported gap type")
                        gaps.append(dict(field=cond["field"],operator=cond["operator"],existing_value=matches[0]["value"],
                                         required_value=cond["value"],gap_type="THRESHOLD_MISMATCH"))
                if not gaps:
                    raise ReviewRequired("Missing field-level proof")
        outputs.append(Outcome(obligation_id=obligation["obligation_id"],classification=label,
            regulatory_source=dict(document_id=params["doc"],clause_id=params["cl"]),
            obligation_description=obligation["description"],matched_policies=policies,existing_rule=target,
            identified_gaps=gaps,rule_requirements=req,evidence=dict(regulatory_clause=params["cl"],comparison_method="DETERMINISTIC")))
    return pending_result(workflow_id=workflow_id,task_id=task["task_id"],tenant_id=tenant,
                          correlation_id=correlation_id,obligations=outputs)
