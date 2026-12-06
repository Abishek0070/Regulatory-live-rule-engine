"""Render all original RIA obligations and persisted CMA evidence without inference."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def escape(value):
    if value is None or value == []:
        return 'Unknown'
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value).replace('|', '\\|').replace('\n', '<br>')


def needed_families(statement):
    lower = statement.lower()
    vocabulary = (
        (('dematerialised',), 'dematerialised note lifecycle'),
        (('ticket size',), 'minimum ticket validation'),
        (('agreement', 'spe'), 'SPE contract arrangements'),
        (('amortisation',), 'amortised-value exception'),
        (('prospectus',), 'prospectus disclosure/access'),
        (('asba form',), 'ASBA form publication/numbering'),
        (('bid revision',), 'bid revision processing'),
        (('hyperlink',), 'ASBA facility link publication'),
        (('pan',), 'PAN and depository verification'),
        (('bid amount',), 'bid amount validation/fund blocking'),
        (('allotment',), 'allotment and fund release'),
        (('bid lot',), 'bid lot validation'),
        (('stock exchange',), 'stock exchange operational control'),
    )
    return [label for terms, label in vocabulary if all(term in lower for term in terms)]


def main():
    lines = ['# Original C1 and SEBI classification matrix', '',
             'Source rows preserve the original obligation IDs and wording. Unknown fields are not inferred. Results below are from persisted live CMA_RESULT files.', '']
    for name, label in (('c1', 'C1 schema 1.0'), ('ria_v3', 'SEBI schema 3.0')):
        path = ROOT / 'data' / 'ria_inputs' / (name + '.json')
        report_path = ROOT / 'docs' / 'verification' / (name + '_cma_result.json')
        source = json.loads(path.read_text(encoding='utf-8'))
        report = json.loads(report_path.read_text(encoding='utf-8'))
        outcomes = {item['obligation_id']: item for item in report['obligations']}
        lines += [f'## {label}', '', f'Input SHA256: `{hashlib.sha256(path.read_bytes()).hexdigest()}`', '',
                  '| ID | Source and clause | Exact original requirement | Domain | Category | Entity | Operation | Action | Material predicates | Thresholds/units | Deadline | Exceptions | Effective date | Required repositories | Normalization | Blockers | Candidate bank evidence | Matched policy | Matched control | Rule evidence | Completeness | Comparison | Classification | Evidence and gaps |',
                  '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |']
        for obligation in source['obligations']:
            item = outcomes[obligation['obligation_id']]
            normalized = item.get('normalized_requirement') or {}
            kind = normalized.get('requirement_type') or obligation.get('requirement_type')
            repos = {'POLICY_REQUIREMENT':'POLICY', 'OPERATIONAL_CONTROL':'CONTROL',
                     'CONTRACTUAL_CONTROL':'CONTROL', 'REPORTING_REQUIREMENT':'POLICY, CONTROL',
                     'DISCLOSURE_REQUIREMENT':'POLICY, CONTROL',
                     'APPLICATION_VALIDATION':'CONTROL, RULE',
                     'EXECUTABLE_RULE':'RULE (unsupported proof)'}.get(kind, 'Unresolved')
            citation = obligation.get('citation') or {}
            candidate = {'needed_concepts': needed_families(obligation['statement']),
                         'retrieved_candidates': [x.get('source_key') for x in
                                                  item.get('retrieved_evidence', [])[:3]]}
            evidence = [{key: x.get(key) for key in ('source_id', 'coverage_id', 'outcome',
                        'required_predicates', 'existing_predicates', 'required_action',
                        'existing_action', 'required_scope', 'existing_scope')}
                        for x in item.get('comparison_evidence', [])]
            gap = [x.get('gap_type') for x in item.get('identified_gaps', [])]
            values = [obligation['obligation_id'], source['document']['regulator'] + ' ' +
                      source['document']['source_url'] + ' ' + str(citation.get('ref') or ''),
                      obligation['statement'], normalized.get('regulatory_domain'),
                      {'requirement_type': kind,
                       'duty_categories': normalized.get('duty_categories') or []},
                      normalized.get('affected_entities'), normalized.get('affected_operations'),
                      normalized.get('required_action'), normalized.get('conditions'),
                      normalized.get('parameters'), obligation.get('deadline') or normalized.get('deadline'),
                      normalized.get('exceptions') or obligation.get('exceptions'),
                      normalized.get('effective_date'), repos,
                      normalized.get('normalization_status') or 'Unavailable',
                      item.get('comparison_blockers'), candidate,
                      [x.get('source_id') for x in item.get('matched_policies', [])],
                      [x.get('source_id') for x in item.get('matched_controls', [])],
                      ([x.get('source_id') for x in item.get('matched_rules', [])] or
                       ('Not required' if kind in ('POLICY_REQUIREMENT', 'OPERATIONAL_CONTROL',
                          'CONTRACTUAL_CONTROL', 'REPORTING_REQUIREMENT',
                          'DISCLOSURE_REQUIREMENT') else 'Not proven')),
                      (item.get('retrieval_completeness') or {}).get('declared_scope'),
                      item.get('comparison_status'), item.get('classification'),
                      {'matched_coverage':evidence,'gaps':gap}]
            lines.append('| ' + ' | '.join(escape(value) for value in values) + ' |')
        lines.append('')
    output = ROOT / 'docs' / 'ORIGINAL_C1_SEBI_CLASSIFICATION_MATRIX.md'
    output.write_text('\n'.join(lines), encoding='utf-8')
    print(output)


if __name__ == '__main__':
    main()
