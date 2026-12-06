"""Check the fictional dataset before any administrator connection is opened."""
from collections import Counter

from scripts.seed_multidomain_knowledge import DOMAINS, planned_rows


def test_dataset_has_ten_scoped_domains_and_linked_coverage():
    rows = list(planned_rows('BANK-001'))
    counts = Counter(name for name, _ in rows)
    assert len(DOMAINS) == 10
    assert counts['policies'] == counts['policy_versions'] == 50
    assert counts['controls'] == 50 and counts['cma_coverage'] == 100
    assert all(row['tenant_id'] == 'BANK-001' for _, row in rows)
    policies = {(r['policy_id'], r['policy_version']) for n, r in rows if n == 'policy_versions'}
    controls = {(r['control_id'], str(r['version'])) for n, r in rows if n == 'controls'}
    for name, row in rows:
        if name != 'cma_coverage':
            continue
        key = (row['source_id'], row['source_version'])
        assert key in (policies if row['source_type'] == 'POLICY' else controls)
        assert row['representation']['development_fixture'] is True
        assert row['representation']['verification_state'] == 'DEVELOPMENT_TRUSTED'


def test_dataset_ids_and_contents_are_stable():
    assert list(planned_rows('BANK-001')) == list(planned_rows('BANK-001'))
