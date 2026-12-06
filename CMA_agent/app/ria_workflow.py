"""Independent, tenant-scoped RIA obligation analysis graph."""
from typing import TypedDict
from datetime import date
from sqlalchemy import text
from langgraph.graph import StateGraph, START, END
from app.kb import search, verify_index
from app.ria_normalization import normalize
from app.provider_retry import ProviderUnavailable
from app.ui_trace import tracked
from app.coverage import Coverage, Comparison, RetrievalCompleteness, canonicalize, compare as compare_coverage, classify_results
from pydantic import ValidationError
from google.genai.errors import APIError
from httpx import RequestError
from httpx2 import RequestError as GenAIRequestError
import logging
import os
from app.provenance import assess_provenance, local_demo_enabled
from app.source_projection import project as project_source

SOURCE_TYPES = {
    "POLICY_REQUIREMENT": {"POLICY"},
    "OPERATIONAL_CONTROL": {"CONTROL"},
    "CONTRACTUAL_CONTROL": {"CONTROL"},
    "REPORTING_REQUIREMENT": {"POLICY", "CONTROL"},
    "DISCLOSURE_REQUIREMENT": {"POLICY", "CONTROL"},
    "APPLICATION_VALIDATION": {"CONTROL", "RULE"},
}


class State(TypedDict, total=False):
    obligation_index: int
    tenant: str
    document: dict
    obligation: dict
    all_obligations: list[dict]
    document_hash: str | None
    ria_source: dict
    upstream_provenance: dict | None
    development_bank_scope: dict | None
    normalized: dict | None
    normalization_error: str | None
    normalization_diagnostic: str | None
    candidates: list[dict]
    retrieval_status: str
    registry: dict
    registry_supported: bool
    review_reason: str
    comparison_eligible: bool
    comparison_blockers: list[str]
    evidence_trust: str
    provenance_blockers: list[str]
    retrieval_completeness: dict
    canonical_requirement: dict | None
    structured_coverage: list[dict]
    comparisons: list[dict]
    comparison_attempted: bool
    comparison_completed: bool
    classification: str


