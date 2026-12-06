"""Offline checks for the fictional, tenant-scoped C1/SEBI concept inventory."""
import json
from collections import Counter
from pathlib import Path

from scripts.seed_c1_sebi_development_knowledge import CONCEPTS, DATASET_ID, planned_rows


def test_reusable_synthetic_sources_have_complete_links_and_stable_ids():
    rows = list(planned_rows('BANK-001'))
    assert rows == list(planned_rows('BANK-001'))
    assert len(CONCEPTS) == 18
    assert Counter(name for name, _ in rows)['cma_coverage'] == 36
    policies = {(row['policy_id'], row['policy_version']) for name, row in rows
                if name == 'policy_versions'}
    controls = {(row['control_id'], str(row['version'])) for name, row in rows
                if name == 'controls'}
    for name, row in rows:
        assert row['tenant_id'] == 'BANK-001'
        assert row['synthetic'] is True
        assert row['environment'] == 'DEVELOPMENT'
        assert row['dataset_id'] == DATASET_ID
        if name == 'cma_coverage':
            key = (row['source_id'], row['source_version'])
            assert key in (policies if row['source_type'] == 'POLICY' else controls)
            assert row['representation']['verification_state'] == 'DEVELOPMENT_TRUSTED'


def test_controlled_input_is_separate_from_original_ria_artifacts():
    root = Path(__file__).resolve().parents[1] / 'data' / 'ria_inputs'
    fixture = json.loads((root / 'c1_sebi_synthetic_v3.json').read_text(encoding='utf-8'))
    assert fixture['document']['development_scope']['dataset_id'] == DATASET_ID
    assert fixture['document']['regulator'] == 'Fictional Development Authority'
    assert len(fixture['obligations']) == 4
    assert all(item['obligation_id'].startswith('DEV-C1-SEBI-') for item in fixture['obligations'])
