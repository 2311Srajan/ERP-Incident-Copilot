"""Turn an uploaded ticket (PDF or scanned image) into text the triage engine can read.

1. A PDF with a text layer is read directly (pypdf).
2. A scanned PDF or an image goes through OCR (Tesseract): pages are rendered at 300 dpi,
   converted to greyscale, auto-contrasted and binarised before recognition.
3. The ticket form's fields (Ticket ID, Reported by, Subject, Description...) are pulled out,
   and only Subject + Description go to triage, so form boilerplate does not skew the search.

Needs the `tesseract` and `pdftoppm` (poppler) binaries for the OCR path.
"""
import io
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from engine.index import edit_distance

FIELDS = ["Ticket ID", "Reported by", "Department", "Date", "Subject", "Description"]
_KEYS = {re.sub(r"[^a-z]", "", f.lower()): f for f in FIELDS}
MIN_TEXT_LAYER_CHARS = 20


class IngestError(ValueError):
    pass


def _clean(text):
    text = text.replace("­", "")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # re-join words split across lines
    return "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines())


def _label(line):
    """Match a field label even when OCR garbles it ("Ticket 1D:", "Ticket {D:-", "Ticket. ID:").
    The text before the first colon (or semicolon, a common OCR swap) must be at most three words
    and, letters only, within edit distance 1 of a known label (2 for labels of 8+ letters).
    Returns (field, value) or None. Requiring the colon keeps sentences like "dated yesterday..."
    in the description from being read as labels."""
    m = re.match(r"^[\W_]*([^:;]{1,30})[:;](.*)$", line.strip())
    if not m or len(m.group(1).split()) > 3:
        return None
    key = re.sub(r"[^a-z]", "", m.group(1).lower().replace("1", "i").replace("{", "i").replace("0", "o"))
    for k, field in _KEYS.items():
        if key and edit_distance(key, k) <= (2 if len(k) >= 8 else 1):
            return field, m.group(2).strip().lstrip("-_.:; ").strip()
    return None


def parse_fields(text):
    """Split a ticket form into its fields. Lines after a label belong to it until the next label."""
    fields, current = {}, None
    for line in _clean(text).splitlines():
        found = _label(line)
        if found:
            current, value = found
            fields[current] = value
        elif current and line:
            fields[current] = (fields[current] + " " + line).strip()
    return fields


_DIGIT_FIX = str.maketrans({"O": "0", "o": "0", "D": "0", "Q": "0", "I": "1", "l": "1", "i": "1", "|": "1",
                            "t": "1", "Z": "2", "S": "5", "s": "5", "B": "8"})


def fix_fields(fields):
    """Field-aware OCR repair: IDs and dates have a known shape, so letters that OCR confuses with
    digits are mapped back, only inside those fields."""
    ticket = fields.get("Ticket ID")
    if ticket and ticket.split():
        # Keep the prefix as read (EVAL, EVAL2, INC...) and repair only the number after the last
        # separator. OCR often reads "-" as ":" or "~", so any of those counts as the separator.
        token = ticket.split()[0].strip(".,;:")
        m = re.match(r"^(.*?)[-_~.:;]+([^-_~.:;]+)$", token)
        if m and m.group(1):
            fields["Ticket ID"] = m.group(1).upper() + "-" + m.group(2).translate(_DIGIT_FIX)
    date = fields.get("Date")
    if date:
        fields["Date"] = re.sub(r"\s+", "", date).translate(_DIGIT_FIX)
    return fields


def ticket_text(fields, raw):
    """What triage reads: Subject + Description, or the whole page if it is not a known form."""
    parts = [fields.get("Subject", ""), fields.get("Description", "")]
    text = " ".join(p for p in parts if p).strip()
    return text or " ".join(_clean(raw).split())


def _ocr_image(image):
    import pytesseract
    from PIL import ImageOps

    grey = ImageOps.autocontrast(ImageOps.grayscale(image))
    binary = grey.point(lambda p: 255 if p > 150 else 0)
    data = pytesseract.image_to_data(binary, config="--oem 1 --psm 4", output_type=pytesseract.Output.DICT)
    confs = [float(c) for c, w in zip(data["conf"], data["text"]) if w.strip() and float(c) >= 0]
    text = pytesseract.image_to_string(binary, config="--oem 1 --psm 4")
    return text, confs


def _page_images(reader):
    """Scanned PDFs usually hold one image per page: OCR it at its own resolution.
    Re-rendering it at a higher dpi only upscales the pixels and adds artefacts."""
    images = []
    for page in reader.pages:
        found = list(page.images)
        if len(found) != 1:
            return None
        images.append(found[0].image)
    return images


def _render_pdf(data, dpi=300):
    from PIL import Image

    if not shutil.which("pdftoppm"):
        raise IngestError("pdftoppm (poppler) is needed to OCR a scanned PDF")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "in.pdf"
        src.write_bytes(data)
        subprocess.run(["pdftoppm", "-r", str(dpi), "-png", str(src), str(Path(tmp) / "p")],
                       check=True, capture_output=True, timeout=60)
        return [Image.open(p).copy() for p in sorted(Path(tmp).glob("p*.png"))]


def extract(data, filename=""):
    """Return {text, fields, raw_text, method, pages, ocr_confidence} for a PDF or image upload."""
    name = filename.lower()
    is_pdf = data[:5] == b"%PDF-" or name.endswith(".pdf")
    raw, confs, method, pages = "", [], "", 0

    if is_pdf:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError

        try:
            reader = PdfReader(io.BytesIO(data))
            pages = len(reader.pages)
            raw = "\n".join(page.extract_text() or "" for page in reader.pages)
        except PdfReadError as e:
            raise IngestError(f"Could not read the PDF: {e}") from e
        method = "pdf_text_layer"
        if len(raw.strip()) < MIN_TEXT_LAYER_CHARS:  # no text layer: a scan saved as PDF
            images = _page_images(reader) or _render_pdf(data)
            results = [_ocr_image(im) for im in images]
            raw = "\n".join(t for t, _ in results)
            confs = [c for _, cs in results for c in cs]
            method = "pdf_ocr"
    else:
        from PIL import Image, UnidentifiedImageError

        try:
            image = Image.open(io.BytesIO(data))
        except UnidentifiedImageError as e:
            raise IngestError("Upload a PDF, PNG or JPG") from e
        raw, confs = _ocr_image(image)
        method, pages = "image_ocr", 1

    fields = fix_fields(parse_fields(raw))
    text = ticket_text(fields, raw)
    if len(text) < 3:
        raise IngestError("No readable text found in the upload")
    return {"text": text, "fields": fields, "raw_text": _clean(raw), "method": method, "pages": pages,
            "ocr_confidence": round(sum(confs) / len(confs) / 100, 3) if confs else None}
