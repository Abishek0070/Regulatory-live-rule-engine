import os
import unittest
from datetime import date

from bank_repository.connection import connect
from bank_repository.models import ClauseKey
from agents.cma_agent.retrieval import Search, get_bank_profile, get_banking_systems, get_clause, get_linked_rules, search_policies


@unittest.skipUnless(os.getenv("BANK_RUN_INTEGRATION") == "1", "Requires separately seeded bank project")
class SeparateProjectSmokeTest(unittest.TestCase):
    def test_reader_search_and_permissions(self):
        bank = "meridian-demo"
        self.assertIsNotNone(get_bank_profile(bank))
        self.assertTrue({"gateway", "disputes", "screen"} <= {s.id for s in get_banking_systems(bank)})
        key = ClauseKey(document_id="TRANSFER", version=2, id="limits")
        self.assertIn("Branch transfers", get_clause(bank, key).exceptions[0])
        self.assertEqual(get_linked_rules(bank, key, date(2025, 4, 2))[0].id, "mobile-cap")
        result = search_policies(Search(bank_id=bank, query="domestic mobile transfer",
                                        as_of=date(2025, 4, 2), system_id="gateway"))
        self.assertEqual(result.status, "FOUND")
        self.assertTrue(any(match.evidence.version == 2 for match in result.matches))
        self.assertFalse(any(match.evidence.document_id == "TRANSFER" and match.evidence.version == 1
                             for match in result.matches))
        missing = search_policies(Search(bank_id="unknown-bank", query="transfer"))
        self.assertEqual(missing.status, "INSUFFICIENT_EVIDENCE")
        with connect() as conn:
            row = conn.execute("""
                SELECT has_schema_privilege(current_user,'bank_evaluation','USAGE') AS evaluation,
                       has_table_privilege(current_user,'bank.rules','INSERT') AS write
            """).fetchone()
            self.assertEqual(row, {"evaluation": False, "write": False})
