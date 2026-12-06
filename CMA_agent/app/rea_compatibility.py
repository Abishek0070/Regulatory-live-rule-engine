"""Describe REA representability without proposing or transmitting a rule."""
from app.rea_result import Condition


def assess(normalized: dict | None) -> dict:
    kind = (normalized or {}).get('requirement_type')
    common = {'proposal_status': 'NOT_GENERATED', 'human_approval_required': True}
    if kind == 'EXECUTABLE_RULE':
        conditions = normalized.get('conditions') or []
        try:
            if not conditions or normalized.get('condition_logic') not in ('AND', 'OR'):
                raise ValueError('Missing executable condition logic')
            for raw in conditions:
                Condition.model_validate({key: raw.get(key) for key in ('field','operator','value')})
            if normalized.get('required_action') != 'BLOCK':
                raise ValueError('Action outside provisional T06')
        except (ValueError, TypeError):
            return {**common, 'rule_needed': 'YES', 'dsl_status': 'UNSUPPORTED',
                    'reason': 'Normalized executable requirement exceeds the provisional T06 fields, operators, action or logic'}
        return {**common, 'rule_needed': 'YES', 'dsl_status': 'SUPPORTED',
                'reason': 'Conditions and action fit provisional T06; no approved proposal or handoff exists'}
    if kind == 'APPLICATION_VALIDATION':
        return {**common, 'rule_needed': 'UNDETERMINED', 'dsl_status': 'NOT_ASSESSED',
                'reason': 'Validation may need executable enforcement; owner and REA contract review required'}
    return {**common, 'rule_needed': 'NOT_ESTABLISHED', 'dsl_status': 'NOT_APPLICABLE',
            'reason': 'Policy or procedural coverage does not itself establish a need for an executable rule'}
