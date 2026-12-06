"""Small, source-grounded banking concept vocabulary for local development.

This projects regulatory phrases to reusable internal operation/action codes. It
never chooses a coverage result, source ID, tenant, or obligation ID.
"""
import re


def project(normalized: dict) -> dict:
    source = normalized.get('original_statement') or ''
    grounding = source + '\n' + ((normalized.get('source_evidence') or {}).get('quote') or '')
    lower = ' '.join(source.lower().split())
    if (normalized.get('normalization_status') != 'COMPLETE' or
            normalized.get('requirement_type') not in ('OPERATIONAL_CONTROL', 'EXECUTABLE_RULE') or
            not normalized.get('required_action') or
            not normalized.get('action_excerpt') or
            normalized['action_excerpt'] not in grounding):
        return normalized
    concept = None
    predicate = None
    extra_predicates = []
    domain = 'SECURITIES'
    requirement_type = 'OPERATIONAL_CONTROL'
    if all(part in lower for part in ('asba form', 'made available', 'website',
                                      'before the opening of the public issue')):
        lead = re.search(r'at least\s+(one|two|three|\d+)\s+days?\s+before the opening of the public issue',
                         source, re.IGNORECASE)
        if lead:
            value = {'one': 1, 'two': 2, 'three': 3}.get(lead.group(1).lower())
            value = value if value is not None else int(lead.group(1))
            if not 0 < value <= 30:
                return normalized
            concept = ('PUBLISH_ASBA_FORM', 'PUBLISH')
            predicate = dict(field='asba.form.lead_days', operator='GTE', value=value,
                             unit='days', currency=None, source_excerpt=lead.group(0))
    elif all(part in lower for part in ('stock exchanges', 'online access', 'prospectus')):
        concept = ('PROVIDE_PROSPECTUS_ACCESS', 'PROVIDE_ACCESS')
    elif all(part in lower for part in ('stock exchanges', 'bid revision form', 'print')):
        concept = ('ENABLE_BID_REVISION_PRINT', 'ENABLE_PRINT')
    elif all(part in lower for part in ('hyperlink', 'asba facility', 'website')):
        concept = ('PROVIDE_ASBA_LINK', 'PROVIDE_LINK')
    elif all(part in lower for part in ('agreement with the spe', 'necessary arrangements',
                                      'minimum ticket size requirement')):
        agreement = re.search(r'agreement with the SPE requires the SPE to put in place necessary arrangements',
                              source, re.IGNORECASE)
        ticket = re.search(r'to ensure compliance with the minimum ticket size requirement',
                           source, re.IGNORECASE)
        if agreement and ticket:
            concept = ('MAINTAIN_SPE_AGREEMENT', 'REQUIRE_ARRANGEMENTS')
            domain = 'SECURITISATION'
            requirement_type = 'CONTRACTUAL_CONTROL'
            predicate = dict(field='spe.agreement.requires_arrangements', operator='EQ',
                             value=True, unit=None, currency=None,
                             source_excerpt=agreement.group(0))
            extra_predicates = [dict(field='spe.arrangements.minimum_ticket_compliance',
                                     operator='EQ', value=True, unit=None, currency=None,
                                     source_excerpt=ticket.group(0))]
    if not concept:
        return normalized
    previous = normalized.get('conditions') or []
    if predicate:
        # A contradictory model extraction requires review rather than replacement.
        allowed_operators = ((None, '>=', 'GTE', 'GREATER_THAN_OR_EQUAL')
                             if domain == 'SECURITIES' else (None, 'EQ', 'EQUALS', '='))
        if any(item.get('value') not in (None, predicate['value']) or
               item.get('operator') not in allowed_operators
               for item in previous):
            return normalized
    elif previous:
        return normalized
    output = dict(normalized)
    output['source_grounded_projection'] = {
        'method': 'BANKING_CONCEPT_VOCABULARY_V1',
        'original_domain': normalized.get('regulatory_domain'),
        'original_requirement_type': normalized.get('requirement_type'),
        'original_operations': normalized.get('affected_operations'),
        'original_action': normalized.get('required_action'),
        'original_applicability': normalized.get('applicability'),
        'original_conditions': previous,
        'evidence': ([predicate['source_excerpt']] +
                     [item['source_excerpt'] for item in extra_predicates]
                     if predicate else [normalized['action_excerpt']]),
    }
    output['regulatory_domain'] = domain
    output['requirement_type'] = requirement_type
    output['affected_operations'] = [concept[0]]
    output['required_action'] = concept[1]
    output['conditions'] = ([predicate] + extra_predicates) if predicate else []
    output['condition_logic'] = 'AND'
    if 'stock exchanges' in lower:
        output['affected_entities'] = ['Stock exchanges']
    elif domain == 'SECURITISATION':
        output['affected_entities'] = ['originator']
        # The model's "originator and SPE" phrase names parties, not a scope.
        output['applicability'] = None
    return output
