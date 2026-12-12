"""Reproducible synthetic historical samples (payment.release inputs) for independent backtesting.

36,000 labelled SYNTHETIC_HISTORICAL_SAMPLE rows over the 90 days 2026-09-02 .. 2026-11-30 (IST), generated from a
fixed seed and reference date. They are inputs to evaluate, never payments: no account, balance or ledger posting.

Every choice is an integer derived from sha256(seed|index|key), so the output does not depend on the Python version,
the platform or any random-number library. The canonical checksum is bank_repository.historical.dataset_sha256.

  python deploy/bank/historical_samples.py              # summary and checksum (no database)
  python deploy/bank/historical_samples.py --write F    # canonical lines to a file
"""
import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from bank_repository.historical import canonical_line, dataset_sha256  # noqa: E402

GENERATOR_VERSION = "1"
SEED = 20261130
REFERENCE_DATE = date(2026, 11, 30)  # the last day of the window
DAYS = 90
ROWS = 36000
DATASET_ID = "HIST-90D-20261130-S20261130"
IST = timezone(timedelta(hours=5, minutes=30))

# Weights are integers (out of the stated total); each choice is `pick(weights, draw)`.
CHANNELS = (("MOBILE", 4500), ("INTERNET", 2500), ("BRANCH", 1200), ("ATM", 800), ("API", 1000))
DOMESTIC_RAILS = {  # not UPI-only: every rail of the contract appears
    "MOBILE": (("UPI", 5800), ("IMPS", 3000), ("NEFT", 900), ("INTERNAL", 300)),
    "INTERNET": (("NEFT", 3600), ("IMPS", 2500), ("UPI", 1900), ("RTGS", 1500), ("INTERNAL", 500)),
    "BRANCH": (("NEFT", 3500), ("RTGS", 2500), ("CASH", 2200), ("IMPS", 1200), ("INTERNAL", 600)),
    "ATM": (("CASH", 7500), ("IMPS", 2000), ("INTERNAL", 500)),
    "API": (("UPI", 3000), ("IMPS", 3000), ("NEFT", 2000), ("RTGS", 1200), ("INTERNAL", 800))}
INTERNATIONAL_CHANNELS = (("INTERNET", 5500), ("BRANCH", 2500), ("API", 2000))
INTERNATIONAL_CURRENCIES = (("USD", 4500), ("EUR", 2500), ("GBP", 1500), ("AED", 1000), ("SGD", 500))
INTERNATIONAL_PER_10000 = 800
SCREENING = (("CLEAR", 8200), ("PENDING", 700), ("NOT_STARTED", 600), ("HIT", 500))
SEGMENT = (("RETAIL", 7000), ("SME", 3000))
KYC = (("FULL", 8800), ("MINIMUM", 600), ("PENDING", 400), ("EXPIRED", 200))
PAN_VERIFIED_PER_10000, NEW_PAYEE_PER_10000 = 9000, 1500
AMOUNT_BANDS = (  # (low paise, high paise, weight): INR 100-5,000 ... 2,000,000-10,000,000
    (10_000, 500_000, 3000), (500_000, 2_500_000, 2800), (2_500_000, 7_000_000, 2000),
    (7_000_000, 10_000_000, 1000), (10_000_000, 50_000_000, 800), (50_000_000, 200_000_000, 350),
    (200_000_000, 1_000_000_000, 50))
# Around the two mobile-transfer caps (INR 75,000 and 100,000; D12) and the paise either side of each.
BAND_OPTIONS = tuple(((low, high), weight) for low, high, weight in AMOUNT_BANDS)
BOUNDARY_AMOUNTS_PAISE = (7_499_999, 7_500_000, 7_500_001, 9_999_999, 10_000_000, 10_000_001)
BOUNDARY_EVERY = 25  # every 25th sample is a threshold-boundary case (4 %)
DAY_WEIGHTS = {0: 1000, 1: 1000, 2: 1000, 3: 1000, 4: 1100, 5: 650, 6: 500}  # Monday=0
HOUR_WEIGHTS = (10, 6, 4, 3, 3, 5, 12, 25, 50, 80, 100, 110, 100, 90, 95, 100, 110, 105, 90, 70, 50, 35, 25, 15)  # IST

PARAMETERS = {
    "channels": CHANNELS, "domestic_rails": DOMESTIC_RAILS, "international_per_10000": INTERNATIONAL_PER_10000,
    "international_channels": INTERNATIONAL_CHANNELS, "international_currencies": INTERNATIONAL_CURRENCIES,
    "screening": SCREENING, "segment": SEGMENT, "kyc": KYC, "pan_verified_per_10000": PAN_VERIFIED_PER_10000,
    "new_payee_per_10000": NEW_PAYEE_PER_10000, "amount_bands_paise": AMOUNT_BANDS,
    "boundary_amounts_paise": BOUNDARY_AMOUNTS_PAISE, "boundary_every": BOUNDARY_EVERY, "day_weights": DAY_WEIGHTS,
    "hour_weights_ist": HOUR_WEIGHTS, "draw": "sha256(seed|index|key) as an integer; no random-number library"}


def draw(seed, index, key):
    return int.from_bytes(hashlib.sha256(f"{seed}|{index}|{key}".encode()).digest()[:8], "big")


