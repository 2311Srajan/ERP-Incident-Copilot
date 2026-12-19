"""Run the held-out evaluation and write reports/eval_results.json. Never tune on these tickets.

`--set 2` scores the second held-out set and writes reports/eval_results_set2.json.
"""
import json
import math
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from engine import load_engine  # noqa: E402

OOS = "OOS"
LATENCY_REPEATS = 20


def interval(hits, n):
    """95% Wilson interval: with ~60 tickets the uncertainty is worth showing."""
    if not n:
        return None
    z, p = 1.96, hits / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(centre - half, 3), round(centre + half, 3)]


def rate(hits, n):
    return {"value": round(hits / n, 3) if n else None, "hits": hits, "n": n, "ci95": interval(hits, n)}


def row(ticket, result):
    return {"id": ticket["id"], "expected": ticket["runbook"], "expected_module": ticket["module"],
            "expected_priority": ticket["priority"],
            "predicted": OOS if result["out_of_scope"] else result["runbook_id"],
            "module": result["module"], "priority": result["priority"], "confidence": result["confidence"],
            "needs_review": result["needs_review"]}


def score(rows):
    sap = [r for r in rows if r["expected"] != OOS]
    flagged = [r for r in rows if r["predicted"] == OOS]
    caught = sum(r["expected"] == OOS for r in flagged)
    confident = [r for r in rows if not r["needs_review"]]
    return {
        "runbook_top1_accuracy": rate(sum(r["predicted"] == r["expected"] for r in sap), len(sap)),
        "module_accuracy": rate(sum(r["module"] == r["expected_module"] for r in sap), len(sap)),
        "priority_accuracy": rate(sum(r["priority"] == r["expected_priority"] for r in sap), len(sap)),
        "out_of_scope_precision": rate(caught, len(flagged)),
        "out_of_scope_recall": rate(caught, len(rows) - len(sap)),
        "accuracy_above_threshold": rate(sum(r["predicted"] == r["expected"] for r in confident), len(confident)),
        "coverage_above_threshold": rate(len(confident), len(rows)),
    }


def print_table(metrics):
    print(f"{'Metric':<28}{'Value':>8}{'Count':>10}   95% interval")
    for name, m in metrics.items():
        if m["n"]:
            count = f"{m['hits']}/{m['n']}"
            print(f"{name:<28}{m['value']:>8.1%}{count:>10}   {m['ci95'][0]:.1%} to {m['ci95'][1]:.1%}")


def main():
    second = sys.argv[1:] == ["--set", "2"]
    engine = load_engine()
    source = "data/tickets_eval2.json" if second else "data/tickets_eval.json"
    suffix = "_set2" if second else ""
    tickets = json.loads((ROOT / source).read_text(encoding="utf-8"))
    rows, latencies = [], []
    for t in tickets:
        for _ in range(LATENCY_REPEATS):
            start = time.perf_counter()
            result = engine.triage(t["text"])
            latencies.append((time.perf_counter() - start) * 1000)
        rows.append(row(t, result))

    metrics = score(rows)
    out_of_scope = sum(t["runbook"] == OOS for t in tickets)
    results = {
        "data": "SYNTHETIC",
        "tickets": len(rows), "sap_tickets": len(rows) - out_of_scope, "out_of_scope_tickets": out_of_scope,
        **metrics,
        "confidence_threshold": engine.config["threshold"],
        "latency_ms": {"p50": round(statistics.median(latencies), 2),
                       "p95": round(statistics.quantiles(latencies, n=20)[18], 2)},
    }
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / f"reports/eval_results{suffix}.json").write_text(json.dumps(results, indent=2) + "\n")
    (ROOT / f"reports/eval_predictions{suffix}.json").write_text(json.dumps(rows, indent=1) + "\n")

    print(f"Held-out evaluation on {len(rows)} SYNTHETIC tickets ({len(rows) - out_of_scope} SAP, "
          f"{out_of_scope} out of scope)\n")
    print_table(metrics)
    print(f"\nthreshold {results['confidence_threshold']}   latency p50 {results['latency_ms']['p50']} ms, "
          f"p95 {results['latency_ms']['p95']} ms")


if __name__ == "__main__":
    main()
