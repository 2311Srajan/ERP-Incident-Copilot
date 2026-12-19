"""RPA bot: triage tickets and type them into a service-desk screen that has no API.

    python -m rpa.bot --input data/inbox_samples.json --log var/rpa/log.csv

The bot never approves anything. Confident suggestions go to "Pending approval" and the rest to
"Manual review". Tickets already saved in the log are skipped, so a re-run does not type them twice.
"""
import argparse
import csv
import json
import time
from pathlib import Path

from playwright.sync_api import Error, sync_playwright

from engine import load_engine

ROOT = Path(__file__).resolve().parent.parent
FORM = (ROOT / "rpa/legacy_form.html").as_uri()
FIELDS = ["reference", "number", "module", "priority", "runbook", "queue", "status", "detail", "ms"]
ATTEMPTS = 2


class FormError(Exception):
    """The screen rejected the ticket, so typing it again would not help."""


def plan(engine, ticket):
    """What to type for one ticket. Personal data is redacted before it reaches the screen."""
    result = engine.triage(ticket["text"])
    return {"ref": ticket["id"], "text": engine.redact(ticket["text"]), "module": result["module"],
            "priority": result["priority"], "runbook": result["runbook_id"] or "",
            "queue": "Manual review" if result["needs_review"] else "Pending approval"}


def enter(page, values):
    """Fill the form, save it, and check the saved row against what was meant to be typed."""
    for label, key in [("Reference", "ref"), ("Description", "text"), ("Module", "module"), ("Runbook", "runbook")]:
        page.get_by_label(label).fill(values[key])
    page.get_by_label("Priority").select_option(values["priority"])
    page.get_by_label("Queue").select_option(values["queue"])
    page.get_by_role("button", name="Save ticket").click()
    error = page.get_by_role("alert").inner_text()
    if error:
        raise FormError(error)
    number = page.locator("#saved").inner_text()
    cells = page.locator("#rows tr").last.locator("td").all_inner_texts()
    expected = [number, values["ref"], values["module"], values["priority"], values["queue"]]
    if not number or cells != expected:
        raise FormError(f"Saved row does not match: {cells}")
    return number


def saved_references(log):
    if not log.exists():
        return set()
    with log.open(newline="", encoding="utf-8") as f:
        return {r["reference"] for r in csv.DictReader(f) if r["status"] == "saved"}


def run(tickets, log, url=FORM, engine=None, browser_args=None):
    engine = engine or load_engine()
    log.parent.mkdir(parents=True, exist_ok=True)
    done, results = saved_references(log), []
    new_file = not log.exists()
    with sync_playwright() as p, log.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, FIELDS)
        if new_file:
            writer.writeheader()
        browser = p.chromium.launch(**(browser_args or {}))
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.goto(url)
        for ticket in tickets:
            if ticket["id"] in done:
                results.append({"reference": ticket["id"], "status": "skipped"})
                continue
            start = time.perf_counter()
            values = plan(engine, ticket)
            row = {"reference": values["ref"], "number": "", "module": values["module"],
                   "priority": values["priority"], "runbook": values["runbook"], "queue": values["queue"],
                   "status": "failed", "detail": ""}
            for attempt in range(1, ATTEMPTS + 1):
                try:
                    row.update(number=enter(page, values), status="saved", detail="")
                    done.add(values["ref"])
                    break
                except FormError as e:
                    row["detail"] = str(e)
                    break
                except Error as e:  # the page did not respond; try again
                    row["detail"] = f"attempt {attempt}: {str(e).splitlines()[0]}"
            if row["status"] == "failed":
                page.screenshot(path=log.parent / f"failed-{len(results) + 1}.png")
            row["ms"] = round((time.perf_counter() - start) * 1000)
            writer.writerow(row)
            f.flush()
            results.append(row)
        browser.close()
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, default=ROOT / "data/inbox_samples.json")
    parser.add_argument("--log", type=Path, default=ROOT / "var/rpa/log.csv")
    args = parser.parse_args()
    results = run(json.loads(args.input.read_text(encoding="utf-8")), args.log)
    for status in ("saved", "failed", "skipped"):
        print(f"{status}: {sum(r['status'] == status for r in results)}")


if __name__ == "__main__":
    main()
