"""Source-grounded banking terms never choose an outcome or source record."""
from app.coverage import canonicalize, compare
from app.source_projection import project
from scripts.seed_original_ria_coverage import planned_rows


def normalized(statement, *, conditions=None, action_excerpt=None):
    return dict(original_statement=statement, normalization_status='COMPLETE',
                requirement_type='OPERATIONAL_CONTROL', required_action='source action',
                action_excerpt=action_excerpt or statement, conditions=conditions or [],
                duty_categories=['PROCEDURE'], affected_entities=['Stock exchanges'],
                affected_operations=[], regulatory_domain=None, applicability=None)


def test_asba_deadline_projects_source_value_and_finds_real_gap():
    statement = ('Stock exchanges shall ensure the ASBA form is made available on websites '
                 'at least two days before the opening of the public issue.')
    item = project(normalized(statement))
    assert all(excerpt in statement for excerpt in
               item['source_grounded_projection']['evidence'])
    assert item['conditions'][0]['value'] == 2
    assert item['affected_operations'] == ['PUBLISH_ASBA_FORM']
    existing = next(row['representation'] for name, row in planned_rows('BANK-001')
                    if name == 'cma_coverage' and row['source_id'] == 'DEV-ORIG-SEC-ASBA-FORM-CTRL')
    from app.coverage import Coverage
    result = compare(canonicalize(item), Coverage.model_validate(existing),
                     tenant='BANK-001', trust='DEVELOPMENT_TRUSTED')
    assert result.outcome == 'PARTIALLY_COVERED'
    assert result.gaps[0].gap_type == 'THRESHOLD_MISMATCH'


def test_unrelated_or_ambiguous_text_cannot_be_projected():
    statement = 'An ASBA form may appear on a website at a time to be confirmed.'
    item = normalized(statement)
    assert project(item) == item
    item['normalization_status'] = 'AMBIGUOUS'
    assert project(item) == item


def test_prospectus_access_projects_without_obligation_identity():
    source = ('Stock exchanges shall ensure online access to the prospectus for investors.')
    item = project(normalized(source))
    assert item['affected_operations'] == ['PROVIDE_PROSPECTUS_ACCESS']
    assert item['required_action'] == 'PROVIDE_ACCESS'
    assert canonicalize(item).predicates == []


def test_publication_duty_can_correct_model_executable_label_with_trace():
    source = ('Stock exchanges shall ensure investors have online access to the '
              'prospectus of the public issue.')
    value = normalized(source)
    value['requirement_type'] = 'EXECUTABLE_RULE'
    result = project(value)
    assert result['requirement_type'] == 'OPERATIONAL_CONTROL'
    assert result['source_grounded_projection']['original_requirement_type'] == 'EXECUTABLE_RULE'
    assert all(excerpt in source for excerpt in
               result['source_grounded_projection']['evidence'])


def test_spe_contract_keeps_uncovered_ticket_term_visible():
    source = ('The originator shall ensure the agreement with the SPE requires the SPE '
              'to put in place necessary arrangements with the registrar to ensure '
              'compliance with the minimum ticket size requirement.')
    value = normalized(source)
    value['requirement_type'] = 'EXECUTABLE_RULE'
    value['source_evidence'] = {'quote': source}
    result = project(value)
    requirement = canonicalize(result)
    assert requirement.requirement_type == 'CONTRACTUAL_CONTROL'
    assert len(requirement.predicates) == 2
    from app.coverage import Coverage
    existing = next(row['representation'] for name, row in planned_rows('BANK-001')
                    if name == 'cma_coverage' and row['source_id'] ==
                    'DEV-ORIG-SPE-ARRANGEMENTS-CTRL')
    comparison = compare(requirement, Coverage.model_validate(existing),
                         tenant='BANK-001', trust='DEVELOPMENT_TRUSTED')
    assert comparison.outcome == 'PARTIALLY_COVERED'
    assert any(gap.concept == 'spe.arrangements.minimum_ticket_compliance'
               for gap in comparison.gaps)
