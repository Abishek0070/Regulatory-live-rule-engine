"""Fictional original-input source inventory is stable and fully linked."""
from collections import Counter

from scripts.seed_original_ria_coverage import CONCEPTS, DATASET_ID, VERSION, planned_rows


def test_dataset_has_reusable_linked_sources_and_provenance():
    rows = list(planned_rows('BANK-001'))
    assert rows == list(planned_rows('BANK-001'))
    counts = Counter(name for name, _ in rows)
    assert len(CONCEPTS) == 6
    assert counts['policies'] == counts['controls'] == 7
    assert counts['cma_coverage'] == 14
    policy_ids = {(r['policy_id'], r['policy_version']) for n, r in rows
                  if n == 'policy_versions'}
    control_ids = {(r['control_id'], str(r['version'])) for n, r in rows
                   if n == 'controls'}
    for name, row in rows:
        assert row['tenant_id'] == 'BANK-001'
        assert row['synthetic'] is True and row['environment'] == 'DEVELOPMENT'
        assert row['dataset_id'] == DATASET_ID and row['dataset_version'] == VERSION
        if name == 'cma_coverage':
            identity = (row['source_id'], row['source_version'])
            assert identity in (policy_ids if row['source_type'] == 'POLICY' else control_ids)
            assert row['representation']['verification_state'] == 'DEVELOPMENT_TRUSTED'


def test_dataset_has_no_bid_revision_print_coverage():
    rows = [r['representation'] for n, r in planned_rows('BANK-001')
            if n == 'cma_coverage']
    assert all('ENABLE_BID_REVISION_PRINT' not in r['operations'] for r in rows)
