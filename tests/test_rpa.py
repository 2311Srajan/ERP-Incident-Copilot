import csv
import json
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")
from rpa.bot import plan, run  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"


def read(log):
    with log.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_unsure_tickets_go_to_manual_review(engine):
    assert plan(engine, {"id": "A", "text": "qqq zzz"})["queue"] == "Manual review"
    assert plan(engine, {"id": "B", "text": "IDoc status 51 for invoice, please check"})["queue"] == "Pending approval"


def test_personal_data_is_redacted_before_typing(engine):
    assert "a.b@example.com" not in plan(engine, {"id": "A", "text": "SAP slow, mail a.b@example.com"})["text"]


def test_held_out_tickets_are_typed_and_verified(engine, tmp_path):
    tickets = json.loads((DATA / "tickets_eval.json").read_text())
    log = tmp_path / "log.csv"
    results = run(tickets, log, engine=engine)
    assert [r["status"] for r in results] == ["saved"] * len(tickets)
    assert len({r["number"] for r in read(log)}) == len(tickets)
    assert {r["status"] for r in run(tickets, log, engine=engine)} == {"skipped"}
    assert len(read(log)) == len(tickets)


def test_rejected_ticket_is_logged_with_a_screenshot(engine, tmp_path):
    tickets = [{"id": "X-1", "text": ""}, {"id": "X-2", "text": "user locked in SU01"}]
    results = run(tickets, tmp_path / "log.csv", engine=engine)
    assert results[0]["status"] == "failed" and "Missing field: text" in results[0]["detail"]
    assert results[1]["status"] == "saved"
    assert (tmp_path / "failed-1.png").exists()