def pick(options, value):
    total = sum(w for _, w in options)
    point = value % total
    for name, weight in options:
        if point < weight:
            return name
        point -= weight
    raise AssertionError("unreachable")


def per_day(rows, days, reference):
    """Samples per day: weekday weights, exact total (largest remainder, ties to the earlier day)."""
    dates = [reference - timedelta(days=days - 1 - i) for i in range(days)]
    weights = [DAY_WEIGHTS[d.weekday()] for d in dates]
    total = sum(weights)
    counts = [rows * w // total for w in weights]
    order = sorted(range(days), key=lambda i: (-(rows * weights[i] % total), i))
    for i in order[:rows - sum(counts)]:
        counts[i] += 1
    return dates, counts


def generate(rows=ROWS, days=DAYS, reference=REFERENCE_DATE, seed=SEED):
    dates, counts = per_day(rows, days, reference)
    draft, index = [], 0
    for day, count in zip(dates, counts):
        for _ in range(count):
            hour = pick(tuple((h, w) for h, w in enumerate(HOUR_WEIGHTS)), draw(seed, index, "hour"))
            second = draw(seed, index, "second") % 3600
            moment = datetime(day.year, day.month, day.day, hour, tzinfo=IST) + timedelta(seconds=second)
            draft.append((moment.astimezone(timezone.utc), index))
            index += 1
    draft.sort()  # by time, ties by index: sample_no follows time
    out = []
    for number, (moment, i) in enumerate(draft, 1):
        boundary = i % BOUNDARY_EVERY == 0
        international = not boundary and draw(seed, i, "scope") % 10000 < INTERNATIONAL_PER_10000
        if international:
            channel, rail = pick(INTERNATIONAL_CHANNELS, draw(seed, i, "channel")), "SWIFT"
            currency = pick(INTERNATIONAL_CURRENCIES, draw(seed, i, "currency"))
        else:
            channel = ("MOBILE" if draw(seed, i, "boundary-channel") % 6 else "INTERNET") if boundary else pick(
                CHANNELS, draw(seed, i, "channel"))
            rail = pick(DOMESTIC_RAILS[channel], draw(seed, i, "rail"))
            currency = "INR"
        if boundary:
            amount = BOUNDARY_AMOUNTS_PAISE[(i // BOUNDARY_EVERY) % len(BOUNDARY_AMOUNTS_PAISE)]
        else:
            low, high = pick(BAND_OPTIONS, draw(seed, i, "band"))
            amount = low + draw(seed, i, "amount") % (high - low)
        out.append({
            "sample_no": number, "occurred_at": moment, "amount_paise": amount,
            "sample_kind": "THRESHOLD_BOUNDARY" if boundary else "ORDINARY",
            "payments.currency": currency, "payments.origin_channel": channel, "payments.rail": rail,
            "payments.transaction_scope": "INTERNATIONAL" if international else "DOMESTIC",
            "payments.screening_result": pick(SCREENING, draw(seed, i, "screening")),
            "payments.new_payee": draw(seed, i, "payee") % 10000 < NEW_PAYEE_PER_10000,
            "customers.segment": pick(SEGMENT, draw(seed, i, "segment")),
            "customers.kyc_status": pick(KYC, draw(seed, i, "kyc")),
            "customers.pan_verified": draw(seed, i, "pan") % 10000 < PAN_VERIFIED_PER_10000})
    return out


def provenance(rows, dataset_id=DATASET_ID, seed=SEED, reference=REFERENCE_DATE):
    """The dataset's provenance row (bank.historical_datasets), computed from the rows themselves."""
    days = sorted({r["occurred_at"].astimezone(IST).date() for r in rows})
    return {"dataset_id": dataset_id, "generator_version": GENERATOR_VERSION, "seed": seed,
            "reference_date": reference, "date_from": days[0], "date_to": days[-1], "row_count": len(rows),
            "sha256": dataset_sha256(rows), "parameters": json.loads(json.dumps(PARAMETERS))}


def coverage(rows):
    tally = lambda key: dict(sorted(Counter(r[key] for r in rows).items()))  # noqa: E731
    boundary = [r for r in rows if r["sample_kind"] == "THRESHOLD_BOUNDARY"]
    return {"rows": len(rows), "days": len({r["occurred_at"].astimezone(IST).date() for r in rows}),
            "channel": tally("payments.origin_channel"), "rail": tally("payments.rail"),
            "scope": tally("payments.transaction_scope"), "screening": tally("payments.screening_result"),
            "kyc": tally("customers.kyc_status"), "pan_verified": tally("customers.pan_verified"),
            "new_payee": tally("payments.new_payee"), "segment": tally("customers.segment"),
            "currency": tally("payments.currency"), "sample_kind": tally("sample_kind"),
            "boundary_amounts_paise": dict(sorted(Counter(r["amount_paise"] for r in boundary).items())),
            "amount_inr_min_max": [min(r["amount_paise"] for r in rows) / 100, max(r["amount_paise"] for r in rows) / 100]}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", type=Path)
    args = parser.parse_args(argv)
    rows = generate()
    if args.write:
        args.write.write_text("".join(canonical_line(r) + "\n" for r in rows))
    print(json.dumps({"provenance": {k: v for k, v in provenance(rows).items() if k != "parameters"},
                      "coverage": coverage(rows)}, indent=2, default=str))


if __name__ == "__main__":
    main()