def workflow(conn, tenant: str):
    allowed = conn.scalar(text("""SELECT EXISTS(SELECT 1 FROM banking.reader_scope
        WHERE login=session_user AND tenant_id=:tenant)
        AND NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname=session_user AND (rolsuper OR rolbypassrls))"""),
        {"tenant": tenant})
    if not allowed:
        raise PermissionError("Tenant reader required")
    try:
        index_current = verify_index(conn, tenant)
    except Exception:
        index_current = False

    def normalize_stage(state):
        try:
            result = normalize(state["obligation"], state["document"], state.get("all_obligations"))
            return {"normalized": project_source(result.model_dump(mode="json"))}
        except ProviderUnavailable as exc:
            logging.getLogger(__name__).warning("Normalization unavailable: %s (%s)",
                exc.code, type(exc).__name__)
            return {"normalized": None, "normalization_error": str(exc),
                    "normalization_diagnostic": exc.code}
        except APIError:
            return {"normalized": None, "normalization_error": "Gemini request failed",
                    "normalization_diagnostic": "PROVIDER_API_ERROR"}
        except (RequestError, GenAIRequestError):
            logging.getLogger(__name__).warning("Normalization network error")
            return {"normalized": None, "normalization_error": "Gemini network unavailable",
                    "normalization_diagnostic": "PROVIDER_NETWORK_ERROR"}
        except ValidationError:
            return {"normalized": None, "normalization_error": "Structured response failed schema validation",
                    "normalization_diagnostic": "NORMALIZATION_SCHEMA_INVALID"}
        except ValueError:
            return {"normalized": None, "normalization_error": "Structured response failed source grounding",
                    "normalization_diagnostic": "NORMALIZATION_GROUNDING_INVALID"}
        except (TimeoutError, ConnectionError):
            return {"normalized": None, "normalization_error": "Gemini connection timed out",
                    "normalization_diagnostic": "PROVIDER_NETWORK_ERROR"}
        except Exception as exc:
            logging.getLogger(__name__).warning("Normalization runtime failure: %s",
                type(exc).__name__)
            return {"normalized": None, "normalization_error": "Structured normalization invalid or unavailable",
                    "normalization_diagnostic": "NORMALIZATION_RUNTIME_" + type(exc).__name__.upper()}

    def validate_provenance(state):
        trust, blockers = assess_provenance(state.get("upstream_provenance"), state["ria_source"])
        return {"evidence_trust": trust, "provenance_blockers": blockers}

    def retrieve(state):
        normalized = state.get("normalized") or {}
        parts = [state["obligation"]["statement"], state["document"]["regulator"],
                 normalized.get("regulatory_domain") or "",
                 state["document"]["source_url"],
                 " ".join(normalized.get("affected_entities") or []),
                 " ".join(normalized.get("affected_operations") or []),
                 " ".join(normalized.get("affected_systems") or []),
                 " ".join(str(item.get("value") or item.get("name") or "")
                          for item in normalized.get("parameters") or []),
                 " ".join(str(item.get("value") or item.get("field") or "")
                          for item in normalized.get("conditions") or [])]
        query = " ".join(part for part in parts if part)[:2000]
        candidates = []
        unavailable = False
        checked = []
        errors = []
        for kind in ("documents", "clauses", "sections", "controls", "rules", "obligations", "cma_coverage"):
            try:
                for row in search(conn, tenant, query, kind, limit=5):
                    candidates.append({"source_type": kind, "source_key": row["source_key"],
                                       "excerpt": row["content"], "score": float(row["score"]),
                                       "verification_state": "CANDIDATE"})
                checked.append(kind)
            except Exception:
                unavailable = True
                errors.append(kind)
        structured = []
        try:
            records = conn.execute(text("""SELECT representation FROM banking.cma_coverage
                WHERE tenant_id=:tenant"""), {"tenant": tenant}).scalars()
            structured = [Coverage.model_validate(row).model_dump(mode="json") for row in records]
            structured_status = "COMPLETE"
        except Exception:
            structured_status = "UNAVAILABLE"
        inventory_complete = False
        inventory_scope = 'BANKING_REPOSITORY_UNPROVEN'
        if structured_status == "COMPLETE":
            sources = SOURCE_TYPES.get(normalized.get("requirement_type"), set())
            tables = {
                "POLICY": ("policy_versions", "policy_id", "policy_version"),
                "CONTROL": ("controls", "control_id", "version"),
                "RULE": ("rules", "rule_id", "rule_version"),
            }
            try:
                fictional_source = (state['document']['regulator'] == 'Fictional Development Authority'
                    and state['document']['source_url'].startswith('https://example.invalid/prism-cma-development/'))
                fictional_scope = ((state['document'].get('development_scope') or
                                    {'dataset_id': 'DEV-CMA-MULTIDOMAIN', 'dataset_version': '1.0'})
                                   if fictional_source and normalized.get('applicability') ==
                                   'FICTIONAL_BANK_DEVELOPMENT' else None)
                development_scope = fictional_scope or state.get('development_bank_scope')
                if (development_scope and state.get('evidence_trust') == 'LOCAL_DEMO'
                        and local_demo_enabled() and os.getenv('CMA_DEVELOPMENT_EVIDENCE') == '1'
                        and normalized.get('regulatory_domain')):
                    dataset_id = development_scope.get('dataset_id', 'DEV-CMA-MULTIDOMAIN')
                    dataset_version = development_scope.get('dataset_version', '1.0')
                    if not isinstance(dataset_id, str) or not isinstance(dataset_version, str):
                        raise ValueError('Invalid development inventory scope')
                    inventory_scope = ('SYNTHETIC_DEVELOPMENT_ONLY:' + dataset_id + ':'
                                       + dataset_version + ':' + normalized['regulatory_domain'])
                    rows = conn.execute(text('''SELECT source_type,reconciliation_status,index_status,
                        source_count,coverage_count,missing_source_ids
                        FROM banking.cma_development_inventory WHERE tenant_id=:tenant
                        AND dataset_id=:dataset_id AND dataset_version=:dataset_version
                        AND regulatory_domain=:domain AND source_type=ANY(:sources)'''),
                        {'tenant': tenant, 'domain': normalized['regulatory_domain'],
                         'dataset_id': dataset_id, 'dataset_version': dataset_version,
                         'sources': list(sources)}).mappings().all()
                    inventory_complete = bool(sources) and {r['source_type'] for r in rows} == sources and all(
                        r['reconciliation_status'] == 'COMPLETE' and r['index_status'] == 'CURRENT'
                        and r['source_count'] == r['coverage_count'] and not r['missing_source_ids']
                        for r in rows)
                else:
                    missing = 0
                    for source_type in sources:
                        table, identity, version = tables[source_type]
                        missing += conn.scalar(text(f"""SELECT count(*) FROM banking.{table} s
                            WHERE s.tenant_id=:tenant AND NOT EXISTS (
                                SELECT 1 FROM banking.cma_coverage c WHERE c.tenant_id=s.tenant_id
                                AND c.source_type=:source_type AND c.source_id=s.{identity}
                                AND c.source_version=CAST(s.{version} AS text))"""),
                            {"tenant": tenant, "source_type": source_type})
                    inventory_complete = bool(sources) and missing == 0
            except Exception:
                inventory_complete = False
        status = "UNAVAILABLE" if unavailable else "PARTIAL" if candidates else "NO_MATCH"
        searched = not unavailable and structured_status == "COMPLETE"
        complete = searched and index_current and inventory_complete
        return {"candidates": candidates, "retrieval_status": status,
                "structured_coverage": structured,
                "retrieval_completeness": {
                    "declared_scope": inventory_scope,
                    "regulatory_domain": normalized.get('regulatory_domain'),
                    "repositories_required": ["banking"],
                    "repositories_checked": ["banking"] if searched else [],
                    "source_types_required": ["documents", "clauses", "sections", "controls", "rules", "obligations", "cma_coverage"],
                    "source_types_checked": checked,
                    "index_status": "CURRENT" if index_current else "UNVERIFIED",
                    "semantic_search_status": "COMPLETE" if not unavailable else "PARTIAL",
                    "structured_search_status": structured_status,
                    "structured_inventory_status": "COMPLETE" if inventory_complete else "INCOMPLETE",
                    "candidate_count": len(candidates),
                    "structured_candidate_count": len(structured),
                    "search_errors": errors + (["cma_coverage"] if structured_status != "COMPLETE" else []),
                    "completeness_status": "SUFFICIENT" if complete else "PARTIAL" if searched else "INSUFFICIENT",
                    "reason": "All source chunks, structured records and searches verified" if complete else
                              "Structured coverage inventory is incomplete" if searched and index_current and not inventory_complete else
                              "Index freshness is not independently proven" if searched else
                              "One or more repositories could not be searched"}}

    def inspect_registry(state):
        fields = {r[0] for r in conn.execute(text("SELECT field_name FROM banking.fields WHERE tenant_id=:t AND is_active"), {"t": tenant})}
        operators = {r[0] for r in conn.execute(text("SELECT operator_name FROM banking.operators WHERE tenant_id=:t AND is_active"), {"t": tenant})}
        actions = {r[0] for r in conn.execute(text("SELECT action_name FROM banking.actions WHERE tenant_id=:t AND is_active"), {"t": tenant})}
        normalized = state.get("normalized") or {}
        conditions = normalized.get("conditions") or []
        supported = (bool(conditions) and normalized.get("required_action") in actions
                     and normalized.get("condition_logic") in ("AND", "OR")
                     and all(c.get("field") in fields and c.get("operator") in operators for c in conditions))
        return {"registry": {"fields": sorted(fields), "operators": sorted(operators), "actions": sorted(actions)},
                "registry_supported": supported}

    def assess(state):
        blockers = []
        if state.get("normalization_error"):
            blockers.append("NORMALIZATION_UNAVAILABLE")
            if state.get('normalization_diagnostic'):
                blockers.append(state['normalization_diagnostic'])
            reason = state["normalization_error"]
        elif state.get("provenance_blockers"):
            blockers.extend(state["provenance_blockers"])
            reason = "Required upstream RIA provenance is missing or invalid"
        elif state.get("retrieval_status") == "UNAVAILABLE":
            blockers.append("RETRIEVAL_INCOMPLETE")
            reason = "Tenant knowledge retrieval is unavailable"
        elif state["normalized"]["normalization_status"] != "COMPLETE":
            blockers.append("NORMALIZATION_REVIEW")
            reason = "Regulatory interpretation needs human review"
        else:
            reason = "Comparison eligibility is being checked"
        return {"review_reason": reason, "comparison_eligible": False,
                "comparison_blockers": blockers,
                "evidence_trust": state.get("evidence_trust", "UNVERIFIED")}

    def comparison_eligibility(state):
        blockers = list(state.get("comparison_blockers") or [])
        canonical = None
        if state.get("retrieval_completeness", {}).get("structured_search_status") != "COMPLETE":
            blockers.append("RETRIEVAL_INCOMPLETE")
        if state.get("normalized") and not state.get("normalization_error"):
            try:
                canonical = canonicalize(state["normalized"]).model_dump(mode="json")
            except (ValidationError, ValueError):
                blockers.append("UNSUPPORTED_NORMALIZATION")
            kind = state["normalized"].get("requirement_type")
            if kind == "EXECUTABLE_RULE":
                blockers.append("EXECUTABLE_PROOF_UNAVAILABLE")
            elif kind not in SOURCE_TYPES:
                blockers.append("UNSUPPORTED_REQUIREMENT_TYPE")
        if not canonical and "UNSUPPORTED_NORMALIZATION" not in blockers:
            blockers.append("UNSUPPORTED_NORMALIZATION")
        return {"canonical_requirement": canonical,
                "comparison_eligible": not blockers,
                "comparison_blockers": list(dict.fromkeys(blockers))}

    def compare_stage(state):
        if not state.get("comparison_eligible"):
            return {"comparison_attempted": False, "comparison_completed": False, "comparisons": []}
        required = canonicalize(state["normalized"])
        comparisons = []
        for raw in state.get("structured_coverage") or []:
            existing = Coverage.model_validate(raw)
            if existing.source_type not in SOURCE_TYPES[required.requirement_type]:
                continue
            # Structured rows are claims about authoritative records, not records
            # themselves. Confirm their source identity in this tenant snapshot.
            sources = {
                "POLICY": ("""SELECT 1 FROM banking.policy_versions WHERE tenant_id=:t
                    AND policy_id=:id AND policy_version=:v AND policy_status='ACTIVE'
                    AND effective_from<=:asof AND (effective_to IS NULL OR :asof<effective_to)""",
                    existing.source_version),
                "CONTROL": ("""SELECT 1 FROM banking.controls c JOIN banking.policy_versions p
                    ON p.tenant_id=c.tenant_id AND p.policy_id=c.policy_id
                    AND p.policy_version=c.policy_version WHERE c.tenant_id=:t
                    AND c.control_id=:id AND c.version=:v AND p.policy_status='ACTIVE'
                    AND p.effective_from<=:asof AND (p.effective_to IS NULL OR :asof<p.effective_to)""", None),
                "RULE": ("""SELECT 1 FROM banking.rules WHERE tenant_id=:t AND rule_id=:id
                    AND rule_version=:v AND rule_status='ACTIVE' AND effective_from<=:asof
                    AND (effective_to IS NULL OR :asof<effective_to)""", None),
            }
            sql, version = sources[existing.source_type]
            if version is None:
                try:
                    version = int(existing.source_version)
                except ValueError:
                    continue
            if not conn.scalar(text(sql), {"t": tenant, "id": existing.source_id,
                                           "v": version, "asof": required.effective_on or date.today()}):
                continue
            trust = "AUTHORITATIVE_VERIFIED"
            if existing.verification_state == "DEVELOPMENT_TRUSTED":
                if (state["evidence_trust"] != "LOCAL_DEMO" or not local_demo_enabled() or
                        os.getenv("CMA_DEVELOPMENT_EVIDENCE") != "1"):
                    continue
                trust = "DEVELOPMENT_TRUSTED"
            result = compare_coverage(required, existing, tenant=tenant, trust=trust)
            if result.outcome in ("COVERED", "PARTIALLY_COVERED"):
                comparisons.append({**result.model_dump(mode="json"),
                                    "source_type": existing.source_type,
                                    "source_id": existing.source_id,
                                    "source_version": existing.source_version,
                                    "required_predicates": [item.model_dump(mode="json") for item in required.predicates],
                                    "existing_predicates": [item.model_dump(mode="json") for item in existing.predicates],
                                    "required_scope": required.scope,
                                    "existing_scope": existing.scope,
                                    "required_action": required.action,
                                    "existing_action": existing.action})
        return {"comparison_attempted": True, "comparison_completed": True,
                "comparisons": comparisons}

    def classify(state):
        if not state.get("comparison_completed"):
            reason = state.get('review_reason')
            if not reason or reason == 'Comparison eligibility is being checked':
                labels = {
                    'UNSUPPORTED_NORMALIZATION': 'The requirement cannot be grounded as a complete structured obligation',
                    'UNSUPPORTED_REQUIREMENT_TYPE': 'The requirement type is outside the proven policy and control comparison scope',
                    'EXECUTABLE_PROOF_UNAVAILABLE': 'Executable rule coverage cannot be proven by this comparison path',
                    'RETRIEVAL_INCOMPLETE': 'Bank knowledge retrieval is incomplete',
                }
                blockers = state.get('comparison_blockers') or []
                reason = next((labels[item] for item in blockers if item in labels),
                              'Comparison eligibility could not be established')
            return {"classification": "HUMAN_REVIEW", "review_reason": reason}
        outcomes = state.get("comparisons") or []
        required_sources = SOURCE_TYPES.get((state.get('normalized') or {}).get('requirement_type'), set())
        covered_sources = {item.get('source_type') for item in outcomes
                           if item.get('outcome') == 'COVERED'}
        if covered_sources and not required_sources.issubset(covered_sources):
            return {'classification': 'HUMAN_REVIEW',
                    'comparison_blockers': ['REQUIRED_REPOSITORY_COVERAGE_MISSING'],
                    'review_reason': 'A required policy, control or rule source type has no complete coverage proof'}
        if (any(item['outcome'] == 'COVERED' for item in outcomes)
                and any(item['outcome'] == 'PARTIALLY_COVERED' for item in outcomes)):
            return {'classification': 'HUMAN_REVIEW',
                    'comparison_blockers': ['CONFLICTING_COVERAGE'],
                    'review_reason': 'Applicable coverage assertions disagree'}
        label = classify_results([Comparison.model_validate(item) for item in outcomes],
            RetrievalCompleteness.model_validate(state["retrieval_completeness"]),
            eligible=state.get("comparison_eligible", False))
        if label == "HUMAN_REVIEW":
            completeness = state.get("retrieval_completeness", {})
            return {"classification": label,
                    "comparison_blockers": ["RETRIEVAL_COMPLETENESS_UNPROVEN"],
                    "review_reason": "No applicable coverage found, but " +
                                     completeness.get("reason", "retrieval completeness is unproven")}
        return {"classification": label}

    graph = StateGraph(State)
    stages = (("normalize", normalize_stage), ("validate_provenance", validate_provenance),
              ("retrieve", retrieve), ("inspect_registry", inspect_registry), ("assess", assess),
              ("comparison_eligibility", comparison_eligibility), ("compare_stage", compare_stage),
              ("classify", classify))
    for name, fn in stages:
        graph.add_node(name, tracked(fn))
    graph.add_edge(START, stages[0][0])
    for current, following in zip(stages, stages[1:]):
        graph.add_edge(current[0], following[0])
    graph.add_edge(stages[-1][0], END)
    return graph.compile()
