"""Canonical checksum of a sealed historical sample dataset (bank migration 010).

A historical sample is a labelled synthetic payment.release INPUT: not a payment, with no account, balance effect or
ledger posting. The dataset checksum is sha256 over one canonical JSON line per sample, ordered by sample_no. The
generator (deploy/bank/historical_samples.py), the loader and the bank-side verification all use this one function;
a consumer that re-verifies a dataset must compute the identical bytes.
"""
import hashlib
import json
from datetime import timezone

OPERATION = "payment.release"
VIEW = "bank.historical_payment_release_inputs"
LABEL = "SYNTHETIC_HISTORICAL_SAMPLE"
# Contracted columns of a sample, in the order of its canonical line.
CANONICAL_FIELDS = ("payments.currency", "payments.origin_channel", "payments.rail", "payments.transaction_scope",
                    "payments.screening_result", "payments.new_payee", "customers.segment", "customers.kyc_status",
                    "customers.pan_verified")


def canonical_line(row):
    stamp = row["occurred_at"].astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return json.dumps([row["sample_no"], stamp, row["amount_paise"], *(row[f] for f in CANONICAL_FIELDS),
                       row["sample_kind"]], separators=(",", ":"), ensure_ascii=True)


def dataset_sha256(rows):
    digest = hashlib.sha256()
    for row in rows:  # rows must be in sample_no order
        digest.update(canonical_line(row).encode() + b"\n")
    return digest.hexdigest()
