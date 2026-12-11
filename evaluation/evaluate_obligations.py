"""Score RIA obligation extraction against hand-labelled reference sets.

Each reference set in evaluation/gold lists, for one regulatory document:
  required   obligations the extraction must find, each identified by anchors:
             verbatim phrases from the source, any one of which locates it;
  acceptable provisions that may reasonably be extracted, neither credited nor penalised.

An extracted obligation is matched through its citation quote: it counts for every
reference item with an anchor inside that quote. Results per document:
  recall     required items found / required items
  precision  extractions matching a required item / extractions that are not acceptable
  duplicates extractions that only repeat an already matched required item
  false positives  extractions matching nothing in the reference set

Live mode runs the full RIA path (retrieve, verify, parse, extract) and needs the RIA
environment (LLM_*, RBI_SOURCE_HOSTS, ...), for example:
    set -a; . ./.env; set +a
    python -m evaluation.evaluate_obligations --report evaluation/reports/latest.json
Offline mode scores a stored artifact JSON without calling the model:
    python -m evaluation.evaluate_obligations --artifact rbi_nt642_prepayment_charges=artifact.json
"""
import argparse
import json
import sys
import time
from pathlib import Path
from uuid import uuid4

from agents.RIA_agent.evidence import locate

GOLD = Path(__file__).with_name("gold")


def load_references(names=None):
    files = sorted(GOLD.glob("*.json"))
    references = {f.stem: json.loads(f.read_text(encoding="utf8")) for f in files}
    if names:
        unknown = set(names) - set(references)
        if unknown:
            raise SystemExit("Unknown reference sets: " + ", ".join(sorted(unknown)))
        references = {k: references[k] for k in names}
    return references


def found(quote, anchors):
    return any(locate(quote, anchor) for anchor in anchors)


def score(reference, obligations):
    required, acceptable = reference["required"], reference.get("acceptable", [])
    matched, rows = {}, []
    for obligation in obligations:
        quote = obligation["citation"]["quote"]
        hits = [item["id"] for item in required if found(quote, item["anchors"])]
        fresh = [hit for hit in hits if hit not in matched]
        if fresh:
            verdict = "match"
            for hit in fresh:
                matched[hit] = obligation["statement"]
        elif hits:
            verdict = "duplicate"
        elif any(found(quote, item["anchors"]) for item in acceptable):
            verdict = "acceptable"
        else:
            verdict = "false_positive"
        rows.append({"verdict": verdict, "items": hits, "statement": obligation["statement"],
                     "quote": quote, "basis": obligation.get("basis")})
    counted = [r for r in rows if r["verdict"] != "acceptable"]
    hits = sum(r["verdict"] == "match" for r in rows)
    return {
        "recall": round(len(matched) / len(required), 3) if required else None,
        "precision": round(hits / len(counted), 3) if counted else None,
        "required": len(required), "found": len(matched), "extracted": len(obligations),
        "duplicates": sum(r["verdict"] == "duplicate" for r in rows),
        "false_positives": sum(r["verdict"] == "false_positive" for r in rows),
        "acceptable": sum(r["verdict"] == "acceptable" for r in rows),
        "missed": [item["id"] for item in required if item["id"] not in matched],
        "extractions": rows,
    }


def stale_anchors(reference, blocks):
    """Anchors that no longer occur in the parsed document: the reference set needs review."""
    items = reference["required"] + reference.get("acceptable", [])
    return [f"{item['id']}: {anchor}" for item in items for anchor in item["anchors"]
            if not any(locate(block["text"], anchor) for block in blocks)]


def run_live(reference):
    from agents.RIA_agent import document_parser, security, service
    data = security.retrieve(reference["regulator"], reference["source_url"])
    digest = security.verify(data, None, None)
    blocks = service.validate_blocks(document_parser.parse(data))
    service.event = lambda *_: None  # no job row exists for an evaluation run
    started = time.monotonic()
    output = service.extract({"job": uuid4(), "blocks": blocks, "digest": digest})
    return {"sha256": digest, "blocks": blocks, "output": output,
            "seconds": round(time.monotonic() - started, 1)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", nargs="*", help="reference set names (file stems) to evaluate")
    parser.add_argument("--artifact", action="append", default=[], metavar="NAME=PATH",
                        help="score a stored artifact JSON for reference NAME instead of running extraction")
    parser.add_argument("--report", type=Path, help="write the full report as JSON")
    args = parser.parse_args(argv)
    artifacts = dict(item.split("=", 1) for item in args.artifact)
    references = load_references(args.only or list(artifacts) or None)
    report = {}
    for name, reference in references.items():
        entry = {"title": reference["title"]}
        if name in artifacts:
            artifact = json.loads(Path(artifacts[name]).read_text(encoding="utf8"))
            obligations = artifact["obligations"]
        else:
            try:
                live = run_live(reference)
            except Exception as exc:  # report every document, even when one fails
                entry["error"] = f"{type(exc).__name__}: {exc}"
                report[name] = entry
                print(f"{name}: FAILED {entry['error']}", file=sys.stderr)
                continue
            obligations = live["output"]["obligations"]
            reconciliation = live["output"]["reconciliation"]
            entry.update(seconds=live["seconds"], sha256=live["sha256"],
                         sha256_matches_reference=live["sha256"] == reference.get("sha256"),
                         stale_anchors=stale_anchors(reference, live["blocks"]),
                         chunk_issues=[c["issues"] for c in reconciliation["chunks"] if c["issues"]],
                         chunks=len(reconciliation["chunks"]),
                         model_calls=reconciliation.get("model_calls", []),
                         rejected=[{k: r.get(k) for k in ("reason", "modality", "duty_bearer", "basis",
                                                           "statement", "quote")}
                                   for r in reconciliation.get("rejected_picks", [])])
        entry.update(score(reference, obligations))
        report[name] = entry
        if args.report:  # saved after every document, so an interrupted run keeps its results
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8")
        print(f"{name}: recall {entry['recall']} precision {entry['precision']} "
              f"({entry['found']}/{entry['required']} found, {entry['extracted']} extracted, "
              f"{entry['false_positives']} false positives, {entry['duplicates']} duplicates)")
        for call in entry.get("model_calls", []):
            print("  model call: " + ", ".join(f"{k}={v}" for k, v in call.items()))
        for issue in entry.get("chunk_issues", []):
            print("  chunk issue: " + "; ".join(issue))
        if entry["missed"]:
            print("  missed: " + ", ".join(entry["missed"]))
        for row in entry["extractions"]:
            if row["verdict"] == "false_positive":
                print("  false positive: " + row["statement"])
    return report


if __name__ == "__main__":
    main()
