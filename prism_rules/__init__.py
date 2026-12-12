"""Shared reference implementation of genuine REA PrismDsl rules (P2).

- `contract`: reads REA candidates with REA's own validator, schema, serializer and hash.
- `evaluator`: an independent evaluator that reproduces REA's results for validated rules.
- `analysis`: exact satisfiability, implication, equivalence and overlap for nested AND/OR,
  returning ANALYSIS_LIMIT when it can't decide.

ARA uses this as its reference. The two Demo Bank engines must keep their own, separately
written evaluators (P6), so one shared bug can't make both look correct.
Semantics: docs/prism-rule-semantics.md.
"""
