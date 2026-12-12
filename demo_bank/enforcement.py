"""Central Regulatory Enforcement Layer (CREL) of the Demo Bank (ported from the backup, P6).

ARA approves, signs and monitors; the bank enforces on its own. Every regulated operation passes
through decide(operation, record, key), which never contacts ARA:

1. Version. From the verified signed package and the bank's clock: PREVIOUS before the effective
   time; CANDIDATE from the effective time when activation is authorized; HOLD otherwise (a
   suspended or cancelled release at its deadline, no authorization at the deadline, contact with ARA
   lost beyond the approved offline grace, or an engine that cannot run the required rules).
   Obsolete rules are never restored after the effective time.
2. Routing. The operation's ID routes it to engine-v1 or engine-v2 by the authorized percentage.
   Routing never selects the rule version: both engines switch together at the effective time.
3. Scope. Each rule runs only at the operation the signed binding bounds it to. An operation outside
   the binding keeps the bank's established rules; HOLD never crosses into it.
4. Input (D2). Every field the enforced rule set reads must be present and valid under the deployed
   field contract, or the operation is HELD (INCOMPLETE_INPUT) without evaluating rules. The candidate
   (shadow) sample is evaluated only when complete; otherwise it is counted as shadow_incomplete and
   the qualifying evidence window restarts, so readiness needs a fresh window after the correction.
5. Actions (revised D14). Every rule of the set is evaluated on one snapshot; outcome HOLD > BLOCK >
   ALERT > ALLOW; every alert of every matching rule is reported, in a recording order of (rule ID,
   version, action index). REA's priority is carried, never interpreted (D15 open). ALERT authorizes
   nothing: the bank's own checks still run afterwards.
6. Shadow. The other rule set is evaluated on the same engine and checked against ARA's reference
   evaluator (prism_rules); it only updates counters: no alert, block, posting or message.

A package is installed only after verify(): ARA's pinned Ed25519 key, schema 4, tenant, this
instance, lease, generation order, the approved operation scope, every candidate's hash against the
signed binding, the governed meaning of every action the bank must execute, and the deployed field
contract. Its previous rules must equal the rules the bank enforces now (its baseline, or the rules of
the last release that went LIVE); otherwise the package is refused (BaselineMismatch) and, from its
effective time, the operations it covers are held. Before the bank's first deployment an operator may
explicitly adopt the verified package's previous rules (adopt()).

Durable authorization and the command lease, clock integrity, retirement and reporting are as in the
backup: the signed package's 60-second lease plus its approved offline grace bound offline enforcement,
a restart can neither reset nor extend them, and a clock that moves backwards holds operations.

P6 follow-up (package schema 5):
- Cancellation is separate from the obligation deadline. A cancelled release's signed package lists each
  obligation, its deadline and ARA's exact analysis of whether the previous rules satisfy it. The bank keeps
  these obligations. From a deadline, the operation is held (RELEASE level) unless ARA's analysis says the
  previous rules satisfy it and those are still the rules the bank enforces, or a verified replacement (a
  package of another release that binds a rule to the obligation) is enforcing its candidate rules. Every
  decision records the signed evidence it used.
- Established rules are bound to signed evidence: the LIVE package (release and activation) that put them in
  force, or the package whose previous rules an operator adopted. A restart re-verifies that binding; stored
  rules that differ from their evidence hold the instance until a fresh verified package arrives.
- Each report carries the in-force rule-set hash per operation. ARA records it at LIVE, separately from the
  governance decision that marks a control IMPLEMENTED.
- Only a refusal signed by ARA (pinned key, this tenant, the installed release and this instance's
  principal) ends the offline grace: authorization ends at the refusal's time. It is stored, re-verified on
  restart and cleared only by a package ARA issued after it. An unsigned or unverifiable 4xx answer is
  treated like an outage, so the signed grace still bounds it.
- The release-level HOLD scope is the package's declared binding.hold_scope: every operation in the approved
  operation scope, with no narrower predicate (D6). Only payment.release has an active enforcement point
  here; loans and SLA monitors have database support only (ENFORCEMENT_POINTS).

Enrollment and lost state (P6 follow-up, bank migration 006). The bank's append-only, hash-linked enforcement
journal (service.py) records the explicit first-time enrollment and every outstanding refusal and obligation.
Given that journal (journal=...):
- An instance that is not enrolled holds every operation until it enrolls explicitly. With a pinned ARA key,
  enrollment applies ARA's fresh signed record of the instance (empty for a new one), so even an instance whose
  every local record was lost cannot start as a fresh installation that forgot what ARA knows.
- A journal that fails its hash-link verification holds every operation and stops all writes until an
  administrator restores it (the bank cannot repair it).
- An enrolled instance whose state row is missing, or whose stored state does not hold every outstanding refusal
  and obligation the journal lists, is in RECOVERY: every operation is held
  (INSTANCE level) and no package is installed. A restart keeps the recovery (it is in the journal); a stored or
  stale package does not end it. Only ARA's signed instance record that answers this recovery's nonce, issued
  after it began, ends it: its in-force rules, outstanding refusals (held, RELEASE level, until ARA issues a
  package after them) and outstanding obligations (with fresh packages of their cancelled releases) are applied,
  and the journal records how each outstanding entry was accounted for.
"""
import base64
import binascii
import copy
from decimal import Decimal
import hashlib
import json
import math
import re
import secrets
import threading
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from prism_rules.evaluator import evaluate as reference_evaluate
from .engines import EngineUnavailable, UnsupportedRule, rule_of

SCHEMA = 5
RECORD_SCHEMA = 1  # ARA's signed instance record (enrollment and recovery)
MAX_OFFLINE_GRACE = 86400
COMMAND_FIELDS = ("deployment_hash", "plan", "activation_status", "engine_percentage")
OUTCOMES = ("ALLOW", "ALERT", "BLOCK", "HOLD")
ALERT_ACTIONS = ("ALERT", "GENERATE_ALERT")
SETS = ("previous", "candidate")
WINDOW = 2000            # latency samples kept per command generation
RETIRE_MIN_SAMPLES = 20  # operations measured on the target engine before the current one may retire
CLOCK_TOLERANCE = 5
CLOCK_SAVE = 30
# What this bank can execute at each decision point (revised D14): the actions it has semantics for.
SUPPORTED = {"payment.release": frozenset({"BLOCK", "ALERT", "GENERATE_ALERT"})}
# Where each operation of the bank contract is enforced in this Demo Bank.
ENFORCEMENT_POINTS = {
    "payment.release": {"status": "ACTIVE", "point": "Bank.payment -> CREL decide() before any posting "
                        "(demo_bank/service.py)"},
    **{op: {"status": "DATABASE_ONLY", "kind": kind, "point": None,
            "note": "Tables, views and field contract exist in the bank database (P3); the Demo Bank has no service "
                    "that runs this operation through CREL, so no package can bind it (verify() refuses it)"}
       for op, kind in (("loan.disbursement", "LOAN"), ("loan.prepayment_charge", "LOAN"),
                        ("payment.reversal_sla", "SLA_MONITOR"), ("dispute.ack_sla", "SLA_MONITOR"),
                        ("grievance.sla", "SLA_MONITOR"), ("liquidity.daily_review", "SCHEDULED_REVIEW"))}}
SATISFACTION = ("HOLDS", "FAILS", "ANALYSIS_LIMIT")
OPEN_DECISIONS = {
    "D12": "Which mobile-transfer cap binds (INR 75,000 or INR 1,00,000) is a bank decision, still undecided. REA "
           "priority cannot settle it (REA implements no precedence). The bank enforces neither cap; ARA reports the "
           "overlap as an assurance finding",
    "D15": "REA's rule priority has no implemented precedence (confirmed by the REA owner): it is carried unchanged "
           "and never orders outcomes. What it should mean is undecided",
    "C02": "Automated ARA -> REA correction is open: REA has no inbound ARA feedback mechanism (confirmed by the REA "
           "owner), so corrections are human and labelled with their author",
}
# Provisional inputs: in use, but not the bank's own. Shown with the operations scope, never presented as bank policy.
PROVISIONAL = {
    "D9": "Business-day calendar: PROVISIONAL and synthetic. The bank has no business-day calendar (confirmed "
          "2026-12-12). bank.business_calendar holds only the synthetic seed for 2025-2027 (weekends and three "
          "national holidays a year). Every business-day field (dispute, grievance and reversal SLAs, the liquidity "
          "review) is computed from it, and dates outside it are unknown, so those controls cannot be enforced until "
          "the bank supplies and approves its own calendar",
}
ENUMERATION = re.compile(r"^[A-Z][A-Z_]*(, [A-Z][A-Z_]*)+$")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def valid_key(public_key):
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key, validate=True))
        return True
    except (binascii.Error, ValueError, TypeError):
        return False


def signed(public_key, value, signature):
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key, validate=True)).verify(
            base64.b64decode(signature, validate=True), canonical(value))
        return True
    except (InvalidSignature, binascii.Error, ValueError, TypeError):
        return False


def offline_until(package, revoked=None):
    """End of the package's offline authorization: lease plus the approved grace, or the time of ARA's
    verified signed refusal of it (revoked)."""
    if revoked:
        return min(revoked["refused_at"], package["expires_at"] + package["plan"]["offline_grace_seconds"])
    return package["expires_at"] + package["plan"]["offline_grace_seconds"]


def required(package, now, revoked=None):
    """The bank's own reading of the regulatory version the package requires now."""
    if offline_until(package, revoked) <= now or package["state"] == "SUSPENDED":
        return "HOLD"
    if now < package["plan"]["effective_at"]:
        return "PREVIOUS"
    return "CANDIDATE" if package["activation_status"] in ("AUTHORIZED", "ACTIVE") else "HOLD"


