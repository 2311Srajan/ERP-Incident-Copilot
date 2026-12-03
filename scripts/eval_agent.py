"""Compare the search engine and the LLM agent on the second held-out set.

Needs GEMINI_API_KEY for the agent. Progress is saved after every ticket, so if a rate limit stops the
run, run it again to continue.
"""
import json
import os
import statistics
import sys
import time
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from engine import load_engine  # noqa: E402
from engine.agent import SPEC, merge, run_agent  # noqa: E402
from eval import print_table, row, score  # noqa: E402

SAVED = ROOT / "reports/agent_predictions.json"
CHECK = "IDoc status 51 for invoice, please check"  # not an evaluation ticket


def ask(engine, text):
    """One agent run as (answer, seconds). Waits and retries when the service is busy."""
    for wait in (15, 30, 60, None):
        start = time.perf_counter()
        try:
            return run_agent(engine, text), time.perf_counter() - start
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 503) or wait is None:
                sys.exit(f"\nGemini returned {error.code}. Finished tickets are saved: fix the key or quota and rerun.")
        except OSError as error:
            if wait is None:
                sys.exit(f"\nNetwork problem: {error}. Finished tickets are saved: rerun to continue.")
        print(f"  busy, retrying in {wait} s")
        time.sleep(wait)


def main():
    engine = load_engine()
    tickets = json.loads((ROOT / "data/tickets_eval2.json").read_text(encoding="utf-8"))
    base = {t["id"]: engine.triage(t["text"]) for t in tickets}
    search = score([row(t, base[t["id"]]) for t in tickets])
    print(f"Search engine on {len(tickets)} new SYNTHETIC tickets")
    print_table(search)
    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("\nSet GEMINI_API_KEY to evaluate the agent.")

    done = json.loads(SAVED.read_text()) if SAVED.exists() else {}
    if not done and ask(engine, CHECK)[0] is None:
        sys.exit("The agent did not answer a simple check ticket, so the evaluation was not started.")
    for i, t in enumerate(tickets, 1):
        if t["id"] in done:
            continue
        answer, seconds = ask(engine, t["text"])
        # As in the product: without a valid answer, the search engine's result stands.
        result = merge(engine, base[t["id"]], answer) if answer else base[t["id"]]
        done[t["id"]] = {**row(t, result), "answered": bool(answer), "seconds": round(seconds, 2),
                         "steps": answer["steps"] if answer else []}
        SAVED.write_text(json.dumps(done, indent=1, ensure_ascii=False) + "\n")
        print(f"{i}/{len(tickets)} {t['id']} {seconds:.1f} s")

    rows = list(done.values())
    agent = score(rows)
    seconds = [r["seconds"] for r in rows]
    results = {"data": "SYNTHETIC", "tickets": len(rows), "model": SPEC["model"], "search": search, "agent": agent,
               "agent_answered": sum(r["answered"] for r in rows),
               "agent_seconds": {"p50": round(statistics.median(seconds), 1),
                                 "p95": round(statistics.quantiles(seconds, n=20)[18], 1)}}
    (ROOT / "reports/agent_eval.json").write_text(json.dumps(results, indent=2) + "\n")
    print(f"\nAgent ({SPEC['model']}), answered {results['agent_answered']} of {len(rows)}")
    print_table(agent)
    print(f"\nseconds per ticket: p50 {results['agent_seconds']['p50']}, p95 {results['agent_seconds']['p95']}")


if __name__ == "__main__":
    main()
