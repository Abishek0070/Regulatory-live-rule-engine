# PrismDsl rule semantics (`prism_rules`, P2)

`prism_rules` is ARA's reference implementation of the rules REA genuinely publishes: PrismDsl
1.0 JSON. It changes nothing in REA. REA's checked-in code defines the contract, and the tests
compare this implementation against it.

| Module | Purpose |
|---|---|
| `prism_rules.contract` | Reads candidates with REA's own `DslValidator`, `PrismDsl` model, `PrismDslSerializer`, `TYPES` and `digest` (imported read-only) |
| `prism_rules.evaluator` | An independent evaluator that reproduces REA's results for every rule REA's validator accepts |
| `prism_rules.analysis` | Exact satisfiability, implication, equivalence and overlap for nested AND/OR, or an explicit `ANALYSIS_LIMIT` |

The two Demo Bank engines (P6) must not import `prism_rules.evaluator`. They keep separately
written evaluators, so one shared bug can't make both look correct. `prism_rules` is the
reference they are compared against.

## 1. Reading a candidate

- `load_candidate(raw, fields)` runs REA's validator with REA's default operator and action
  registries. `fields` is REA's catalogue, `{"table.column": postgres_data_type}`, and is mapped
  to field types through REA's `TYPES`, exactly as `engineer()` does. Whatever REA's validator
  rejects is rejected here, with REA's error codes.
- The document must already be in REA's published form: `PrismDsl.model_validate(raw).model_dump(mode="json")`,
  the form `engineer()` emits. A document that omits defaults is refused (`NOT_REA_NORMAL_FORM`),
  because its hash would not match REA's.
- Nothing is rewritten. Rule ID, version, classification, parent, metadata (name, description,
  effective date, severity, priority), nested conditions, action order and action parameters are
  kept byte for byte. `status` stays `DRAFT`, and `configuration.enabled` stays as REA wrote it.
  REA's own draft step forces `false`.
- Evaluating a candidate is a test. It reads neither `status` nor `enabled` and grants no
  deployment authorization. Authorization, activation time, operation scope and action meaning
  belong to the separate signed release record (review decision 1).

### Two checksums, never interchangeable

| Checksum | Computed over | Where REA records it |
|---|---|---|
| **Candidate hash** | `sha256(canonical(document))` for one PrismDsl document, where `canonical` is REA's `json.dumps(sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)` | `rea_candidates.sha256`; `ara_handoff.json` → `candidates[].sha256` |
| **Artifact checksum** | sha256 of a stored file's bytes. `rule_dsl.json` is the canonical JSON of a *list* of documents; `rules.dsl` is text | `ara_handoff.json` → `evidence[name].sha256` |

`read_rule_dsl_artifact` checks the artifact checksum and REA's exact byte encoding, then loads
each document and computes its own candidate hash. `verify_rules_dsl_artifact` checks that
`rules.dsl` is REA's serialisation of the same candidates, joined in the same order.

## 2. Evaluation semantics (identical to REA's `PrismEvaluator`)

A record is a flat mapping keyed by qualified field name (`payments.amount_inr`).

| Situation | Result of one condition |
|---|---|
| Field absent, or `None` | false |
| `IN` | true if `EQ` holds for any list element |
| Types differ, and they are not both real numbers | false (`"100"` vs 100; `True` vs 1; 1 vs `True`) |
| `bool` | never a number |
| Either side is a `Decimal` | both compared as Decimals; a float converts through its shortest repr (`0.1` → `Decimal("0.1")`); a non-finite value gives false |
| `int` and `float`, no Decimal | Python's exact comparison (`0.1 + 0.2 == 0.3` is false) |
| Float `NaN` | false; float `inf` compares as a float |
| A comparison raising `TypeError` or `ValueError` | false |

- **Groups:** `AND` is all children, `OR` is any child. Every leaf is evaluated, and the leaf map
  `condition[i]` (depth-first) matches REA's.
- **Actions:** on MATCH, every action is returned in the rule's order with a deep copy of its
  parameters. On NO_MATCH, the list is empty.
- **One deliberate difference:** for an operator or logical operator outside the grammar, REA's
  evaluator quietly returns false. `prism_rules` raises `UnsupportedRule`. REA's validator rejects
  such rules anyway, so no validated rule is affected.

### Missing input (REA behaviour, reproduced exactly; not bank policy)

