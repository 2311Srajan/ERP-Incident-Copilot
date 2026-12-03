"""Choose the confidence threshold on the TRAIN set only.

Leave-one-out, made stricter: the ticket's whole template is left out, because its sibling is a
near-duplicate and would make the engine look better than it is.
The threshold is the lowest one that reaches TARGET accuracy on the tickets above it.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from engine import Engine  # noqa: E402

TARGET = 0.98  # strict, because template tickets are easier than real ones


def leave_template_out(runbooks, tickets, config):
    results = []
    for template in dict.fromkeys(t["template"] for t in tickets):
        engine = Engine(runbooks, [t for t in tickets if t["template"] != template], config)
        for t in (t for t in tickets if t["template"] == template):
            r = engine.triage(t["text"])
            predicted = "OOS" if r["out_of_scope"] else r["runbook_id"]
            results.append((r["confidence"], predicted == t["runbook"], t, predicted))
    return results


def main():
    read = lambda n: json.loads((ROOT / "data" / n).read_text())  # noqa: E731
    config = read("engine_config.json")
    results = leave_template_out(read("runbooks.json"), read("tickets_train.json"), config)
    print(f"train accuracy with template left out: {sum(r[1] for r in results) / len(results):.3f} (n={len(results)})")
    chosen = None
    for step in range(5, 100, 5):
        threshold = step / 100
        above = [r[1] for r in results if r[0] >= threshold]
        if not above:
            break
        accuracy = sum(above) / len(above)
        print(f"  threshold {threshold:.2f}  accuracy {accuracy:.3f}  coverage {len(above) / len(results):.3f}")
        if chosen is None and accuracy >= TARGET:
            chosen = threshold
    if chosen is None:
        sys.exit("No threshold reaches the target accuracy")
    path = ROOT / "data/engine_config.json"
    text = path.read_text()
    path.write_text(text.replace(f'"threshold": {config["threshold"]}', f'"threshold": {chosen}'))
    print(f"chosen threshold: {chosen}")
    if "-v" in sys.argv:
        for c, ok, t, predicted in results:
            if not ok:
                print(f"  {c:.2f} {t['runbook']} -> {predicted}: {t['text']}")


if __name__ == "__main__":
    main()
