"""CMA-only structured semantics; independent of the REA executable DSL."""
from datetime import date
from decimal import Decimal, InvalidOperation
import re
from typing import Any, Literal
from pydantic import BaseModel, Field, model_validator

Operator = Literal['EQ','NE','GT','GTE','LT','LTE','IN','NOT_IN','PRESENT','ABSENT','MULTIPLE_OF']
SourceType = Literal['POLICY','CONTROL','RULE']


class Predicate(BaseModel):
    concept: str = Field(min_length=1)
    operator: Operator
    value: Any = None
    unit: str | None = None
    currency: str | None = None


class Requirement(BaseModel):
    requirement_type: str
    regulatory_domain: str | None = None
    entities: list[str] = Field(default_factory=list)
    operations: list[str] = Field(default_factory=list)
    predicates: list[Predicate] = Field(default_factory=list)
    condition_logic: Literal['AND'] = 'AND'
    action: str | None = None
    scope: str | None = None
    exceptions: list[str] = Field(default_factory=list)
    effective_on: date | None = None
    threshold_policy: Literal['EXACT','AT_LEAST_AS_STRICT'] = 'EXACT'


class Coverage(Requirement):
    coverage_id: str
    tenant_id: str
    source_type: SourceType
    source_id: str
    source_version: str
    verification_state: Literal['VERIFIED','DEVELOPMENT_TRUSTED']
    development_fixture: bool = False
    synthetic: bool | None = None
    environment: str | None = None
    dataset_id: str | None = None
    dataset_version: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None

    @model_validator(mode='after')
    def fixture_trust(self):
        if (self.verification_state == 'DEVELOPMENT_TRUSTED') != self.development_fixture:
            raise ValueError('Development trust and fixture marking must agree')
        return self


class Gap(BaseModel):
    gap_type: str
    concept: str | None = None
    required: Any = None
    existing: Any = None


class Comparison(BaseModel):
    outcome: Literal['COVERED','PARTIALLY_COVERED','NOT_COVERED','INDETERMINATE','UNSUPPORTED']
    coverage_id: str | None = None
    gaps: list[Gap] = Field(default_factory=list)


class RetrievalCompleteness(BaseModel):
    declared_scope: str | None = None
    regulatory_domain: str | None = None
    repositories_required: list[str]
    repositories_checked: list[str]
    source_types_required: list[str]
    source_types_checked: list[str]
    index_status: Literal['CURRENT','UNVERIFIED','STALE']
    semantic_search_status: Literal['COMPLETE','PARTIAL','UNAVAILABLE']
    structured_search_status: Literal['COMPLETE','UNAVAILABLE']
    structured_inventory_status: Literal['COMPLETE','INCOMPLETE']
    candidate_count: int = Field(ge=0)
    structured_candidate_count: int = Field(ge=0)
    search_errors: list[str]
    completeness_status: Literal['SUFFICIENT','PARTIAL','INSUFFICIENT','UNAVAILABLE']
    reason: str

    @model_validator(mode='after')
    def sufficient_only_with_proof(self):
        if self.completeness_status == 'SUFFICIENT' and (
            self.index_status != 'CURRENT' or self.search_errors or
            self.semantic_search_status != 'COMPLETE' or
            self.structured_search_status != 'COMPLETE' or
            self.structured_inventory_status != 'COMPLETE' or
            not set(self.repositories_required).issubset(self.repositories_checked) or
            not set(self.source_types_required).issubset(self.source_types_checked)):
            raise ValueError('Search completeness has no sufficient proof')
        return self


def classify_results(comparisons: list[Comparison], completeness: RetrievalCompleteness,
                     *, eligible: bool) -> str:
    if not eligible:
        return 'HUMAN_REVIEW'
    if any(item.outcome == 'COVERED' for item in comparisons):
        return 'FULL'
    if any(item.outcome == 'PARTIALLY_COVERED' for item in comparisons):
        return 'PARTIAL'
    if any(item.outcome in ('INDETERMINATE','UNSUPPORTED') for item in comparisons):
        return 'HUMAN_REVIEW'
    return 'NEW' if completeness.completeness_status == 'SUFFICIENT' else 'HUMAN_REVIEW'


def canonicalize(normalized: dict) -> Requirement:
    """Reject ambiguous LLM interpretations; never fill missing semantics from prose."""
    if normalized.get('normalization_status') != 'COMPLETE':
        raise ValueError('UNSUPPORTED_NORMALIZATION')
    conditions = normalized.get('conditions') or []
    logic = normalized.get('condition_logic') or ('AND' if len(conditions) <= 1 else None)
    if logic != 'AND':
        raise ValueError('UNSUPPORTED_NORMALIZATION')
    if not conditions:
        procedural_types = {'POLICY_REQUIREMENT','OPERATIONAL_CONTROL',
                            'CONTRACTUAL_CONTROL','REPORTING_REQUIREMENT',
                            'DISCLOSURE_REQUIREMENT'}
        categories = set(normalized.get('duty_categories') or [])
        safe_categories = {'PROCEDURE','DISCLOSURE','REPORTING','MONITORING',
                           'ESCALATION','VERIFICATION','CONSENT','APPROVAL'}
        unsafe_without_terms = {'THRESHOLD','CONDITIONAL','DEADLINE','RETENTION',
                                'ELIGIBILITY'}
        action = normalized.get('required_action')
        excerpt = normalized.get('action_excerpt')
        statement = normalized.get('original_statement') or ''
        if (normalized.get('requirement_type') not in procedural_types or
                not categories.intersection(safe_categories) or
                categories.intersection(unsafe_without_terms) or
                re.search(r'\b\d+(?:\.\d+)?\b', statement) or
                not action or not excerpt or excerpt not in statement):
            raise ValueError('UNSUPPORTED_NORMALIZATION')
    aliases = {'=':'EQ','==':'EQ','!=':'NE','>':'GT','>=':'GTE','<':'LT','<=':'LTE',
               'EQUALS':'EQ','NOT_EQUALS':'NE',
               'GREATER_THAN':'GT','GREATER_THAN_OR_EQUAL':'GTE',
               'LESS_THAN':'LT','LESS_THAN_OR_EQUAL':'LTE'}
    if any(item.get('operator') in ('EQ','EQUALS','=') and
           'multiple' in (item.get('source_excerpt') or '').lower() for item in conditions):
        raise ValueError('UNSUPPORTED_NORMALIZATION')
    predicates = [Predicate.model_validate({
        'concept': item.get('field'), 'operator': aliases.get(item.get('operator'), item.get('operator')),
        'value': item.get('value'), 'unit': item.get('unit'),
        'currency': item.get('currency')}) for item in conditions]
    return Requirement(requirement_type=normalized['requirement_type'],
        regulatory_domain=normalized.get('regulatory_domain'),
        entities=normalized.get('affected_entities') or [],
        operations=normalized.get('affected_operations') or [],
        predicates=predicates, action=normalized.get('required_action'),
        scope=normalized.get('applicability'),
        exceptions=normalized.get('exceptions') or [],
        effective_on=normalized.get('effective_date'))


