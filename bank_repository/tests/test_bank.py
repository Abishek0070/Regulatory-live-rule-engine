import json
import unittest
from pathlib import Path

from bank_repository.connection import verify_dsn
from bank_repository.generation import generate
from bank_repository.models import Dataset, Predicate
from bank_repository.ingestion import clause_text, content_hash


class BankRepositoryTests(unittest.TestCase):
    demo = Path(__file__).parents[1] / "demo.json"

    def test_fixture_determinism_and_relationships(self):
        first = generate(self.demo)
        self.assertEqual(first.model_dump_json(), generate(self.demo).model_dump_json())
        self.assertEqual(len({scenario.expected for scenario in first.scenarios}), 6)
        data = json.loads(first.model_dump_json())
        data["rules"][0]["clauses"][0]["id"] = "missing"
        with self.assertRaises(ValueError):
            Dataset.model_validate(data)

    def test_guard_fails_closed(self):
        project = "a" * 20
        dsn = f"postgresql://reader:dummy@db.{project}.supabase.co:5432/postgres?sslmode=verify-full&sslrootcert=ca.crt"
        verify_dsn(dsn, project)
        for invalid in (dsn+"&hostaddr=127.0.0.1",dsn.replace("verify-full","require"),dsn.replace(project,"b"*20)):
            with self.assertRaises(ValueError):
                verify_dsn(invalid,project)
        with self.assertRaises(ValueError):
            verify_dsn(dsn,"wwhtxquhlxytezigomgd")

    def test_rule_evaluation_and_chunk_context(self):
        predicate = Predicate(field="hours",op="lte",value=4)
        self.assertIsNone(predicate.evaluate({}))
        self.assertTrue(predicate.evaluate({"hours":4}))
        self.assertFalse(predicate.evaluate({"hours":5}))
        clause = generate(self.demo).documents[1].clauses[1]
        text = clause_text(clause)
        self.assertIn(clause.exceptions[0],text)
        self.assertEqual(content_hash(text),content_hash(clause_text(clause)))
