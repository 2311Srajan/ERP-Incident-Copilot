import csv
import io
import json

from pathlib import Path

import pytest

from pipeline import check_quality, extract_inbox, load, transform


def pdf_bytes(text):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for i, line in enumerate(text.splitlines()):
        c.drawString(72, 780 - 18 * i, line)
    c.save()
    return buf.getvalue()


FORM = "IT Service Desk - Incident Form\nTicket ID: {id}\nReported by: A. Verma\nDescription: {text}"


@pytest.fixture
def inbox(tmp_path):
    folder = tmp_path / "inbox"
    folder.mkdir()
    (folder / "a.pdf").write_bytes(pdf_bytes(FORM.format(id="EVAL-01", text="IDoc status 51 for invoice")))
    (folder / "b.pdf").write_bytes(pdf_bytes(FORM.format(id="EVAL-02", text="User locked in SU01, please unlock")))
    (folder / "notes.txt").write_text("not a document")
    return folder


def test_etl_end_to_end(inbox, tmp_path, engine):
    extracted = extract_inbox(inbox, tmp_path / "s/extracted.json")
    assert [r["file"] for r in json.loads(open(extracted).read())] == ["a.pdf", "b.pdf"]
    transformed = transform(extracted, tmp_path / "s/transformed.json", engine=engine)
    stats = check_quality(transformed)
    assert stats["documents"] == 2 and stats["triaged"] == 2 and stats["missing_ticket_id"] == 0
    assert stats["by_method"] == {"pdf_text_layer": 2}
    part = load(transformed, stats, tmp_path / "warehouse", "2026-12-10")
    rows = list(csv.DictReader(open(f"{part}/summary.csv")))
    assert [r["ticket_id"] for r in rows] == ["EVAL-01", "EVAL-02"]
    assert all(r["module"] for r in rows)
    # Re-running the same date replaces the partition instead of appending to it.
    load(transformed, stats, tmp_path / "warehouse", "2026-12-10")
    assert sum(1 for _ in open(f"{part}/tickets.jsonl")) == 2


def test_unreadable_file_fails_the_quality_gate(inbox, tmp_path, engine):
    (inbox / "broken.pdf").write_bytes(b"%PDF-1.4 this is not a real pdf")
    transformed = transform(extract_inbox(inbox, tmp_path / "e.json"), tmp_path / "t.json", engine=engine)
    with pytest.raises(ValueError, match="could not be read"):
        check_quality(transformed)


def test_empty_inbox_fails(tmp_path):
    (tmp_path / "empty").mkdir()
    transformed = transform(extract_inbox(tmp_path / "empty", tmp_path / "e.json"), tmp_path / "t.json")
    with pytest.raises(ValueError, match="no documents"):
        check_quality(transformed)


def test_dag_structure():
    pytest.importorskip("airflow")
    from airflow.models import DagBag

    bag = DagBag(dag_folder=str(Path(__file__).resolve().parent.parent / "dags"))
    assert not bag.import_errors
    dag = bag.get_dag("erp_ticket_intake")
    assert set(dag.task_ids) == {"extract", "transform", "quality_gate", "load"}


