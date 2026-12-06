"""Submit one unchanged RIA fixture through the signed local console path."""
import argparse
import json
import os
from collections import Counter
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
BASE = os.getenv("CMA_CONSOLE_BASE", "http://127.0.0.1:8002/api/console")


def read(url):
    with urlopen(url, timeout=30) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=("c1", "ria_v3", "multidomain_synthetic_v3", "c1_sebi_synthetic_v3"))
    args = parser.parse_args()
    source_path = ROOT / "data" / "ria_inputs" / (args.source + ".json")
    raw = source_path.read_bytes()
    source = json.loads(raw)
    before = read(BASE + "/tasks?inbox=true")["total"]
    request = Request(BASE + "/tasks", data=raw,
        headers={"Content-Type": "application/json", "Origin": "http://127.0.0.1:5173"},
        method="POST")
    with urlopen(request, timeout=600) as response:
        receipt = json.load(response)
    task_id = receipt["task_id"]
    detail = read(BASE + "/tasks/" + task_id)
    result = detail["result"]
    if read(BASE + "/tasks?inbox=true")["total"] < before + 1:
        raise AssertionError("Upload was not persisted in the tenant task list")
    if [item["obligation_id"] for item in result["obligations"]] != [
        item["obligation_id"] for item in source["obligations"]]:
        raise AssertionError("Result obligation IDs differ from original RIA input")
    if result["approval"]["status"] != "PENDING":
        raise AssertionError("Unexpected owner approval state")
    if args.source in ('multidomain_synthetic_v3', 'c1_sebi_synthetic_v3'):
        expected = ({'DEV-LIVE-FULL-KYC': 'FULL',
                    'DEV-LIVE-PARTIAL-AML': 'PARTIAL',
                    'DEV-LIVE-NEW-KYC': 'NEW',
                    'DEV-LIVE-REVIEW-CARDS': 'HUMAN_REVIEW'}
                    if args.source == 'multidomain_synthetic_v3' else
                    {'DEV-C1-SEBI-FULL-DEMAT': 'FULL',
                     'DEV-C1-SEBI-PARTIAL-ASBA': 'PARTIAL',
                     'DEV-C1-SEBI-NEW-NOTE-FEATURE': 'NEW',
                     'DEV-C1-SEBI-REVIEW-AMBIGUOUS': 'HUMAN_REVIEW'})
        actual = {item['obligation_id']: item['classification']
                  for item in result['obligations']}
        if actual != expected:
            raise AssertionError(f'Live classifications differ from fixture assertions: {actual}')
        for item in result['obligations']:
            if item['classification'] == 'NEW' and not item['retrieval_completeness'].get(
                    'declared_scope', '').startswith('SYNTHETIC_DEVELOPMENT_ONLY:'):
                raise AssertionError('NEW lacks scoped synthetic inventory proof')
        if args.source == 'c1_sebi_synthetic_v3':
            by_id = {item['obligation_id']: item for item in result['obligations']}
            if not any(x['source_id'] == 'DEV-C1SEBI-SECURITISATION-DEMAT-POL'
                       for x in by_id['DEV-C1-SEBI-FULL-DEMAT']['matched_policies']):
                raise AssertionError('FULL lacks the expected fictional policy evidence')
            if 'MISSING_CONDITION' not in {x['gap_type'] for x in
                    by_id['DEV-C1-SEBI-PARTIAL-ASBA']['identified_gaps']}:
                raise AssertionError('PARTIAL lacks the missing-condition gap')
            new = by_id['DEV-C1-SEBI-NEW-NOTE-FEATURE']
            if new['retrieval_completeness']['declared_scope'] != (
                    'SYNTHETIC_DEVELOPMENT_ONLY:DEV-CMA-C1-SEBI:1.0:SECURITISATION'):
                raise AssertionError('NEW lacks exact dataset inventory scope')
    output = ROOT / "docs" / "verification" / (args.source + "_cma_result.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    progress = read(BASE + "/progress/" + task_id)
    counts = Counter(item["classification"] for item in result["obligations"])
    blockers = Counter(reason for item in result["obligations"] for reason in item.get("comparison_blockers", []))
    print(json.dumps({"task_id": task_id, "source": str(source_path), "output": str(output),
        "status": detail["status"], "schema_version": result["schema_version"],
        "received": progress["received"], "normalized": progress["normalized"],
        "normalization_review": progress["normalization_failed"],
        "retrieved": progress["retrieved"], "eligible": progress["comparison_eligible"],
        "compared": progress["compared"], "comparison_skipped": progress["comparison_blocked"],
        "comparison_inconclusive": progress["comparison_inconclusive"],
        "completed": progress["completed"], "failed": progress["failed"],
        "classifications": counts, "blockers": blockers,
        "provenance": Counter(item.get("evidence_trust") for item in result["obligations"]),
        "approval": result["approval"]["status"]}, indent=2))


if __name__ == "__main__":
    main()
