"""Render evidence and blockers from persisted reports; never infer an outcome."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAMES = ('c1', 'ria_v3', 'c1_sebi_synthetic_v3')


def cell(value):
    if value is None:
        return '—'
    return str(value).replace('|', '\\|').replace('\n', ' ')


def main():
    lines = ['# C1 and SEBI evidence comparison', '',
             'Generated from actual persisted CMA results. The synthetic evaluation input is separate from both original RIA artifacts.',
             'The controlled FULL result selects a fictional dematerialised-note policy; PARTIAL selects an ASBA form control and reports a missing downloadable-form condition; NEW has no applicable coverage under the complete fictional SECURITISATION policy scope; the ambiguous duty remains HUMAN_REVIEW. These are local pipeline proofs, not real-bank compliance findings.',
             'Original C1 and SEBI obligations remain HUMAN_REVIEW where provenance, semantics or bank inventory are insufficient. Retrieval candidates alone do not establish coverage.', '']
    for name in NAMES:
        source = ROOT / 'data' / 'ria_inputs' / f'{name}.json'
        result = ROOT / 'docs' / 'verification' / f'{name}_cma_result.json'
        data = json.loads(result.read_text(encoding='utf-8'))
        title = {'c1': 'Original C1 v1', 'ria_v3': 'Original SEBI v3',
                 'c1_sebi_synthetic_v3': 'Controlled fictional evaluation'}[name]
        lines += [f'## {title}', '', f'- Input SHA256: `{hashlib.sha256(source.read_bytes()).hexdigest()}`',
                  f'- Task: `{data.get("task_id", "see persisted task")}`',
                  f'- Obligations: {len(data["obligations"])}; approval: {data["approval"]["status"]}', '',
                  '| Obligation | Requirement type | Comparison | Classification | Matched policy | Matched control | Coverage evidence | Gap | Blocker | Completeness |',
                  '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |']
        for item in data['obligations']:
            policies = [x.get('source_id') for x in item.get('matched_policies', [])]
            controls = [x.get('source_id') for x in item.get('matched_controls', [])]
            gaps = [str(x.get('gap_type') or x) for x in item.get('identified_gaps', [])]
            blockers = item.get('comparison_blockers', [])
            evidence = [str(x.get('outcome') or '') + ':' + str(x.get('coverage_id') or '')
                        for x in item.get('comparison_evidence', [])]
            completeness = item.get('retrieval_completeness') or {}
            lines.append('| ' + ' | '.join(cell(x) for x in (
                item['obligation_id'], item.get('requirement_type'),
                item.get('comparison_status'), item['classification'],
                ', '.join(policies) or 'none', ', '.join(controls) or 'none',
                ', '.join(evidence) or 'none', ', '.join(gaps) or 'none',
                ', '.join(blockers) or 'none',
                completeness.get('completeness_status', 'unknown'))) + ' |')
        lines += ['', 'The policy/control IDs above are evidence actually selected by CMA. A retrieval candidate alone does not prove coverage.', '']
    lines += ['## Remaining mapping limits', '',
              '- Normalization: C1 had two provider grounding review cases; many original statements lack safe, source-grounded machine conditions or actions. Those cases remain HUMAN_REVIEW.',
              '- Coverage: fictional policy/control records are not authoritative bank evidence for the original RIA artifacts. No match is inferred solely from semantic search.',
              '- Executable proof: rule-like C1/SEBI duties cannot be claimed covered without an applicable supported rule and the provisional DSL representation cannot express every requirement.',
              '- Completeness: the new COMPLETE manifests cover only the fictional development dataset and declared domain/source types. They do not prove the complete real-bank repository or an executable-rule inventory, so originals cannot be declared NEW.', '']
    output = ROOT / 'docs' / 'C1_SEBI_COMPARISON_REPORT.md'
    output.write_text('\n'.join(lines), encoding='utf-8')
    print(output)


if __name__ == '__main__':
    main()
