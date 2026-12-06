"""Project only evidence-verified internal drafts into the proposed external shape."""
from datetime import date
from app.rea_result import pending_result, Outcome, Requirements
from pydantic import ValidationError
from app.contracts import REPORT


class ReviewRequired(ValueError):
    def __init__(self, reason, obligations=None):
        super().__init__(reason)
        self.obligations = obligations


def incoming_requirements(obligation,effective_date):
    if (obligation["applicability"]!="APPLICABLE" or obligation["obligation_type"]!="TRANSACTION_RULE"
            or obligation.get("exceptions") or obligation["condition_logic"]!="AND"):
        raise ReviewRequired("Applicability, exceptions or predicate require review")
    conditions=[]
    currencies=set()
    for raw in obligation["conditions"]:
        condition=dict(raw)
        if "currency" in condition:
            if condition["field"]!="txn.amount":
                raise ReviewRequired("Currency attached to a non-monetary condition")
            currencies.add(condition.pop("currency"))
        if condition["field"]=="txn.currency" and condition["operator"]=="EQ":
            currencies.add(condition["value"])
        conditions.append(condition)
    if len(currencies)>1:
        raise ReviewRequired("Inconsistent currency constraints")
    if currencies and not any(c["field"]=="txn.currency" for c in conditions):
        conditions.append(dict(field="txn.currency",operator="EQ",value=currencies.pop()))
    try:
        return Requirements(conditions=conditions,condition_logic="AND",required_action=obligation["required_action"],
                            severity=obligation["severity"],effective_date=date.fromisoformat(effective_date))
    except (ValidationError,ValueError) as exc:
        raise ReviewRequired("Unsupported requirement in external profile") from exc


def project(report,correlation_id,descriptions):
    REPORT.validate(report)
    results=[]
    for item in report["mapping_results"]:
        label={"MODIFY":"PARTIAL","NEW":"NEW","COMPLIANT":"FULL"}.get(item["status"])
        if label is None or item["inventory_state"]!="COMPLETE" or item["missing_evidence"]:
            raise ReviewRequired("Non-actionable or incomplete mapping")
        refs=item["matched_rules"]
        if len(refs)!=(0 if label=="NEW" else 1):
            raise ReviewRequired("Rule references cannot be represented losslessly")
        req=item["rule_requirements"]
        if not req or req.get("preservation_constraints") or item.get("process_task"):
            raise ReviewRequired("Projection requires separately versioned semantics")
        clauses=[e for e in item["evidence"] if e["source_kind"]=="CIRCULAR" and e["source_id"]==item["circular_id"] and e["section"]==item["clause_id"]]
        if len(clauses)!=1:
            raise ReviewRequired("Missing exact regulatory evidence")
        if any(not any(e["source_kind"]=="RULE" and e["source_id"]==r["rule_id"] and e["version"]==str(r["version"]) for e in item["evidence"]) for r in refs):
            raise ReviewRequired("Rule provenance missing")
        conditions=req["conditions"]
        if any("currency" in c or "unit" in c for c in conditions) or any("currency" in g for g in item["identified_gaps"]):
            raise ReviewRequired("External contract cannot encode units")
        results.append(Outcome.model_validate(dict(obligation_id=item["obligation_id"],classification=label,
            regulatory_source=dict(document_id=item["circular_id"],clause_id=item["clause_id"]),
            obligation_description=descriptions[item["obligation_id"]],matched_policies=item["matched_policies"],
            existing_rule=refs[0] if refs else None,identified_gaps=item["identified_gaps"],
            rule_requirements=dict(conditions=conditions,condition_logic=req["condition_logic"],
            required_action=req["required_action"],severity=req["severity"],effective_date=date.fromisoformat(req["effective_date"])),
            evidence=dict(regulatory_clause=item["clause_id"],comparison_method="DETERMINISTIC"))))
    return pending_result(workflow_id=report["workflow_id"],task_id=report["task_id"],tenant_id=report["tenant_id"],
                     correlation_id=correlation_id,obligations=results)
