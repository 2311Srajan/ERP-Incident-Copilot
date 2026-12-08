import io
import shutil

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from api.main import create_app
from engine.ingest import IngestError, extract, fix_fields, parse_fields

FORM = """IT Service Desk - Incident Form
Ticket ID: EVAL-99
Reported by: A. Verma
Description: IDoc status 51 for invoice,
please check"""

needs_ocr = pytest.mark.skipif(not shutil.which("tesseract"), reason="tesseract is not installed")


def pdf_bytes(text):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for i, line in enumerate(text.splitlines()):
        c.drawString(72, 780 - 18 * i, line)
    c.save()
    return buf.getvalue()


def image_bytes(text, fmt="PNG"):
    font = ImageFont.truetype("DejaVuSans.ttf", 28) if shutil.which("fc-list") else ImageFont.load_default()
    im = Image.new("L", (1400, 60 * (text.count("\n") + 2)), 255)
    draw = ImageDraw.Draw(im)
    for i, line in enumerate(text.splitlines()):
        draw.text((40, 30 + 55 * i), line, fill=0, font=font)
    buf = io.BytesIO()
    im.save(buf, fmt)
    return buf.getvalue()


def test_fields_continue_across_lines():
    f = parse_fields(FORM)
    assert f["Ticket ID"] == "EVAL-99"
    assert f["Description"] == "IDoc status 51 for invoice, please check"


@pytest.mark.parametrize("line, value", [("Ticket 1D: EVAL-17.", "EVAL-17"), ("Ticket {D:-EVAL-24", "EVAL-24"),
                                         ("Ticket ID; EVAL-Ot", "EVAL-01"), ("Ticket ID: EVAL:25", "EVAL-25"),
                                         ("Ticket ID: EVAL2-0l", "EVAL2-01"), ("Ticket ID: INC-1O42", "INC-1042")])
def test_garbled_ticket_ids_are_repaired(line, value):
    assert fix_fields(parse_fields(line))["Ticket ID"] == value


def test_sentences_are_not_read_as_labels():
    assert parse_fields("dated yesterday the stock is wrong") == {}


def test_pdf_text_layer():
    doc = extract(pdf_bytes(FORM), "t.pdf")
    assert doc["method"] == "pdf_text_layer"
    assert doc["text"] == "IDoc status 51 for invoice, please check"


def test_rejects_unknown_files():
    with pytest.raises(IngestError):
        extract(b"hello, not an image", "notes.txt")


@needs_ocr
def test_image_ocr():
    doc = extract(image_bytes(FORM), "scan.png")
    assert doc["method"] == "image_ocr"
    assert "status 51" in doc["text"]
    assert doc["ocr_confidence"] > 0.5


@needs_ocr
def test_document_endpoint_triages_a_scan(tmp_path):
    client = TestClient(create_app(tmp_path / "f.jsonl"))
    body = client.post("/api/triage/document", files={"file": ("scan.png", image_bytes(FORM), "image/png")}).json()
    assert body["runbook"]["id"] == "RB-INT-01"
    assert body["document"]["fields"]["Ticket ID"] == "EVAL-99"


def test_document_endpoint_rejects_bad_upload(tmp_path):
    client = TestClient(create_app(tmp_path / "f.jsonl"))
    assert client.post("/api/triage/document", files={"file": ("x.txt", b"nope", "text/plain")}).status_code == 422
