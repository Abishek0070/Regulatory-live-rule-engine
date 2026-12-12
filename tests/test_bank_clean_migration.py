"""P3: migrations 002-004 on a clean bank database, ordering guards, then a control library added afterwards.

Kept in its own module so that its bank roles, which are cluster-wide, never coexist with those of
test_bank_contract.py. See tests/bank_local.py for the D16 connection override.
"""
import psycopg
import pytest

from tests.bank_local import MIGRATIONS, REGISTRY, SEED, LocalBank, record, requires_bank_cluster

pytestmark = requires_bank_cluster
RAISED = psycopg.errors.RaiseException


def test_clean_database_then_control_library_then_seed():
    bank = LocalBank()
    steps = []
    try:
        m002, m003, m004 = MIGRATIONS
        with pytest.raises(RAISED, match="requires 001"):
            bank.apply(m002)
        steps.append("002 before 001: refused")
        bank.migrate_001()
        steps.append("001 via bank_repository.connection.migrate(): applied")
        for path, message in ((m003, "requires 002"), (m004, "requires 003")):
            with pytest.raises(RAISED, match=message):
                bank.apply(path)
            steps.append(f"{path.name[:3]} out of order: refused")
        for path in MIGRATIONS:
            bank.apply(path)
            with pytest.raises(RAISED, match="already applied"):
                bank.apply(path)
            steps.append(f"{path.name[:3]}: applied; second application refused")
        bank.create_logins("reader", "ingestor", "operator", "controls", "assurance")

        with pytest.raises(RAISED, match="ingest the control library first"):
            bank.apply(SEED)
        steps.append("seed without a bank profile: refused")
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            bank.apply(REGISTRY, login="controls")
        steps.append("registry without the rule versions it names: refused (foreign key)")

        contract = {row["qualified_field"]: row["pg_type"] for row in bank.contract()}
        fields, _, rules = bank.discover()
        assert rules == {}
        assert {name: kind for name, kind in fields.items() if name in contract} == contract
        empty_fields = fields
        steps.append(f"REA bank_context() on the empty bank: {len(contract)} contracted fields, no rules")

        bank.ingest_controls()
        bank.apply(REGISTRY, login="controls")
        bank.apply(SEED)
        with pytest.raises(RAISED, match="already applied"):
            bank.apply(SEED)
        steps.append("control library ingested, registry and seed applied; second seed refused")

        fields, _, rules = bank.discover()
        assert fields == empty_fields and set(rules) == {"rule:mobile-cap:v1", "rule:channel-cap:v1"}
        result = bank.run_cma_live_tests()
        assert result.wasSuccessful(), result.failures + result.errors
        assert (result.testsRun, len(result.skipped)) == (5, 0)
        steps.append("CMA live-retrieval tests: 5 run, 5 passed, 0 skipped")
        with bank.connect() as admin:
            counts = admin.execute("""SELECT (SELECT count(*) FROM bank.rules) AS rules,
                (SELECT count(*) FROM bank_assurance.control_implementations WHERE status = 'PENDING') AS pending,
                (SELECT count(*) FROM bank.payments) AS payments""").fetchone()
        assert counts == {"rules": 9, "pending": 9, "payments": 13}
    finally:
        bank.close()
    record("clean_path.steps", steps)