def entry(operation, document, source):
    rule, _ = rule_of(document)
    return {"operation": operation, "rule_id": rule["rule_id"], "version": rule["version"],
            "sha256": digest(document), "source": source, "document": document}


def identity(entries):
    return sorted((e["operation"], e["rule_id"], e["version"], e["sha256"]) for e in entries)


def in_force_sha256(entries):
    """The hash ARA records at LIVE: sorted [operation, rule_id, version, sha256] of the rules in force."""
    return digest(identity(entries))


def rule_sets(package):
    """{(operation, "previous"|"candidate"): [entry]} of a verified package (no compilation)."""
    bound = {(r["rule_id"], r["version"]): r["operation"] for r in package["binding"]["rules"]}
    candidates = []
    for document in package["candidate"]:
        rule, _ = rule_of(document)
        candidates.append(entry(bound[(rule["rule_id"], rule["version"])], document, "CANDIDATE"))
    replaced = superseded(candidates)
    sets = {}
    for operation in package["binding"]["operation_scope"]:
        previous = [entry(p["operation"], p["document"], "BASELINE") for p in package["previous"]
                    if p["operation"] == operation]
        sets[(operation, "previous")] = previous
        sets[(operation, "candidate")] = ([r for r in previous if (r["rule_id"], r["version"]) not in replaced]
                                          + [c for c in candidates if c["operation"] == operation])
    return sets


def fields_of(conditions):
    if conditions["type"] == "condition":
        return {conditions["field"]}
    return set().union(*(fields_of(c) for c in conditions["children"]))


def outcome_of(matches):
    actions = [a["action_type"] for _, _, acts in matches for a in acts]
    return "BLOCK" if "BLOCK" in actions else "ALERT" if any(a in ALERT_ACTIONS for a in actions) else "ALLOW"


def alerts_of(matches):
    """Every alert of every matching rule, in the recording order (rule ID, version, action index)."""
    return sorted(({"rule_id": rule_id, "version": version, "action_index": i, "action_type": a["action_type"],
                    "parameters": a["parameters"]}
                   for rule_id, version, actions in matches for i, a in enumerate(actions)
                   if a["action_type"] in ALERT_ACTIONS), key=lambda a: (a["rule_id"], a["version"], a["action_index"]))


def p95(values):
    ordered = sorted(values)
    return round(ordered[max(0, math.ceil(len(ordered) * .95) - 1)], 4) if ordered else 0


def bucket(key):
    return int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) % 100


def cancelled(package):
    """Cancelled before its effective time: the release never takes effect, so the operation keeps the
    bank's established rules, which equal its verified previous rules. The release's obligations are a
    separate matter: they stay due at their deadlines (Enforcement.obligation_check)."""
    return package["state"] == "ROLLED_BACK" and package["activation_status"] == "CANCELLED"


def live(package):
    return package["state"] == "LIVE" and package["activation_status"] in ("AUTHORIZED", "ACTIVE")


class BaselineMismatch(ValueError):
    pass


def input_problem(spec, value, record):
    """Why a value is not valid live input under the field contract, or None (D2)."""
    if spec is None:
        return "not in the deployed field contract"
    if value is None:
        if spec["null_meaning"] == "NOT_APPLICABLE" and record.get(spec["applicability_field"]) is False:
            return None  # a governed "not applicable": evaluated with REA semantics (the condition is false)
        return "missing"
    kind = spec["pg_type"]
    if kind == "numeric":
        if not isinstance(value, Decimal) or not value.is_finite() or value.as_tuple().exponent < -spec["numeric_scale"]:
            return "not an exact decimal at the contract's scale"
    elif kind == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            return "not an integer"
    elif kind == "boolean":
        if not isinstance(value, bool):
            return "not a boolean"
    elif not isinstance(value, str):
        return "not text"
    elif spec.get("allowed_values") and ENUMERATION.fullmatch(spec["allowed_values"]) \
            and value not in spec["allowed_values"].split(", "):
        return "outside the contract's value set"
    return None


def verify(envelope, *, public_key, tenant, instance_id, now, installed=None, check_expiry=True):
    """Accept a package only if ARA's pinned key signed it for this tenant and instance, it is
    unexpired and not older than the installed command, and its binding is one this bank can
    enforce exactly as approved."""
    package = envelope["package"]
    if not signed(public_key, package, envelope["signature"]):
        raise ValueError("Deployment package signature is invalid for the pinned ARA key")
    if package["schema"] != SCHEMA:
        raise ValueError("Unsupported deployment package schema")
    plan, binding = package["plan"], package["binding"]
    grace = plan.get("offline_grace_seconds")
    if isinstance(grace, bool) or not isinstance(grace, (int, float)) or not 0 <= grace <= MAX_OFFLINE_GRACE:
        raise ValueError("Deployment package has no valid offline grace period")
    if package["tenant"] != tenant:
        raise ValueError("Deployment package is for another tenant")
    if plan["instances"].get(instance_id) != package["issued_to"]:
        raise ValueError("Deployment package is not issued to this bank instance")
    if check_expiry and (package["expires_at"] <= now or package["issued_at"] > now + plan["max_clock_skew_seconds"]):
        raise ValueError("Deployment package is expired or not yet valid")
    if installed and installed["release_id"] == package["release_id"]:
        if package["generation"] < installed["generation"]:
            raise ValueError("Stale command generation")
        if package["generation"] == installed["generation"] and any(
                package[f] != installed[f] for f in COMMAND_FIELDS):
            raise ValueError("Command changed without a new generation")
    # The approved binding: operation scope, rules, action meanings and fields.
    scope = binding["operation_scope"]
    if not scope or len(set(scope)) != len(scope) or binding["effective_at"] != plan["effective_at"]:
        raise ValueError("Deployment package has no valid operation scope binding")
    for operation in scope:
        if operation not in SUPPORTED:
            raise ValueError(f"Package binds {operation}, which this bank cannot enforce")
    hold_scope = binding.get("hold_scope") or {}
    if hold_scope.get("operations") != scope or hold_scope.get("narrower_predicate") is not None:
        # This bank holds whole operations only (D6): a narrower or different declared scope is not one
        # it can enforce exactly as approved.
        raise ValueError("Package declares a HOLD scope this bank cannot enforce exactly")
    bound = {(r["rule_id"], r["version"]): r for r in binding["rules"]}
    if len(bound) != len(binding["rules"]) or len(package["candidate"]) != len(bound):
        raise ValueError("Package candidates do not match the signed binding")
    specs = {(f["operation"], f["field"]) for f in package["fields"]}
    for document in package["candidate"]:
        rule, actions = rule_of(document)
        ref = bound.get((rule["rule_id"], rule["version"]))
        if ref is None or digest(document) != ref["sha256"]:
            raise ValueError(f"Candidate {rule['rule_id']} does not match its signed binding")
        operation = ref["operation"]
        if operation not in scope:
            raise ValueError(f"Candidate {rule['rule_id']} is bound to {operation}, outside the approved scope")
        meanings = binding["action_meanings"].get(operation, {})
        for action in actions:
            if action["action_type"] not in SUPPORTED[operation] or action["action_type"] not in meanings:
                raise ValueError(f"Action {action['action_type']} has no approved meaning this bank enforces "
                                 f"at {operation}")
        missing = sorted(f for f in fields_of(rule["conditions"]) if (operation, f) not in specs)
        if missing:
            raise ValueError(f"Candidate {rule['rule_id']} reads fields outside the deployed contract: {missing}")
    for item in package["previous"]:
        if item["operation"] not in scope or digest(item["document"]) != item["sha256"]:
            raise ValueError("Package previous rules do not match their hashes or scope")
        rule, _ = rule_of(item["document"])
        missing = sorted(f for f in fields_of(rule["conditions"]) if (item["operation"], f) not in specs)
        if missing:
            raise ValueError(f"Previous rule {rule['rule_id']} reads fields outside the deployed contract: {missing}")
    previous = {op: in_force_sha256([entry(p["operation"], p["document"], "BASELINE") for p in package["previous"]
                                     if p["operation"] == op]) for op in scope}
    seen = set()
    for o in package["obligations"]:
        deadline = o.get("deadline")
        if (o["operation"] not in scope or o["obligation_id"] in seen or o["previous_satisfies"] not in SATISFACTION
                or isinstance(deadline, bool) or not isinstance(deadline, (int, float))
                or o["previous_sha256"] != previous[o["operation"]]):
            raise ValueError("Package obligations do not match its scope or previous rules")
        seen.add(o["obligation_id"])
    return package


def superseded(candidates):
    found = set()
    for c in candidates:
        rule = c["document"]["rule"]
        parent = rule.get("parent_rule")
        if rule.get("classification") == "PARTIAL" and parent:
            found.add((parent["rule_id"], parent["version"]))
    return found


def new_stats(package, now):
    return {"release_id": package["release_id"], "generation": package["generation"], "started_at": now,
            "sequence": 0, "shadow_samples": 0, "shadow_incomplete": 0, "incomplete_input_holds": 0,
            "shadow_errors": 0, "shadow_differences": 0, "candidate_outcomes": {a: 0 for a in OUTCOMES},
            "shadow_correctness_failures": 0, "shadow_ms": [], "engine_samples": 0, "current_engine_samples": 0,
            "engine_errors": 0, "baseline_mismatches": 0, "engine_ms": [],
            "enforced": {"PREVIOUS": 0, "CANDIDATE": 0, "HOLD": 0},
            "window": {"started_at": now, "samples": 0, "engine_samples": 0, "current_engine_samples": 0}}


SEEDED = ("sequence", "shadow_samples", "shadow_incomplete", "incomplete_input_holds", "shadow_errors",
          "shadow_differences", "shadow_correctness_failures", "engine_samples", "current_engine_samples",
          "engine_errors", "baseline_mismatches")


