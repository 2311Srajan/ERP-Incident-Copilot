"""Ticket-document ETL. All data is SYNTHETIC.

extract_inbox  read every PDF/PNG/JPG in an inbox folder with engine.ingest (text layer or Tesseract OCR)
transform      redact personal data, triage each ticket, flag scans with low OCR confidence
check_quality  stop the run if too many files failed or came out without a ticket ID or text
load           write one partition per run date: tickets.jsonl, summary.csv and quality.json

Each step reads and writes JSON files, so an orchestrator only passes small file paths between tasks.
"""
import csv
import json
from collections import Counter
from pathlib import Path

DOC_TYPES = {".pdf", ".png", ".jpg", ".jpeg"}
OCR_REVIEW_BELOW = 0.80  # same threshold as the API: a poor scan never gets one-click approval


def _write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    return str(path)


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def extract_inbox(inbox_dir, staging_path):
    """Extract every document in inbox_dir. A file that cannot be read is recorded as an error, not raised."""
    from engine.ingest import IngestError, extract

    records = []
    for path in sorted(Path(inbox_dir).iterdir()):
        if path.suffix.lower() not in DOC_TYPES:
            continue
        try:
            doc = extract(path.read_bytes(), path.name)
            records.append({"file": path.name, "ok": True, **{k: doc[k] for k in
                            ("text", "fields", "method", "pages", "ocr_confidence")}})
        except IngestError as e:
            records.append({"file": path.name, "ok": False, "error": str(e)})
    return _write(staging_path, records)


def transform(extracted_path, staging_path, engine=None):
    """Redact, triage and flatten each extracted document into one row."""
    from engine import load_engine

    engine = engine or load_engine()
    rows = []
    for rec in _read(extracted_path):
        if not rec["ok"]:
            rows.append({"file": rec["file"], "status": "failed", "error": rec["error"]})
            continue
        text = engine.redact(rec["text"])
        result = engine.triage(text)
        conf = rec["ocr_confidence"]
        low_ocr = conf is not None and conf < OCR_REVIEW_BELOW
        rows.append({
            "file": rec["file"],
            "status": "triaged",
            "ticket_id": rec["fields"].get("Ticket ID"),
            "department": rec["fields"].get("Department"),
            "reported_on": rec["fields"].get("Date"),
            "method": rec["method"],
            "ocr_confidence": conf,
            "text": text,
            "module": result["module"],
            "runbook_id": result["runbook_id"],
            "priority": result["priority"],
            "confidence": result["confidence"],
            "out_of_scope": result["out_of_scope"],
            "needs_review": result["needs_review"] or low_ocr,
            "low_ocr_confidence": low_ocr,
        })
    return _write(staging_path, rows)


def check_quality(transformed_path, max_failed_share=0.05, max_missing_id_share=0.10):
    """Return the run's quality stats. Raise ValueError, failing the run, when a limit is broken."""
    rows = _read(transformed_path)
    total = len(rows)
    if total == 0:
        raise ValueError("The inbox had no documents to process")
    triaged = [r for r in rows if r["status"] == "triaged"]
    stats = {
        "documents": total,
        "triaged": len(triaged),
        "failed": total - len(triaged),
        "missing_ticket_id": sum(1 for r in triaged if not r["ticket_id"]),
        "empty_text": sum(1 for r in triaged if not r["text"].strip()),
        "low_ocr_confidence": sum(1 for r in triaged if r["low_ocr_confidence"]),
        "needs_review": sum(1 for r in triaged if r["needs_review"]),
        "by_method": dict(Counter(r["method"] for r in triaged)),
        "by_priority": dict(Counter(r["priority"] for r in triaged)),
    }
    problems = []
    if stats["failed"] / total > max_failed_share:
        problems.append(f"{stats['failed']} of {total} documents could not be read")
    if triaged and stats["missing_ticket_id"] / len(triaged) > max_missing_id_share:
        problems.append(f"{stats['missing_ticket_id']} of {len(triaged)} documents have no ticket ID")
    if stats["empty_text"]:
        problems.append(f"{stats['empty_text']} documents have no text")
    if problems:
        raise ValueError("Quality check failed: " + "; ".join(problems))
    return stats


def load(transformed_path, stats, out_dir, run_date):
    """Write the run's partition. Re-running the same date replaces it, so the load is idempotent."""
    rows = _read(transformed_path)
    part = Path(out_dir) / f"dt={run_date}"
    part.mkdir(parents=True, exist_ok=True)
    with (part / "tickets.jsonl").open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    columns = ["file", "status", "ticket_id", "method", "ocr_confidence", "module", "runbook_id",
               "priority", "confidence", "needs_review"]
    with (part / "summary.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    _write(part / "quality.json", stats)
    return str(part)