A missing or null field makes its condition false. An `AND` that reads it is therefore NO_MATCH,
and an `OR` can still MATCH through another branch. A violation-trigger rule does not fire when
its input is missing. `absent_fields()` reports which referenced fields are absent; it decides
nothing. Under the approved D2, the enforcement layer will hold a live operation whose required
input is missing, and will count incomplete shadow samples separately. That is implemented with
the enforcement layer, not here.

### Priority (D15 open)

`metadata.priority` is preserved and exposed as `Candidate.priority`. Nothing here orders,
merges or ranks rules by it. The REA owner confirmed (2026-12-12) that REA itself implements no
precedence for priority either, so there is no upstream meaning to follow. D15 stays open until
one is decided.

## 3. Logical analysis

For each field, the constants used on it in the predicates under analysis split the domain into
cells: each constant, the open intervals between consecutive constants, one text value equal to
no constant, and a MISSING cell. Every input in a cell gives the same result for every condition
on that field, so evaluating one representative per combination of cells decides the property
exactly. Witnesses are concrete records; the tests replay every one through REA's evaluator.

| Postgres type | Domain analysed | Exact for |
|---|---|---|
| integer, bigint, smallint | Python `int` | integer inputs |
| numeric | `Decimal` (psycopg's type). With `scales={field: s}`, multiples of 10⁻ˢ | Decimal inputs. With a scale: exact for that column scale (use 2 for INR). Without one: exact over unbounded decimals. Proofs that something always holds stay valid for every scale, but a witness may carry more decimal places than the column stores |
| double precision, real | IEEE-754 doubles, including infinities | float inputs; empty intervals between adjacent doubles are detected |
| text, character varying | `str` | string inputs |
| boolean | `True`, `False` | bool inputs |
| MISSING cell | absent, `None`, NaN or another non-finite Decimal, or a value of an unrelated type | omitted for fields named in `required`, which asserts that the data contract guarantees them |

**Constants:** for numeric columns, a float constant is read as REA reads it against a Decimal
input: `Decimal(str(c))`. For double columns, it is read as its exact binary value.

**Not covered:** a number in a different representation from the column's, such as a float
reaching an integer or numeric field. That is a data-contract matter.

### Results

- `HOLDS` and `FAILS` are both proved. `FAILS` carries a reason and, where one exists, a witness:
  `UNSATISFIABLE`, `DISJOINT`, `COUNTEREXAMPLE`, `PREDICATES_DIFFER` or `ACTIONS_DIFFER`.
- `ANALYSIS_LIMIT` is inconclusive and never a pass. Its reasons:
  - `CELL_LIMIT`: more combinations than `limit` (default 200,000); the detail gives the needed count;
  - `UNKNOWN_FIELD`;
  - `UNSUPPORTED_FIELD_TYPE` (for example `date`);
  - `OPERATOR_FOR_TYPE` (ordering on text or boolean);
  - `UNSUPPORTED_CONSTRUCT`;
  - `CONSTANT_TYPE`;
  - `UNSUPPORTED_SCALE`;
  - `NUMERIC_RANGE`;
  - `NUMERIC_PRECISION`.
- `rules_equivalent` needs an equivalent predicate *and* identical ordered actions with identical
  parameters. Predicates that match the same records with different actions fail with `ACTIONS_DIFFER`.

## 4. Relation to the legacy ARA DSL (`rule_dsl.py`, `prism-dsl-1`)

The legacy module stays in place for the P1 ARA suite. Parity is tested where the languages overlap.

| Common semantics (parity-tested) | Legacy only | REA only |
|---|---|---|
| AND conjunctions | `!=`, `NOT IN` | `OR`, nested groups (depth ≤ 8) |
| `==`/`EQ`, `>`/`GT`, `>=`/`GTE`, `<`/`LT`, `<=`/`LTE` on numbers | `IN` only against a governed `@reference` | inline `IN` lists |
| `==`/`EQ` on strings and booleans | single action `BLOCK`, `HOLD`, `FLAG` or `ALLOW` | ordered action lists: `BLOCK`, `ALERT` and `GENERATE_ALERT` with a severity parameter |
| `IN` with the same values | `SEVERITY LOW/MEDIUM/HIGH`, `TRACE circular §clause`, `OBLIGATION` line | metadata (priority, effective date, free-text severity), classification, parent rule, DRAFT, enabled, structured traceability |
| `BLOCK` on a match | nested-object field lookup; ordering on strings | flat `table.column` fields |
| typed inputs with every field present | a missing or null field raises | a missing or null field makes the condition false |
| number analysis over the reals (legacy Decimal; REA numeric without a scale) | `check_transaction` type gate (int and float only) | `Decimal` inputs |