def seeded_stats(package, now, last):
    """Counters for a command whose stored counters were lost: continued from the last report ARA accepted from
    this instance (in ARA's signed instance record), so sequence numbers and cumulative counters never regress."""
    stats = new_stats(package, now)
    for key in SEEDED:
        stats[key] = int(last.get(key) or 0)
    stats["candidate_outcomes"].update({k: int(v) for k, v in (last.get("candidate_outcomes") or {}).items()
                                        if k in stats["candidate_outcomes"]})
    return stats


class Enforcement:
    def __init__(self, engines, baseline, *, tenant, instance_id, public_key, fields, clock=time.time, saved=None,
                 journal=None):
        """baseline: [{"operation", "document"}] the bank enforces before any PRISM release.
        fields: the bank's field contract rows (operation, field, pg_type, ...)."""
        self.lock = threading.RLock()
        self.engines = {engine.artifact: engine for engine in engines}
        self.tenant, self.instance_id, self.public_key, self.clock = tenant, instance_id, public_key, clock
        self.contract = {(f["operation"], f["field"]): f for f in fields}
        self.package = self.envelope = self.stats = self.acknowledged = None
        self.programs, self.problems, self.reference, self.test_failures, self.sets = {}, {}, {}, {}, {}
        self.baseline_programs, self.skew, self.untrusted, self.conflict, self.revoked = {}, 0.0, None, None, None
        self.clock_mark = self.mark_saved = 0.0
        self.saved_stats = self.refusal = None
        self.obligations = {}  # obligation_id -> outstanding obligation of a cancelled release, with its package
        # Enrollment and recovery (bank migration 006); journal=None: a bare enforcement layer without a journal.
        self.journal, self.enrollment, self.unenrolled, self.journal_problem = journal, None, None, None
        self.recovery = self.recovered = self.record = None
        self.standing = {}  # release_id -> a refusal from ARA's instance record for a release not installed here
        self.record_reports = {}
        rules = [entry(b["operation"], b["document"], "BASELINE") for b in baseline]
        self.baseline = rules
        self.established = {"source": "bank", "release_id": None, "rules": rules, "evidence": {}}
        self.save = lambda state: None
        self.bypass_check = lambda since: 0
        if saved:
            self.restore(saved)
        if journal is not None:
            self.check_journal(saved)

    # ---- installation -------------------------------------------------------------------------

    def established_for(self, operations):
        return [r for r in self.established["rules"] if r["operation"] in operations]

    def blocked(self):
        """Why no package may be installed now (not enrolled, or recovery pending), or None."""
        if self.journal_problem or self.unenrolled:
            return self.journal_problem or self.unenrolled
        if self.recovery:
            return ("Recovery required: " + self.recovery["reason"] + "; no package is installed until ARA's signed "
                    "record of this instance accounts for its outstanding refusals and obligations")
        return None

    def install(self, envelope):
        with self.lock:
            if self.blocked():
                raise ValueError(self.blocked())
            installed = self.package
            package = verify(envelope, public_key=self.public_key, tenant=self.tenant, instance_id=self.instance_id,
                             now=self.clock(), installed=installed)
            mismatch = None
            # A release the bank already closed into its established rules (it went LIVE here) is
            # re-installed as it is, e.g. after a restart from untrusted stored state.
            closed = self.established["source"] == "release" and self.established["release_id"] == package["release_id"]
            if (not installed or installed["release_id"] != package["release_id"]) and not closed:
                scope = package["binding"]["operation_scope"]
                ours = identity(self.established_for(scope))
                theirs = sorted((p["operation"], p["rule_id"], p["version"], p["sha256"]) for p in package["previous"])
                if ours != theirs:
                    added, removed = sorted(set(theirs) - set(ours)), sorted(set(ours) - set(theirs))
                    self.conflict = {"release_id": package["release_id"], "generation": package["generation"],
                                     "effective_at": package["plan"]["effective_at"], "scope": scope,
                                     "added": [list(x[:3]) for x in added], "removed": [list(x[:3]) for x in removed],
                                     "adoptable": self.adoptable()}
                    mismatch = BaselineMismatch(
                        f"Release {package['release_id']} expects different previous rules from the rules this bank "
                        f"enforces at {', '.join(scope)} (added {self.conflict['added']}, removed "
                        f"{self.conflict['removed']}); package refused")
            if not mismatch:
                self._install(envelope, package)
            state = self.state()
        self.save(state)
        if mismatch:
            raise mismatch
        return package

    def adoptable(self):
        return (self.package is None and self.established["source"] == "bank" and not self.untrusted
                and not self.blocked())

    def adopt(self, envelope):
        """Explicit initialization before the first deployment: adopt the verified package's previous rules."""
        with self.lock:
            if not self.adoptable():
                raise ValueError("A baseline can only be adopted before this bank's first PRISM deployment")
            package = verify(envelope, public_key=self.public_key, tenant=self.tenant, instance_id=self.instance_id,
                             now=self.clock())
            scope = package["binding"]["operation_scope"]
            kept = [r for r in self.established["rules"] if r["operation"] not in scope]
            adopted = [entry(p["operation"], p["document"], "BASELINE") for p in package["previous"]]
            replaced = {"release_id": package["release_id"], "removed": identity(self.established_for(scope)),
                        "adopted": identity(adopted)}
            evidence = {**self.established.get("evidence", {}),
                        **{op: {"kind": "ADOPTED", "envelope": envelope} for op in scope}}
            self.established = {"source": "adopted", "release_id": package["release_id"], "rules": kept + adopted,
                                "evidence": evidence}
            self._install(envelope, package)
            state = self.state()
        self.save(state)
        return replaced

    def _install(self, envelope, package, stats=None):
        installed = self.package
        if (not installed or installed["release_id"] != package["release_id"]
                or installed["generation"] != package["generation"] or self.untrusted):
            self._load(package)
            # The bank's own counters for this command (sequence numbers stay monotonic), also when the stored
            # state was distrusted after a restart and a fresh package of the same command arrives.
            command = (package["release_id"], package["generation"])
            for kept in (self.saved_stats, self.stats):
                if not stats and kept and (kept["release_id"], kept["generation"]) == command:
                    stats = kept
            last = self.record_reports.get(package["release_id"])
            if not stats and last and last.get("generation") == package["generation"]:
                stats = seeded_stats(package, self.clock(), last)
            self.stats = stats or new_stats(package, self.clock())
        self.saved_stats = None
        for release_id, standing in list(self.standing.items()):
            if release_id == package["release_id"]:
                del self.standing[release_id]
                if package["issued_at"] <= standing["refused_at"]:
                    # A package from before ARA's refusal: the refusal still ends its authorization.
                    self.revoked = {k: standing[k] for k in ("release_id", "reason", "refused_at", "refusal_sha256")}
                    self.refusal = standing["envelope"]
            elif set(standing["operations"]) <= set(package["binding"]["operation_scope"]):
                del self.standing[release_id]  # another verified release governs these operations now
        revoked = self.revoked
        if revoked and (revoked["release_id"] != package["release_id"] or package["issued_at"] > revoked["refused_at"]):
            revoked = self.refusal = None  # only a package ARA issued after its refusal restores authorization
        self.package, self.envelope, self.untrusted, self.revoked = package, envelope, None, revoked
        if self.conflict and self.conflict["release_id"] == package["release_id"]:
            self.conflict = None
        self.skew = round(self.clock() - package["issued_at"], 3)
        scope = package["binding"]["operation_scope"]
        if cancelled(package):
            # The release will not take effect, but its obligations stay due at their deadlines.
            for o in package["obligations"]:
                self.obligations[o["obligation_id"]] = {"entry": o, "envelope": envelope}
        if live(package):
            # ARA closed the release: its rules are now the bank's established rules for its scope, bound to
            # this signed LIVE package (release and activation evidence), and the obligations it binds are met.
            kept = [r for r in self.established["rules"] if r["operation"] not in scope]
            closed = [dict(r, source="BASELINE") for op in scope for r in self.sets[(op, "candidate")]]
            evidence = {**self.established.get("evidence", {}), **{op: {"kind": "LIVE", "envelope": envelope}
                                                                   for op in scope}}
            self.established = {"source": "release", "release_id": package["release_id"], "rules": kept + closed,
                                "evidence": evidence}
            for r in package["binding"]["rules"]:
                self.obligations.pop(r["obligation_id"], None)

    def _load(self, package):
        """Compile each operation's previous and candidate rule sets on each engine."""
        self.programs, self.problems, self.reference, self.test_failures = {}, {}, {}, {}
        self.sets = rule_sets(package)
        candidates = [c for (op, name), rules in self.sets.items() if name == "candidate"
                      for c in rules if c["source"] == "CANDIDATE"]
        for operation in package["binding"]["operation_scope"]:
            for artifact, engine in self.engines.items():
                for name in SETS:
                    try:
                        self.programs[(artifact, operation, name)] = engine.compile(
                            [r["document"] for r in self.sets[(operation, name)]])
                    except (UnsupportedRule, ValueError, KeyError, TypeError, EngineUnavailable) as exc:
                        self.problems[(artifact, operation, name)] = str(exc)
        # ARA's signed test vectors (REA's frozen cases), executed on each engine.
        for artifact, engine in self.engines.items():
            failures = 0
            for c in candidates:
                suite = (package.get("tests") or {}).get(c["rule_id"]) or {}
                try:
                    program = engine.compile([c["document"]])
                except (UnsupportedRule, ValueError, KeyError, TypeError, EngineUnavailable):
                    failures += len(suite.get("cases", [])) or 1
                    continue
                for case in suite.get("cases", []):
                    fixture = {k: (Decimal(repr(v)) if isinstance(v, float) else v)
                               for k, v in case.get("fixture", {}).items()}
                    try:
                        matched = bool(engine.run(program, fixture))
                    except (ValueError, KeyError, TypeError, RuntimeError, EngineUnavailable):
                        matched = None
                    failures += matched != (case.get("expected") == "MATCH")
            self.test_failures[artifact] = failures

    def stored(self, envelope):
        return verify(envelope, public_key=self.public_key, tenant=self.tenant, instance_id=self.instance_id,
                      now=self.clock(), check_expiry=False)

    def verify_established(self, established):
        """Rebuild the established rules from their signed evidence (or the bank's own baseline) and compare
        them with the stored ones. Returns (rules from evidence, problem or None)."""
        evidence, expected, problems = established.get("evidence") or {}, [], []
        operations = {r["operation"] for r in established["rules"]} | set(evidence) | {r["operation"] for r in self.baseline}
        for op in sorted(operations):
            item = evidence.get(op)
            if item is None:
                expected += [r for r in self.baseline if r["operation"] == op]
                continue
            try:
                if item["kind"] == "RECORD":
                    record = self.verify_record(item["envelope"])
                    if op not in record["in_force"]:
                        raise ValueError(f"ARA's instance record has no in-force rules for {op}")
                    expected += [entry(op, r["document"], "BASELINE") for r in record["in_force"][op]["rules"]]
                    continue
                package = self.stored(item["envelope"])
                if op not in package["binding"]["operation_scope"] or item["kind"] not in ("LIVE", "ADOPTED") \
                        or (item["kind"] == "LIVE" and not live(package)):
                    raise ValueError(f"evidence for {op} is not a LIVE or adopted package covering it")
            except (ValueError, KeyError, TypeError) as exc:
                problems.append(f"{op}: {exc}")
                expected += [r for r in self.baseline if r["operation"] == op]
                continue
            name = "candidate" if item["kind"] == "LIVE" else "previous"
            expected += [dict(r, source="BASELINE") for r in rule_sets(package)[(op, name)]]
        stored_rules = established["rules"]
        if any(digest(r["document"]) != r["sha256"] for r in stored_rules) or identity(stored_rules) != identity(expected):
            problems.append("stored rules differ from the rules their signed evidence puts in force")
        kinds = {i.get("kind") for i in evidence.values()}
        source = "release" if kinds & {"LIVE", "RECORD"} else "adopted" if kinds else "bank"
        if established.get("source") != source:
            problems.append(f"source {established.get('source')!r} does not match its evidence ({source})")
        rebuilt = {"source": source, "release_id": established.get("release_id") if evidence else None,
                   "rules": expected, "evidence": evidence}
        return rebuilt, "; ".join(problems) or None

    def restore(self, saved):
        self.clock_mark = self.mark_saved = float(saved.get("clock_mark") or 0)
        self.recovery, self.recovered = saved.get("recovery"), saved.get("recovered")
        record_problem = None
        if saved.get("record"):
            try:
                self.record = saved["record"]
                self.record_reports = self.verify_record(self.record)["reports"]
            except (ValueError, KeyError, TypeError) as exc:
                self.record, record_problem = None, f"Stored ARA instance record failed verification ({exc})"
        self.saved_stats = saved.get("stats")
        for artifact in saved.get("retired", []):
            if artifact in self.engines:
                self.engines[artifact].retired = True
        self.acknowledged, self.conflict = saved.get("acknowledged"), saved.get("conflict")
        problems = []
        if saved.get("established"):
            try:
                self.established, problem = self.verify_established(saved["established"])
            except (KeyError, TypeError) as exc:
                problem = f"malformed ({type(exc).__name__})"
            if problem:
                problems.append(f"Stored established rules failed verification ({problem})")
        for item in saved.get("obligations") or []:
            try:
                package = self.stored(item["envelope"])
                o = next(o for o in package["obligations"] if o["obligation_id"] == item["obligation_id"])
                if not cancelled(package):
                    raise ValueError("not a cancelled release")
                self.obligations[o["obligation_id"]] = {"entry": o, "envelope": item["envelope"]}
            except (ValueError, KeyError, TypeError, StopIteration) as exc:
                problems.append(f"Stored outstanding obligation failed verification ({exc or type(exc).__name__})")
        if record_problem:
            problems.append(record_problem)
        for item in saved.get("standing") or []:
            try:
                standing = self.verify_standing(item["envelope"])
                self.standing[standing["release_id"]] = standing
            except (ValueError, KeyError, TypeError, StopIteration) as exc:
                problems.append(f"Stored ARA refusal from its instance record failed verification ({exc or type(exc).__name__})")
        if saved.get("envelope"):
            try:
                package = self.stored(saved["envelope"])
            except (ValueError, KeyError, TypeError) as exc:
                # A stored deployment that no longer verifies is never replaced by older rules: hold.
                problems.append(f"Stored deployment failed verification ({exc})")
            else:
                stats = saved.get("stats")
                current = stats and (stats["release_id"], stats["generation"]) == (package["release_id"], package["generation"])
                self._install(saved["envelope"], package, stats if current else None)
                if saved.get("refusal"):
                    try:
                        self.revoked, self.refusal = self.verify_refusal(saved["refusal"]), saved["refusal"]
                    except (ValueError, KeyError, TypeError) as exc:
                        problems.append(f"Stored ARA refusal failed verification ({exc})")
        if problems:
            self.untrusted = "; ".join(problems) + ": affected operations are held until a fresh verified package arrives"

    def verify_refusal(self, envelope):
        """ARA's signed refusal of the installed deployment to this instance, or ValueError. A refusal of a release
        this instance has not installed (after a recovery) verifies against ARA's instance record instead."""
        package, body = self.package, envelope["refusal"]
        if (not package or package["release_id"] != body.get("release_id")) and self.record \
                and body.get("release_id") in {r["release_id"] for r in self.record["record"]["releases"]}:
            return {k: v for k, v in self.verify_standing(envelope).items() if k in (
                "release_id", "reason", "refused_at", "refusal_sha256")}
        if not signed(self.public_key, body, envelope["signature"]):
            raise ValueError("Refusal signature is invalid for the pinned ARA key")
        skew = package["plan"]["max_clock_skew_seconds"] if package else 0
        if (body.get("kind") != "DEPLOYMENT_REFUSED" or body.get("tenant") != self.tenant or not package
                or body.get("release_id") != package["release_id"] or body.get("principal") != package["issued_to"]
                or isinstance(body.get("refused_at"), bool) or not isinstance(body.get("refused_at"), (int, float))
                or body["refused_at"] < package["issued_at"] - skew):
            raise ValueError("Refusal does not concern the installed deployment of this instance")
        return {"release_id": body["release_id"], "reason": body["reason"], "refused_at": body["refused_at"],
                "refusal_sha256": digest(body)}

    def refused(self, envelope):
        """ARA answered with a verified signed refusal of the installed deployment: its offline authorization
        ends at the refusal's time. Raises ValueError for a refusal that does not verify (ignored). A refusal of a
        release this instance has not installed (known from ARA's instance record) is kept as a standing refusal."""
        with self.lock:
            if self.blocked():
                raise ValueError(self.blocked())
            revoked = self.verify_refusal(envelope)
            if not self.package or self.package["release_id"] != revoked["release_id"]:
                standing = self.standing.get(revoked["release_id"])
                if standing and standing["refused_at"] <= revoked["refused_at"]:
                    return {k: standing[k] for k in ("release_id", "reason", "refused_at", "refusal_sha256")}
                self.standing[revoked["release_id"]] = self.verify_standing(envelope)
            elif self.revoked and self.revoked["refused_at"] <= revoked["refused_at"]:
                return self.revoked  # the earliest verified refusal stands
            else:
                self.revoked, self.refusal = revoked, envelope
            state = self.state()
        self.save(state)
        return revoked

    def state(self):
        return {"envelope": self.envelope, "stats": self.stats, "acknowledged": self.acknowledged,
                "retired": sorted(a for a, e in self.engines.items() if e.retired),
                "established": self.established, "conflict": self.conflict, "refusal": self.refusal,
                "obligations": [{"obligation_id": oid, "envelope": item["envelope"]}
                                for oid, item in sorted(self.obligations.items())],
                "standing": [{"release_id": rid, "envelope": s["envelope"]} for rid, s in sorted(self.standing.items())],
                "record": self.record, "recovery": self.recovery, "recovered": self.recovered,
                "commitments": self.commitments(), "basis": self.basis(),
                "clock_mark": self.clock_mark}

    # ---- enrollment and recovery (bank migration 006) ------------------------------------------

    def commitments(self):
        """What the journal must see accounted for: every refusal and outstanding obligation this state holds."""
        refusals = {}
        if self.revoked:
            refusals[self.revoked["refusal_sha256"]] = {k: self.revoked[k] for k in ("release_id", "refused_at", "reason")}
        for s in self.standing.values():
            refusals[s["refusal_sha256"]] = {k: s[k] for k in ("release_id", "refused_at", "reason")}
        obligations = {oid: {"release_id": i["envelope"]["package"]["release_id"], "deadline": i["entry"]["deadline"],
                             "previous_satisfies": i["entry"]["previous_satisfies"],
                             "package_sha256": digest(i["envelope"]["package"])}
                       for oid, i in self.obligations.items()}
        return {"refusals": refusals, "obligations": obligations}

    def basis(self):
        """The signed evidence the current state rests on (cited when the journal closes an entry)."""
        return {"package_sha256": digest(self.package) if self.package else None,
                "release_id": self.package["release_id"] if self.package else None,
                "record_sha256": digest(self.record["record"]) if self.record else None}

    def check_journal(self, saved):
        """Compare the restored state with the journal (called once, at start)."""
        j = self.journal
        if j.get("problem"):
            # The bank cannot repair its own journal, and cannot know what its state must account for without it.
            self.enrollment = j.get("enrolled")
            self.journal_problem = (f"The enforcement journal failed verification ({j['problem']}): every operation is "
                                    "held and nothing is written until an administrator restores the journal")
            return
        if not j.get("enrolled"):
            self.unenrolled = ("This bank instance is not enrolled: every operation is held until its explicit "
                               "first-time enrollment" + (" against ARA's signed record (an enforcement-state row "
                                                         "exists without an enrollment record)" if saved else ""))
            return
        self.enrollment = j["enrolled"]
        pending = j.get("pending")
        if pending:
            # The journal says a recovery began and no record has answered it: a restart never ends it.
            self.recovery = {k: pending[k] for k in ("reason", "nonce", "detected_at", "missing")}
            return
        held = self.commitments()
        missing = {"state_row": not saved,
                   "refusals": sorted(set(j["refusals"]) - set(held["refusals"])),
                   "obligations": sorted(set(j["obligations"]) - set(held["obligations"]))}
        if not saved:
            self.require_recovery("The enforcement-state row of this enrolled instance is missing", missing)
        elif missing["refusals"] or missing["obligations"]:
            self.require_recovery("The stored enforcement state does not hold every outstanding refusal and obligation "
                                  "the enforcement journal lists", missing)
        elif self.enrollment.get("mode") == "STANDALONE" and valid_key(self.public_key) and not j.get("verified"):
            self.require_recovery("This instance was enrolled without ARA's record, and an ARA key is now pinned",
                                  missing)

    def require_recovery(self, reason, missing):
        self.recovery = {"reason": reason, "nonce": secrets.token_hex(16), "detected_at": self.clock(),
                         "missing": missing}

    def recovery_hold(self):
        if not self.recovery:
            return None
        return (f"{self.recovery['reason']}: RECOVERY: every operation of this instance is held until ARA's fresh signed "
                "record of the instance accounts for its outstanding refusals and obligations (a restart or a stored "
                "package does not end it)")

    def verify_record(self, envelope, nonce=None, since=None):
        """ARA's signed instance record for this tenant and instance, or ValueError. With a nonce: only the record
        that answers this bank's request, issued after `since` (a stale or replayed record is refused)."""
        record = envelope["record"]
        if not signed(self.public_key, record, envelope["signature"]):
            raise ValueError("ARA instance record signature is invalid for the pinned ARA key")
        if record.get("kind") != "INSTANCE_RECORD" or record.get("schema") != RECORD_SCHEMA:
            raise ValueError("Not an ARA instance record this bank understands")
        if record["tenant"] != self.tenant or record["instance_id"] != self.instance_id:
            raise ValueError("ARA instance record is for another tenant or instance")
        if nonce is not None:
            now = self.clock()
            if record["nonce"] != nonce:
                raise ValueError("ARA instance record does not answer this bank's request (nonce): stale record refused")
            if not since - CLOCK_TOLERANCE <= record["issued_at"] <= now + CLOCK_TOLERANCE:
                raise ValueError("ARA instance record was not issued for this request: stale record refused")
        principal, releases = record["principal"], {r["release_id"]: r for r in record["releases"]}
        for item in record["refusals"]:
            body = item["refusal"]
            if (not signed(self.public_key, body, item["signature"]) or body.get("kind") != "DEPLOYMENT_REFUSED"
                    or body.get("tenant") != self.tenant or body.get("principal") != principal
                    or body.get("release_id") not in releases or body.get("refused_at", math.inf) > record["issued_at"]):
                raise ValueError("ARA instance record carries a refusal that does not verify")
        for item in record["obligations"]:
            package = self.stored(item["envelope"])
            if (not cancelled(package) or package["issued_to"] != principal or package["release_id"] not in releases
                    or item["obligation_id"] not in {o["obligation_id"] for o in package["obligations"]}):
                raise ValueError("ARA instance record carries an obligation without its cancelled release's package")
        for op, item in record["in_force"].items():
            rules = [entry(op, r["document"], "BASELINE") for r in item["rules"]]
            if any(digest(r["document"]) != r["sha256"] for r in item["rules"]) or in_force_sha256(rules) != item["set_sha256"]:
                raise ValueError(f"ARA instance record's in-force rules for {op} do not match their hashes")
        return record

    def verify_standing(self, envelope):
        """A refusal from ARA's stored instance record for a release this instance has not installed."""
        if not self.record:
            raise ValueError("no ARA instance record")
        record, body = self.record["record"], envelope["refusal"]
        release = next(r for r in record["releases"] if r["release_id"] == body.get("release_id"))
        if (not signed(self.public_key, body, envelope["signature"]) or body.get("kind") != "DEPLOYMENT_REFUSED"
                or body.get("tenant") != self.tenant or body.get("principal") != record["principal"]):
            raise ValueError("Refusal does not verify against ARA's instance record")
        return {"release_id": body["release_id"], "operations": release["operation_scope"], "reason": body["reason"],
                "refused_at": body["refused_at"], "refusal_sha256": digest(body), "envelope": envelope}

    def apply_record(self, envelope, reason):
        """Apply ARA's verified instance record: its in-force rules, outstanding refusals and obligations, and the
        last accepted report per release. Returns how each journal entry was accounted for."""
        record, previous = envelope["record"], self.record
        self.record = envelope
        in_force = {op: item for op, item in record["in_force"].items() if op in SUPPORTED}
        if in_force:
            kept = [r for r in self.established["rules"] if r["operation"] not in in_force]
            evidence = {**{op: i for op, i in self.established.get("evidence", {}).items() if op not in in_force},
                        **{op: {"kind": "RECORD", "envelope": envelope} for op in in_force}}
            newest = max(in_force.values(), key=lambda i: i["seq"])
            self.established = {"source": "release", "release_id": newest["release_id"], "evidence": evidence,
                                "rules": kept + [entry(op, r["document"], "BASELINE")
                                                 for op, i in sorted(in_force.items()) for r in i["rules"]]}
        self.obligations = {}
        for item in record["obligations"]:
            o = next(o for o in item["envelope"]["package"]["obligations"] if o["obligation_id"] == item["obligation_id"])
            self.obligations[o["obligation_id"]] = {"entry": o, "envelope": item["envelope"]}
        self.standing = {}
        for item in record["refusals"]:
            standing = self.verify_standing(item)
            installed = self.package and self.package["release_id"] == standing["release_id"]
            if installed and self.package["issued_at"] <= standing["refused_at"]:
                if not self.revoked or self.revoked["refused_at"] > standing["refused_at"]:
                    self.revoked = {k: standing[k] for k in ("release_id", "reason", "refused_at", "refusal_sha256")}
                    self.refusal = item
            elif not installed:
                self.standing[standing["release_id"]] = standing
        self.record_reports = record["reports"]
        j = self.journal or {}
        ours = self.commitments()
        accounted = {
            "refusals": {sha: "OUTSTANDING_IN_ARA_RECORD" if sha in ours["refusals"] else "CLEARED_IN_ARA_RECORD"
                         for sha in sorted(j.get("refusals", {}))},
            "obligations": {oid: "OUTSTANDING_IN_ARA_RECORD" if oid in ours["obligations"] else "CLOSED_IN_ARA_RECORD"
                            for oid in sorted(j.get("obligations", {}))},
            "from_record": {"refusals": sorted(ours["refusals"]), "obligations": sorted(ours["obligations"]),
                            "in_force": {op: i["set_sha256"] for op, i in sorted(in_force.items())},
                            "follow": record["follow"]}}
        self.recovered = {"reason": reason, "nonce": record["nonce"], "record_sha256": digest(record),
                          "issued_at": record["issued_at"], "applied_at": self.clock(), "accounted": accounted,
                          "replaced_record_sha256": digest(previous["record"]) if previous else None}
        return self.recovered

    def recover(self, envelope):
        """End the pending recovery with ARA's signed instance record answering its nonce."""
        with self.lock:
            if not self.recovery:
                raise ValueError("No recovery is pending")
            self.verify_record(envelope, self.recovery["nonce"], self.recovery["detected_at"])
            recovered = self.apply_record(envelope, self.recovery["reason"])
            self.recovery = None
            state = self.state()
        self.save(state)
        return recovered

    def enroll_from(self, envelope, nonce, since):
        """First-time enrollment against ARA's signed record of this instance (the caller records ENROLLED)."""
        with self.lock:
            if not self.unenrolled:
                raise ValueError("This bank instance is already enrolled")
            self.verify_record(envelope, nonce, since)
            return self.apply_record(envelope, "First-time enrollment")

    # ---- version and holds ------------------------------------------------------------------

    def percentage(self, package):
        return 0 if package["state"] == "ROLLED_BACK" else package["engine_percentage"]

    def routes(self, package):
        plan, share = package["plan"], self.percentage(package)
        return sorted({e for e, used in ((plan["current_engine"], share < 100), (plan["target_engine"], share > 0))
                       if used})

    def runnable(self, package, name):
        return all((artifact, op, name) in self.programs and not self.engines[artifact].retired
                   for artifact in self.routes(package) for op in package["binding"]["operation_scope"])

    def clock_fault(self, now):
        if self.package and now < self.package["issued_at"] - self.package["plan"]["max_clock_skew_seconds"]:
            return "Bank clock is earlier than ARA's latest signed package: operations are held"
        if now < self.clock_mark - CLOCK_TOLERANCE:
            return "Bank clock moved backwards: operations are held until it is corrected"
        return None

    def instance_hold(self, now):
        """Level 4 (whole instance): not enrolled, recovery pending, untrusted state or clock fault."""
        return (self.journal_problem or self.unenrolled or self.recovery_hold() or self.untrusted
                or self.clock_fault(now))

    def standing_for(self, operation):
        """A refusal from ARA's instance record of a release this instance has not installed, covering the
        operation (its authorization ended at the refusal), or None."""
        return next((s for _, s in sorted(self.standing.items()) if operation in s["operations"]), None)

    def standing_reason(self, standing):
        return (f"ARA refused release {standing['release_id']} to this instance in a signed answer "
                f"({standing['reason']}), shown outstanding in ARA's signed instance record: its authorization ended at "
                "the refusal: HOLD until ARA issues a package after it")

    def conflict_holds(self, operation, now):
        c = self.conflict
        return bool(c) and operation in c["scope"] and now >= c["effective_at"]

    def replacement(self, obligation, now):
        """The installed package of another release that binds a rule to this obligation and enforces its
        candidate rules now (verified at install), or None."""
        package = self.package
        if (not package or package["release_id"] == obligation["release_id"] or cancelled(package)
                or obligation["operation"] not in package["binding"]["operation_scope"]
                or not any(r["obligation_id"] == obligation["obligation_id"] and r["operation"] == obligation["operation"]
                           for r in package["binding"]["rules"])):
            return None
        if required(package, now, self.revoked) != "CANDIDATE" or not self.runnable(package, "candidate"):
            return None
        return {"release_id": package["release_id"], "generation": package["generation"],
                "package_sha256": digest(package), "state": package["state"],
                "activation_status": package["activation_status"]}

    def obligation_check(self, operation, now):
        """(held, met): the outstanding obligations of cancelled releases at this operation whose deadline has
        passed, each with the signed evidence its verdict rests on."""
        held, met = [], []
        for oid, item in sorted(self.obligations.items()):
            o, package = item["entry"], item["envelope"]["package"]
            if o["operation"] != operation or now < o["deadline"]:
                continue
            record = {"obligation_id": oid, "operation": operation, "deadline": o["deadline"],
                      "interpretation": o["interpretation"], "actions": o["actions"],
                      "previous_satisfies": o["previous_satisfies"], "analysis": o["reasons"],
                      "evidence": {"release_id": package["release_id"], "generation": package["generation"],
                                   "package_sha256": digest(package), "state": package["state"],
                                   "activation_status": package["activation_status"],
                                   "issued_at": package["issued_at"], "previous_sha256": o["previous_sha256"]},
                      "established_sha256": in_force_sha256(self.established_for([operation]))}
            replacement = self.replacement({**o, "release_id": package["release_id"]}, now)
            if replacement:
                met.append({**record, "verdict": "REPLACEMENT_ACTIVE", "replacement": replacement})
            elif o["previous_satisfies"] == "HOLDS" and self.still_in_force(package, operation):
                # Adding rules never removes a match, so ARA's analysis stays valid while every rule it
                # analysed is still in force (the analysed set is a subset of the established rules).
                met.append({**record, "verdict": "SATISFIED_BY_ESTABLISHED_RULES"})
            else:
                held.append({**record, "verdict": "HOLD"})
        return held, met

    def still_in_force(self, package, operation):
        analysed = set(identity([entry(p["operation"], p["document"], "BASELINE") for p in package["previous"]
                                 if p["operation"] == operation]))
        return analysed <= set(identity(self.established_for([operation])))

    def obligation_reason(self, held):
        o = held[0]
        why = ("ARA's signed analysis found they do not satisfy it" if o["previous_satisfies"] == "FAILS"
               else "ARA could not decide exactly that they satisfy it" if o["previous_satisfies"] == "ANALYSIS_LIMIT"
               else "they are no longer the rules ARA analysed")
        return (f"Obligation {o['obligation_id']} ({o['interpretation']['id']} v{o['interpretation']['version']}) is due; "
                f"its release {o['evidence']['release_id']} was cancelled and the bank's established rules remain "
                f"in force, but {why}; no verified replacement is active: HOLD")

    def enforcing(self, now=None, operation="payment.release"):
        now = self.clock() if now is None else now
        if (self.instance_hold(now) or self.conflict_holds(operation, now) or self.standing_for(operation)
                or self.obligation_check(operation, now)[0]):
            return "HOLD"
        if self.package is None or operation not in self.package["binding"]["operation_scope"] \
                or cancelled(self.package):
            return "BASELINE"
        version = required(self.package, now, self.revoked)
        if version != "HOLD" and not self.runnable(self.package, version.lower()):
            return "HOLD"
        return version

    def hold_reason(self, now, operation="payment.release"):
        package = self.package
        if self.instance_hold(now):
            return self.instance_hold(now)
        if self.conflict_holds(operation, now):
            return (f"Release {self.conflict['release_id']} is effective, but its previous rules do not match this "
                    "bank's rules, so its package was refused: HOLD")
        if self.standing_for(operation):
            return self.standing_reason(self.standing_for(operation))
        held = self.obligation_check(operation, now)[0]
        if held:
            return self.obligation_reason(held)
        if package["state"] == "SUSPENDED":
            return "Release suspended by ARA: compliance HOLD"
        if offline_until(package, self.revoked) <= now:
            if self.revoked:
                return (f"ARA refused this deployment in a signed answer ({self.revoked['reason']}): its offline "
                        "authorization ended at the refusal: HOLD")
            return (f"No contact with ARA within the approved offline grace period "
                    f"({package['plan']['offline_grace_seconds']:g} s after the command lease expired): HOLD")
        if now >= package["plan"]["effective_at"] and package["activation_status"] not in ("AUTHORIZED", "ACTIVE"):
            return "Effective time reached without rule activation authorization: HOLD"
        return "Engine cannot run the required rules: HOLD"

    # ---- decisions ----------------------------------------------------------------------------

    def problems_in(self, operation, rules, record):
        needed = set().union(*(fields_of(r["document"]["rule"]["conditions"]) for r in rules)) if rules else set()
        found = {}
        for name in sorted(needed):
            problem = input_problem(self.contract_for(operation, name), record.get(name), record)
            if problem:
                found[name] = problem
        return found

    def contract_for(self, operation, name):
        if self.package and operation in self.package["binding"]["operation_scope"]:
            for f in self.package["fields"]:
                if (f["operation"], f["field"]) == (operation, name):
                    return f
        return self.contract.get((operation, name))

    def _run(self, artifact, operation, name, record):
        started = time.perf_counter()
        try:
            matches = self.engines[artifact].run(self.programs[(artifact, operation, name)], record)
            return matches, (time.perf_counter() - started) * 1000, False
        except (ValueError, KeyError, TypeError, RuntimeError, EngineUnavailable):
            return [], (time.perf_counter() - started) * 1000, True

    def _reference(self, operation, name, record):
        result = []
        for r in self.sets[(operation, name)]:
            evaluation = reference_evaluate(r["document"], record)
            if evaluation.matched:
                result.append((r["rule_id"], r["version"], evaluation.actions))
        return result

    def decide(self, operation, record, key):
        """The bank-local decision for one operation. Never raises for a regulatory reason and never calls ARA."""
        with self.lock:
            record = copy.deepcopy(record)
            result = self._decide(operation, record, key)
            if not self.clock_fault(self.clock()):
                self.clock_mark = max(self.clock_mark, self.clock())
        return result

    def flush_mark(self):
        """Persist the clock high-water mark at most every CLOCK_SAVE seconds, so a restart detects a
        clock moved backwards without writing state on every operation."""
        with self.lock:
            if self.clock_mark - self.mark_saved < CLOCK_SAVE:
                return
            self.mark_saved = self.clock_mark
            state = self.state()
        self.save(state)

    def hold_scope(self, operation, level, scope=None):
        """What this HOLD covers: one operation instance, the declared release HOLD scope (whole operations,
        D6), or every operation of this bank instance."""
        if level == "OPERATION":
            return {"covers": "THIS_OPERATION_INSTANCE", "operations": [operation], "narrower_predicate": None}
        if level == "INSTANCE":
            return {"covers": "EVERY_OPERATION_OF_THIS_INSTANCE", "operations": sorted(SUPPORTED),
                    "narrower_predicate": None}
        return {"covers": "DECLARED_RELEASE_HOLD_SCOPE", "narrower_predicate": None, **(scope or {})}

    def _hold(self, operation, level, reason, scope=None, **extra):
        package = self.package or {}
        if level == "RELEASE" and scope is None and package:
            declared = package["binding"]["hold_scope"]
            scope = {"operations": declared["operations"], "basis": declared["basis"],
                     "declared_by": {"release_id": package["release_id"], "generation": package["generation"],
                                     "package_sha256": digest(package)}}
        return {"operation": operation, "outcome": "HOLD", "enforced": "HOLD",
                "hold": {"level": level, "reason": reason, "scope": self.hold_scope(operation, level, scope)},
                "reason": reason, "release_id": package.get("release_id"), "generation": package.get("generation"),
                "release_state": package.get("state"), "rules": [], "matched": [], "alerts": [], "crel": True,
                "mode": "PRISM" if package else "BASELINE", **extra}

    def _result(self, operation, enforced, rules, matches, artifact, reason, **extra):
        package = self.package or {}
        return {"operation": operation, "outcome": outcome_of(matches), "enforced": enforced, "hold": None,
                "engine": artifact, "reason": reason, "release_id": package.get("release_id"),
                "generation": package.get("generation"), "release_state": package.get("state"),
                "rules": [{k: r[k] for k in ("rule_id", "version", "sha256", "source")} for r in rules],
                "matched": [{"rule_id": i, "version": v, "actions": a} for i, v, a in matches],
                "alerts": alerts_of(matches), "crel": True, "mode": "PRISM" if package else "BASELINE", **extra}

    def _decide(self, operation, record, key):
        now = self.clock()
        if self.instance_hold(now):
            return self._hold(operation, "INSTANCE", self.hold_reason(now, operation))
        if self.conflict_holds(operation, now):
            c = self.conflict
            return self._hold(operation, "RELEASE", self.hold_reason(now, operation), scope={
                "operations": c["scope"], "basis": "refused package's operation scope",
                "declared_by": {"release_id": c["release_id"], "generation": c["generation"]}})
        standing = self.standing_for(operation)
        if standing:
            return self._hold(operation, "RELEASE", self.standing_reason(standing), scope={
                "operations": standing["operations"], "basis": "refused release's operation scope (ARA's instance record)",
                "declared_by": {"release_id": standing["release_id"], "refusal_sha256": standing["refusal_sha256"],
                                "record_sha256": digest(self.record["record"])}})
        held, met = self.obligation_check(operation, now)
        obligations = {"obligations": held + met} if held or met else {}
        package = self.package
        if package is None or operation not in package["binding"]["operation_scope"] or cancelled(package):
            if held:
                o = held[0]
                return self._hold(operation, "RELEASE", self.obligation_reason(held), scope={
                    "operations": [operation], "basis": f"obligation {o['obligation_id']} due; release "
                                                        f"{o['evidence']['release_id']} cancelled",
                    "declared_by": {k: o["evidence"][k] for k in ("release_id", "generation", "package_sha256")}},
                    **obligations)
            return {**self._established(operation, record), **obligations}
        s, plan = self.stats, package["plan"]
        version = required(package, now, self.revoked)
        if version != "HOLD" and not self.runnable(package, version.lower()):
            version = "ENGINE"
        artifact = plan["target_engine"] if bucket(key) < self.percentage(package) else plan["current_engine"]
        target = artifact == plan["target_engine"] and plan["engine_upgrade"]
        enforced_set = "candidate" if version == "CANDIDATE" else "previous"
        previous_problems = self.problems_in(operation, self.sets[(operation, "previous")], record)
        shadow_problems = self.problems_in(operation, self.sets[(operation, "candidate")], record)
        live_problems = shadow_problems if enforced_set == "candidate" else previous_problems
        shadow = {"engine": artifact, "complete": not shadow_problems}
        previous = candidate = None
        if shadow_problems:
            s["shadow_incomplete"] += 1  # never compared, never enforced; a fresh evidence window starts
            s["window"] = {"started_at": now, "samples": 0, "engine_samples": 0, "current_engine_samples": 0}
            shadow["incomplete_fields"] = shadow_problems
        window = s["window"]
        if not previous_problems:
            previous = self._run(artifact, operation, "previous", record)
        if not live_problems:
            s["engine_samples" if target else "current_engine_samples"] += 1
            if not shadow_problems:
                window["engine_samples" if target else "current_engine_samples"] += 1
        if not shadow_problems:
            candidate = self._run(artifact, operation, "candidate", record)
            expected = self._reference(operation, "candidate", record)
            hits, ms, failed = candidate
            s["shadow_samples"] += 1
            window["samples"] += 1
            s["shadow_errors"] += failed
            s["shadow_correctness_failures"] += not failed and hits != expected
            candidate_outcome = "HOLD" if failed else outcome_of(hits)
            s["candidate_outcomes"][candidate_outcome] += 1
            s["shadow_ms"] = (s["shadow_ms"] + [ms])[-WINDOW:]
            shadow["candidate_outcome"] = candidate_outcome
            if previous is not None and not previous[2]:
                shadow["previous_outcome"] = outcome_of(previous[0])
                s["shadow_differences"] += not failed and candidate_outcome != shadow["previous_outcome"]
        if target and previous is not None:  # health and equivalence of the engine being migrated to
            checks = [("previous", previous)] + ([("candidate", candidate)] if candidate else [])
            s["engine_errors"] += any(r[2] for _, r in checks)
            s["baseline_mismatches"] += any(not r[2] and r[0] != self._reference(operation, n, record)
                                            for n, r in checks)
            s["engine_ms"] = (s["engine_ms"] + [(candidate if version == "CANDIDATE" and candidate else previous)[1]])[-WINDOW:]
        if held and version not in ("HOLD", "ENGINE"):
            version = "OBLIGATION"  # a cancelled release's obligation is due and nothing in force meets it
        if version in ("HOLD", "ENGINE", "OBLIGATION"):
            s["enforced"]["HOLD"] += 1
            reason = {"HOLD": lambda: self.hold_reason(now, operation), "OBLIGATION": lambda: self.obligation_reason(held),
                      "ENGINE": lambda: "Engine cannot run the required rules: HOLD"}[version]()
            return self._hold(operation, "RELEASE", reason, engine=artifact, required=version, shadow=shadow,
                              **obligations)
        if live_problems:
            s["enforced"]["HOLD"] += 1
            s["incomplete_input_holds"] += 1
            return self._hold(operation, "OPERATION", "INCOMPLETE_INPUT: " + "; ".join(
                f"{k} {v}" for k, v in live_problems.items()), engine=artifact, required=version,
                incomplete_fields=live_problems, shadow=shadow)
        matches, _, failed = previous if enforced_set == "previous" else candidate
        if failed:
            s["enforced"]["HOLD"] += 1
            return self._hold(operation, "OPERATION", f"{artifact} could not execute the required "
                              f"{version.lower()} rules: held", engine=artifact, required=version, shadow=shadow)
        s["enforced"][version] += 1
        return self._result(operation, version, self.sets[(operation, enforced_set)], matches, artifact,
                            "Enforced " + ("the new rules" if version == "CANDIDATE" else "the previous rules")
                            + " by the bank's Central Regulatory Enforcement Layer", required=version, shadow=shadow,
                            **obligations)

    def _established(self, operation, record):
        """Outside any installed release: the bank's established rules for this operation."""
        rules = self.established_for([operation])
        problems = self.problems_in(operation, rules, record)
        if problems:
            return self._hold(operation, "OPERATION", "INCOMPLETE_INPUT: " + "; ".join(
                f"{k} {v}" for k, v in problems.items()), incomplete_fields=problems)
        engine = next(e for e in self.engines.values() if not e.retired)
        fingerprint = digest(identity(rules))
        if (engine.artifact, operation, fingerprint) not in self.baseline_programs:
            self.baseline_programs[(engine.artifact, operation, fingerprint)] = engine.compile(
                [r["document"] for r in rules])
        try:
            matches = engine.run(self.baseline_programs[(engine.artifact, operation, fingerprint)], record)
        except (ValueError, KeyError, TypeError, RuntimeError, EngineUnavailable):
            return self._hold(operation, "OPERATION", f"{engine.artifact} could not execute the established rules: held",
                              engine=engine.artifact)
        result = self._result(operation, "BASELINE", rules, matches, engine.artifact,
                              "Enforced the bank's established rules (no release covers this operation)")
        return {**result, "mode": "BASELINE", "release_id": None, "generation": None, "release_state": None}

    def in_force(self, now=None):
        """{operation: hash of the rule set this instance enforces now} for every supported operation it does
        not hold (what ARA records at LIVE)."""
        now = self.clock() if now is None else now
        result = {}
        for op in SUPPORTED:
            version = self.enforcing(now, op)
            if version == "HOLD":
                continue
            rules = (self.sets[(op, version.lower())] if version in ("PREVIOUS", "CANDIDATE")
                     else self.established_for([op]))
            result[op] = in_force_sha256(rules)
        return result

    # ---- evidence for ARA ---------------------------------------------------------------------

    def report(self):
        with self.lock:
            if self.package is None:
                raise ValueError("No deployment installed")
            since = self.stats["started_at"]
        bypassed = self.bypass_check(since)
        with self.lock:
            package, s, now = self.package, self.stats, self.clock()
            plan, routes = package["plan"], self.routes(package)
            target = self.engines.get(plan["target_engine"])
            s["sequence"] += 1
            window = s["window"]
            report = {
                "instance_id": self.instance_id, "deployment_hash": package["deployment_hash"],
                "generation": package["generation"], "sequence": s["sequence"], "observed_at": now,
                "engine_artifact": plan["target_engine"] if target and not target.retired else plan["current_engine"],
                "engine_percentage": package["engine_percentage"],
                "package_ready": package["expires_at"] > now and not self.untrusted and bool(self.sets),
                "compatible": self.runnable(package, "previous") and self.runnable(package, "candidate"),
                "enforcement_unbypassable": bypassed == 0,
                "fallback_ready": plan["hold_permitted"] and all(op in SUPPORTED for op in package["binding"]["operation_scope"]),
                "clock_skew_seconds": self.skew,
                "shadow_samples": s["shadow_samples"], "shadow_errors": s["shadow_errors"],
                "shadow_differences": s["shadow_differences"],
                "candidate_outcomes": {a: n for a, n in s["candidate_outcomes"].items() if n},
                "shadow_correctness_failures": s["shadow_correctness_failures"], "shadow_p95_ms": p95(s["shadow_ms"]),
                "shadow_incomplete": s["shadow_incomplete"], "incomplete_input_holds": s["incomplete_input_holds"],
                "window_started_at": window["started_at"], "window_samples": window["samples"],
                "window_engine_samples": window["engine_samples"],
                "window_current_engine_samples": window["current_engine_samples"],
                "engine_samples": s["engine_samples"], "current_engine_samples": s["current_engine_samples"],
                "engine_errors": s["engine_errors"], "baseline_mismatches": s["baseline_mismatches"],
                "engine_p95_ms": p95(s["engine_ms"]),
                "test_failures": sum(self.test_failures.get(a, 1) for a in routes),
                "enforced": {"BASELINE": "PREVIOUS"}.get(self.enforcing(now), self.enforcing(now)),
                "retired_engines": sorted(a for a, e in self.engines.items() if e.retired),
                "in_force": self.in_force(now)}
            state = self.state()
        self.save(state)
        return report

    def acknowledge(self, generation, sequence, ara_state):
        with self.lock:
            self.acknowledged = {"generation": generation, "sequence": sequence, "state": ara_state}
            state = self.state()
        self.save(state)

    # ---- engine retirement ----------------------------------------------------------------------

    def retirement_blockers(self, artifact):
        package, now = self.package, self.clock()
        if package is None:
            return ["No deployment installed"]
        plan, s, ack = package["plan"], self.stats, self.acknowledged or {}
        engine = self.engines.get(artifact)
        reasons = []
        if not engine or engine.retired:
            reasons.append(f"{artifact} is not an active engine")
        if not plan["engine_upgrade"] or artifact != plan["current_engine"]:
            reasons.append("Only the current engine of an engine upgrade can be retired")
        if package["state"] != "LIVE" or package["activation_status"] not in ("AUTHORIZED", "ACTIVE"):
            reasons.append("The release must be LIVE with rule activation complete")
        if package["expires_at"] <= now:
            reasons.append("Command lease expired: engine routing and retirement are frozen until ARA renews it")
        if package["engine_percentage"] != 100:
            reasons.append("Engine migration has not reached 100%")
        if s["current_engine_samples"]:
            reasons.append("The current engine still received traffic in this command generation")
        if s["engine_samples"] < RETIRE_MIN_SAMPLES:
            reasons.append(f"Fewer than {RETIRE_MIN_SAMPLES} operations measured on {plan['target_engine']}")
        if s["engine_errors"] or s["baseline_mismatches"] or s["shadow_errors"] or s["shadow_correctness_failures"]:
            reasons.append(f"{plan['target_engine']} health or equivalence failed")
        if ack.get("generation") != package["generation"] or ack.get("state") != "LIVE":
            reasons.append("ARA has not accepted a LIVE report for this command generation")
        return reasons

    def retire(self, artifact):
        with self.lock:
            blockers = self.retirement_blockers(artifact)
            if blockers:
                raise ValueError("; ".join(blockers))
            self.engines[artifact].retired = True
            self.programs = {k: v for k, v in self.programs.items() if k[0] != artifact}
            state = self.state()
        self.save(state)
        return self.status()

    # ---- historical backtesting (separate from live shadow testing; never touches counters) -----

    def backtest(self, operation, records, artifact=None):
        with self.lock:
            if self.package is None or operation not in self.package["binding"]["operation_scope"]:
                raise ValueError("Install a signed deployment covering this operation before backtesting it")
            package = self.package
            artifact = artifact or package["plan"]["target_engine"]
            engine = self.engines.get(artifact)
            programs = {n: self.programs.get((artifact, operation, n)) for n in SETS}
            if not engine or engine.retired or None in programs.values():
                raise ValueError(f"{artifact} cannot run this deployment")
            sets = {n: self.sets[(operation, n)] for n in SETS}
        counts = {n: {a: 0 for a in OUTCOMES} for n in SETS}
        differences = newly_blocked = errors = incomplete = 0
        started = time.perf_counter()
        for record in records:
            if any(self.problems_in(operation, sets[n], record) for n in SETS):
                incomplete += 1
                continue
            try:
                before, after = (outcome_of(engine.run(programs[n], record)) for n in SETS)
            except (ValueError, KeyError, TypeError, RuntimeError, EngineUnavailable):
                errors += 1
                continue
            counts["previous"][before] += 1
            counts["candidate"][after] += 1
            differences += before != after
            newly_blocked += after == "BLOCK" and before != "BLOCK"
        return {"release_id": package["release_id"], "generation": package["generation"], "operation": operation,
                "engine": artifact, "records": len(records), "evaluated": sum(counts["candidate"].values()),
                "incomplete": incomplete, "errors": errors, "previous": counts["previous"],
                "candidate": counts["candidate"], "differences": differences, "newly_blocked": newly_blocked,
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 1), "ran_at": self.clock()}

    # ---- views --------------------------------------------------------------------------------

    def rules(self, operation="payment.release"):
        with self.lock:
            enforcing = self.enforcing(operation=operation)
            view = lambda rules: [{k: r[k] for k in ("rule_id", "version", "sha256", "source")}
                                  | {"name": r["document"]["rule"]["metadata"]["name"],
                                     "priority": r["document"]["rule"]["metadata"].get("priority")} for r in rules]
            if self.package is None or operation not in self.package["binding"]["operation_scope"]:
                return {"operation": operation, "enforcing": enforcing, "sets": {"established": view(
                    self.established_for([operation]))}}
            return {"operation": operation, "enforcing": enforcing,
                    "sets": {n: view(self.sets[(operation, n)]) for n in SETS}}

    def status(self):
        with self.lock:
            now, package = self.clock(), self.package
            engines = {a: {**e.describe(), "role": "idle"} for a, e in self.engines.items()}
            enforcing = self.enforcing(now)
            base = {"instance_id": self.instance_id, "tenant": self.tenant, "pinned_key": valid_key(self.public_key),
                    "installed": package is not None, "untrusted": self.untrusted, "conflict": self.conflict,
                    "adoptable": self.adoptable(),
                    "established": {"source": self.established["source"], "release_id": self.established["release_id"],
                                    "rules": identity(self.established["rules"]),
                                    "evidence": {op: {"kind": i["kind"], "release_id": i["envelope"]["package"]["release_id"],
                                                      "generation": i["envelope"]["package"]["generation"],
                                                      "package_sha256": digest(i["envelope"]["package"])}
                                                 for op, i in sorted(self.established.get("evidence", {}).items())}},
                    "in_force": self.in_force(now),
                    "obligations": dict(zip(("held", "met"), self.obligation_check("payment.release", now))) | {
                        "outstanding": [{"obligation_id": oid, "deadline": i["entry"]["deadline"],
                                         "operation": i["entry"]["operation"],
                                         "previous_satisfies": i["entry"]["previous_satisfies"],
                                         "release_id": i["envelope"]["package"]["release_id"]}
                                        for oid, i in sorted(self.obligations.items())]},
                    "hold_reason": self.hold_reason(now) if enforcing == "HOLD" else None,
                    "enforcing": enforcing, "engines": list(engines.values()), "now": now,
                    "enforcement_points": ENFORCEMENT_POINTS, "open_decisions": OPEN_DECISIONS,
                    "enrollment": {"enrolled": self.enrollment, "not_enrolled": self.unenrolled,
                                   "journal_problem": self.journal_problem,
                                   "recovery": self.recovery, "recovered": self.recovered,
                                   "record_sha256": digest(self.record["record"]) if self.record else None,
                                   "journal": {k: (self.journal or {}).get(k) for k in ("length", "head", "problem")},
                                   "commitments": self.commitments()},
                    "standing_refusals": [{k: v for k, v in s.items() if k != "envelope"}
                                          for _, s in sorted(self.standing.items())]}
            if package is None:
                return base
            plan, s = package["plan"], self.stats
            for artifact, engine in engines.items():
                roles = [r for r, a in (("current", plan["current_engine"]), ("target", plan["target_engine"]))
                         if a == artifact]
                engine.update(role=" / ".join(roles) or "idle", serving=artifact in self.routes(package),
                              compatible=all((artifact, op, n) in self.programs for op in package["binding"]["operation_scope"]
                                             for n in SETS),
                              problems={"/".join(k[1:]): v for k, v in self.problems.items() if k[0] == artifact},
                              test_failures=self.test_failures.get(artifact))
            routed = s["engine_samples"] + s["current_engine_samples"]
            return {**base, "engines": list(engines.values()),
                    "release_id": package["release_id"], "generation": package["generation"],
                    "state": package["state"], "activation_status": package["activation_status"],
                    "operation_scope": package["binding"]["operation_scope"],
                    "issued_at": package["issued_at"], "expires_at": package["expires_at"],
                    "expired": package["expires_at"] <= now, "effective_at": plan["effective_at"],
                    "authorization": ("REFUSED" if self.revoked and offline_until(package, self.revoked) <= now
                                      else "COMMAND_LEASE" if package["expires_at"] > now
                                      else "OFFLINE_GRACE" if offline_until(package, self.revoked) > now
                                      else "EXPIRED"),
                    "hold_scope": package["binding"]["hold_scope"],
                    "offline_grace_seconds": plan["offline_grace_seconds"],
                    "offline_until": offline_until(package, self.revoked), "revoked": self.revoked,
                    "hold_permitted": plan["hold_permitted"], "engine_upgrade": plan["engine_upgrade"],
                    "current_engine": plan["current_engine"], "target_engine": plan["target_engine"],
                    "authorized_percentage": package["engine_percentage"], "routing_percentage": self.percentage(package),
                    "measured": {"routed": routed, "target": s["engine_samples"], "current": s["current_engine_samples"],
                                 "target_percentage": round(100 * s["engine_samples"] / routed, 1) if routed else None},
                    "shadow": {k: s[k] for k in ("shadow_samples", "shadow_incomplete", "incomplete_input_holds",
                                                 "shadow_errors", "shadow_differences", "shadow_correctness_failures")}
                    | {"candidate_outcomes": s["candidate_outcomes"], "p95_ms": p95(s["shadow_ms"]),
                       "window": s["window"]},
                    "health": {"engine_errors": s["engine_errors"], "baseline_mismatches": s["baseline_mismatches"],
                               "p95_ms": p95(s["engine_ms"])},
                    "enforced_counts": s["enforced"], "sequence": s["sequence"], "acknowledged": self.acknowledged,
                    "clock_skew_seconds": self.skew,
                    "retirement": {"artifact": plan["current_engine"],
                                   "retired": bool(self.engines.get(plan["current_engine"])
                                                   and self.engines[plan["current_engine"]].retired),
                                   "blockers": self.retirement_blockers(plan["current_engine"])}
                    if plan["engine_upgrade"] else None}