def _predicate_gap(required: Predicate, existing: Predicate,
                   threshold_policy: Literal['EXACT','AT_LEAST_AS_STRICT'] = 'EXACT') -> Gap | None:
    if required.currency != existing.currency:
        return Gap(gap_type='CURRENCY_MISMATCH', concept=required.concept,
                   required=required.currency, existing=existing.currency)
    if required.unit != existing.unit:
        return Gap(gap_type='UNIT_MISMATCH', concept=required.concept,
                   required=required.unit, existing=existing.unit)
    if required.operator == existing.operator and required.value == existing.value:
        return None
    # A different threshold changes the governed set. Without an explicit
    # direction-of-obligation model, no monotonic implication is assumed.
    if required.operator == existing.operator and required.operator in ('GT','GTE','LT','LTE'):
        try:
            target, actual = Decimal(str(required.value)), Decimal(str(existing.value))
        except InvalidOperation:
            return Gap(gap_type='VALUE_MISMATCH', concept=required.concept,
                       required=required.value, existing=existing.value)
        if threshold_policy == 'AT_LEAST_AS_STRICT':
            if required.operator in ('LT','LTE') and actual <= target:
                return None
            if required.operator in ('GT','GTE') and actual >= target:
                return None
        return Gap(gap_type='THRESHOLD_MISMATCH', concept=required.concept,
                   required=required.value, existing=existing.value)
    return Gap(gap_type='OPERATOR_MISMATCH' if required.operator != existing.operator else 'VALUE_MISMATCH',
               concept=required.concept,
               required=required.model_dump(), existing=existing.model_dump())


def compare(required: Requirement, existing: Coverage, *, tenant: str,
            trust: Literal['AUTHORITATIVE_VERIFIED','DEVELOPMENT_TRUSTED']) -> Comparison:
    if existing.tenant_id != tenant or (trust == 'AUTHORITATIVE_VERIFIED' and
            existing.verification_state != 'VERIFIED') or (trust == 'DEVELOPMENT_TRUSTED' and
            existing.verification_state != 'DEVELOPMENT_TRUSTED'):
        return Comparison(outcome='INDETERMINATE')
    if existing.requirement_type != required.requirement_type:
        return Comparison(outcome='NOT_COVERED')
    if required.regulatory_domain and existing.regulatory_domain != required.regulatory_domain:
        return Comparison(outcome='NOT_COVERED')
    # A same-domain record is not partial coverage unless it governs at least
    # one material operation or condition of the requested behavior.
    shared_condition = bool({p.concept for p in required.predicates}.intersection(
        p.concept for p in existing.predicates))
    grounded_procedure = (not required.predicates and
        bool(set(required.operations).intersection(existing.operations)) and
        bool(required.action and required.action == existing.action))
    if not (shared_condition or grounded_procedure):
        return Comparison(outcome='NOT_COVERED')
    if required.effective_on and ((existing.effective_from and required.effective_on < existing.effective_from) or
            (existing.effective_to and required.effective_on >= existing.effective_to)):
        return Comparison(outcome='NOT_COVERED')
    gaps: list[Gap] = []
    for label, needed, covered in (('ENTITY_MISMATCH',required.entities,existing.entities),
                                   ('OPERATION_MISMATCH',required.operations,existing.operations),
                                   ('EXCEPTION_MISSING',required.exceptions,existing.exceptions)):
        if not set(needed).issubset(covered):
            gaps.append(Gap(gap_type=label,required=needed,existing=covered))
    for label, needed, covered in (('SCOPE_MISMATCH',required.scope,existing.scope),
                                   ('ACTION_MISMATCH',required.action,existing.action)):
        if needed != covered:
            gaps.append(Gap(gap_type=label,required=needed,existing=covered))
    for predicate in required.predicates:
        matches = [p for p in existing.predicates if p.concept == predicate.concept]
        if len(matches) != 1:
            gaps.append(Gap(gap_type='MISSING_CONDITION',concept=predicate.concept,
                            required=predicate.model_dump()))
        else:
            gap = _predicate_gap(predicate,matches[0],required.threshold_policy)
            if gap:
                gaps.append(gap)
    return Comparison(outcome='PARTIALLY_COVERED' if gaps else 'COVERED',
                      coverage_id=existing.coverage_id,gaps=gaps)
