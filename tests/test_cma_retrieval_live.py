import os
import unittest
from datetime import date

from psycopg.errors import DivisionByZero

from bank_repository.connection import close_runtime_pool, connect, start_runtime_pool
from bank_repository.models import ClauseKey
from agents.cma_agent.retrieval import (
    LinkedRule, Search, _clause, get_bank_profile, get_banking_systems, get_clause,
    get_linked_rules, search_policies, search_policies_with_rules,
)
from agents.cma_agent.timing import timings
from agents.cma_agent.retrieval_cache import workflow_retrieval_cache
from bank_repository.providers import Embeddings


# Pre-batch lookups kept here as the parity oracle.
def _legacy_context(conn, bank_id, key):
    rows = conn.execute("""
        WITH RECURSIVE parents AS (
            SELECT document_id,version,parent_id FROM bank.clauses
            WHERE (bank_id,document_id,version,id)=(%(bank)s,%(doc)s,%(version)s,%(id)s)
            UNION
            SELECT c.document_id,c.version,c.parent_id FROM bank.clauses c JOIN parents p
            ON (c.document_id,c.version,c.id)=(p.document_id,p.version,p.parent_id)
            WHERE c.bank_id=%(bank)s
        )
        SELECT document_id,version,parent_id AS id FROM parents WHERE parent_id IS NOT NULL
        UNION
        SELECT target_document,target_version,target_clause FROM bank.clause_refs
            WHERE (bank_id,document_id,version,clause_id)=(%(bank)s,%(doc)s,%(version)s,%(id)s)
        UNION
        SELECT document_id,version,id FROM bank.clauses
            WHERE (bank_id,document_id,version,parent_id)=(%(bank)s,%(doc)s,%(version)s,%(id)s)
        ORDER BY 1,2,3
    """,dict(bank=bank_id,doc=key.document_id,version=key.version,id=key.id))
    return [_clause(conn,bank_id,ClauseKey.model_validate(row)) for row in rows]


def _legacy_rules(bank_id, key, as_of):
    with connect() as conn:
        rows = conn.execute("""
            SELECT r.id,r.version,r.system_id,r.effective_from,r.effective_to,r.definition
            FROM bank.rule_clauses l JOIN bank.rules r
              ON (l.bank_id,l.rule_id,l.rule_version)=(r.bank_id,r.id,r.version)
            WHERE (l.bank_id,l.document_id,l.version,l.clause_id)=(%s,%s,%s,%s)
              AND r.effective_from<=%s AND (r.effective_to IS NULL OR r.effective_to>%s)
              AND NOT EXISTS (SELECT FROM bank.rules newer WHERE newer.bank_id=r.bank_id
                  AND newer.id=r.id AND newer.version>r.version AND newer.effective_from<=%s)
            ORDER BY r.id,r.version
        """,(bank_id,key.document_id,key.version,key.id,as_of,as_of,as_of))
        return [LinkedRule.model_validate(row) for row in rows]


@unittest.skipUnless(os.getenv("BANK_RUN_INTEGRATION") == "1", "Requires separately seeded bank project")
class SeparateProjectSmokeTest(unittest.TestCase):
    def setUp(self):
        start_runtime_pool()
        self.addCleanup(close_runtime_pool)

    def test_failed_checkout_rolls_back_and_reuses_connection(self):
        with self.assertRaises(DivisionByZero):
            with connect() as conn:
                pid = conn.info.backend_pid
                conn.execute("SELECT 1 / 0")
        with connect() as conn:
            self.assertEqual(conn.info.backend_pid, pid)
            self.assertEqual(conn.execute("SELECT 1 AS value").fetchone(), {"value": 1})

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

    def test_batched_evidence_matches_individual_lookups(self):
        for as_of in (date(2025, 4, 2), date.today()):
            with self.subTest(as_of=as_of):
                request = Search(bank_id="meridian-demo", query="domestic mobile transfer", as_of=as_of)
                sample = {}
                token = timings.set(sample)
                try:
                    result, rules = search_policies_with_rules(request)
                finally:
                    timings.reset(token)
                self.assertGreater(len(result.matches), 1)
                self.assertEqual(sample["SQL queries"], 4)
                with connect() as conn:
                    for match in result.matches:
                        clause = match.evidence
                        key = ClauseKey(document_id=clause.document_id, version=clause.version, id=clause.id)
                        self.assertEqual(clause, _clause(conn, request.bank_id, key))
                        self.assertEqual(match.context, _legacy_context(conn, request.bank_id, key))
                        self.assertEqual(
                            rules.get((key.document_id, key.version, key.id), []),
                            _legacy_rules(request.bank_id, key, as_of),
                        )

    def test_missing_policy_skips_all_follow_up_queries(self):
        sample = {}
        token = timings.set(sample)
        try:
            result, rules = search_policies_with_rules(Search(bank_id="unknown-bank", query="transfer"))
        finally:
            timings.reset(token)
        self.assertEqual(result.status, "INSUFFICIENT_EVIDENCE")
        self.assertEqual(rules, {})
        self.assertEqual(sample["SQL queries"], 1)

    def test_workflow_cache_parity_overlap_and_key_isolation(self):
        request = Search(bank_id="meridian-demo", query="domestic mobile transfer", as_of=date(2025, 4, 2))
        other_query = request.model_copy(update={"query": "domestic mobile transfer limit"})
        other_date = request.model_copy(update={"as_of": date(2025, 4, 3)})
        other_bank = request.model_copy(update={"bank_id": "unknown-bank"})
        other_limit = request.model_copy(update={"limit": 1})
        cases = [request, request, other_query, other_date, other_bank, other_limit]
        expected = [search_policies_with_rules(case) for case in cases]
        with workflow_retrieval_cache("test") as cache:
            for index, (case, oracle) in enumerate(zip(cases, expected, strict=True)):
                with self.subTest(index=index):
                    sample = {}
                    token = timings.set(sample)
                    try:
                        self.assertEqual(search_policies_with_rules(case), oracle)
                    finally:
                        timings.reset(token)
                    counts = sample["retrieval cache"]
                    if index == 1:
                        self.assertEqual(sample.get("SQL queries", 0), 0)
                        self.assertEqual(counts["embedding hit"], 1)
                        self.assertEqual(counts["search hit"], 1)
                    else:
                        self.assertEqual(counts["search miss"], 1)
                    if index == 2:
                        self.assertGreater(counts["clause hit"], 0)
                    if index == 3:
                        self.assertEqual(counts.get("rules hit", 0), 0)
                    if index == 4:
                        self.assertEqual(counts["embedding miss"], 1)
                        self.assertEqual(sample["SQL queries"], 1)
            provider = Embeddings()
            provider.model += "-different-config"
            sample = {}
            token = timings.set(sample)
            try:
                self.assertEqual(search_policies_with_rules(request, provider), expected[0])
            finally:
                timings.reset(token)
            self.assertEqual(sample["retrieval cache"]["embedding miss"], 1)
            self.assertEqual(sample["retrieval cache"]["search miss"], 1)
        self.assertEqual(cache.stats()["entries"], 0)
