"""Render the 60 held-out tickets as documents, to test the PDF/OCR path.

For every ticket this writes, under data/documents/:
  <id>.pdf        a digital ticket form with a text layer
  <id>_scan.jpg   the same form "photocopied": 150 dpi, slight rotation, blur, speckle noise, JPEG 55
  <id>_scan.pdf   the scan wrapped in a PDF with no text layer
The degradation uses a fixed seed, so the files are the same on every run.
All tickets and names are SYNTHETIC.
"""
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

ROOT = Path(__file__).resolve().parent.parent
NAMES = ["A. Verma", "R. Iyer", "S. Khan", "P. Nair", "M. Das", "K. Rao", "T. Singh", "N. Joshi"]
DEPTS = ["Procurement", "Finance", "Stores", "Sales", "HR", "Plant 2", "Logistics", "IT"]


def form_pdf(ticket, i, path):
    styles = getSampleStyleSheet()
    body = styles["BodyText"]
    body.fontSize, body.leading = 11, 15
    story = [Paragraph("IT Service Desk - Incident Form", styles["Title"]), Spacer(1, 12)]
    for label, value in [("Ticket ID", ticket["id"]), ("Reported by", NAMES[i % len(NAMES)]),
                         ("Department", DEPTS[i % len(DEPTS)]), ("Date", f"2026-11-{1 + i % 28:02d}"),
                         ("Description", ticket["text"])]:
        story.append(Paragraph(f"<b>{label}:</b> {value}", body))
        story.append(Spacer(1, 6))
    SimpleDocTemplate(str(path), pagesize=A4, title=ticket["id"]).build(story)


def scan(pdf_path, rng):
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", "150", "-png", "-singlefile", str(pdf_path), f"{tmp}/p"], check=True)
        image = Image.open(f"{tmp}/p.png").convert("L")
    image = image.rotate(rng.uniform(-1.5, 1.5), expand=True, fillcolor=255, resample=Image.BICUBIC)
    image = image.filter(ImageFilter.GaussianBlur(rng.uniform(0.4, 0.8)))
    px = image.load()
    w, h = image.size
    for _ in range(w * h // 400):  # speckle noise on 0.25% of pixels
        x, y = rng.randrange(w), rng.randrange(h)
        px[x, y] = rng.choice([0, 90, 200])
    return image


def main():
    # Default: the 60 held-out tickets. `--set 2`: the second held-out set, rendered with a different
    # seed into data/documents2/, which was never looked at while the OCR code was written.
    second = sys.argv[1:] == ["--set", "2"]
    out = ROOT / ("data/documents2" if second else "data/documents")
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(2026 if second else 7)
    tickets = json.loads((ROOT / ("data/tickets_eval2.json" if second else "data/tickets_eval.json"))
                         .read_text(encoding="utf-8"))
    for i, t in enumerate(tickets):
        pdf = out / f"{t['id']}.pdf"
        form_pdf(t, i, pdf)
        image = scan(pdf, rng)
        image.save(out / f"{t['id']}_scan.jpg", quality=55)
        image.convert("RGB").save(out / f"{t['id']}_scan.pdf", resolution=150)
    print(f"Wrote {3 * len(tickets)} documents to {out.relative_to(ROOT)}", file=sys.stderr)


if __name__ == "__main__":
    main()
