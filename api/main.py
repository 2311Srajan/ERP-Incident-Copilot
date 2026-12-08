"""FastAPI service around the triage engine."""
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from engine import load_engine
from engine.agent import merge, run_agent
from engine.ingest import IngestError, extract
from engine.triage import OOS


MAX_UPLOAD_BYTES = 10 * 1024 * 1024
OCR_REVIEW_BELOW = 0.80  # mean Tesseract word confidence


class TriageRequest(BaseModel):
    text: str = Field(min_length=3, max_length=5000)
    use_llm: bool = False


class FeedbackRequest(BaseModel):
    text: str = Field(min_length=3, max_length=5000)
    action: Literal["approve", "edit", "escalate"]
    runbook_id: str | None = Field(None, description="Corrected runbook for 'edit', or OOS")
    reply: str | None = Field(None, max_length=5000)


def create_app(feedback_path=None):
    path = Path(feedback_path or os.environ.get("FEEDBACK_PATH", "var/feedback.jsonl"))
    app = FastAPI(title="ERP Incident Copilot", description="SAP ticket triage on SYNTHETIC data")
    engine = load_engine()
    lock = threading.Lock()
    entries = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    for e in entries:
        if e["learned"]:
            engine.learn(e["id"], e["text"], e["runbook_id"], e["priority"])
    count = len(entries)

    def search(query):
        with lock:
            return engine.triage(query)["similar"]

    @app.get("/health")
    def health():
        return {"status": "ok", "tickets_indexed": len(engine.tickets)}

    @app.get("/api/runbooks")
    def runbooks():
        return list(engine.runbooks.values())

    @app.post("/api/triage")
    def triage(request: TriageRequest):
        with lock:
            result = engine.triage(request.text)
        answer = None
        if request.use_llm and os.environ.get("GEMINI_API_KEY"):
            try:
                answer = run_agent(engine, request.text, search=search)
            except (OSError, ValueError):
                pass  # The search engine's result still stands.
        if answer:
            result = merge(engine, result, answer)
        return {**result, "runbook": engine.runbooks.get(result["runbook_id"]),
                "agent": {"reason": answer["reason"], "steps": answer["steps"]} if answer else None}

    @app.post("/api/triage/document")
    async def triage_document(file: UploadFile = File(...)):
        """Triage a ticket uploaded as a PDF (text layer or scanned) or an image (PNG/JPG), via OCR."""
        data = await file.read()
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "Upload is larger than 10 MB")
        try:
            doc = extract(data, file.filename or "")
        except IngestError as e:
            raise HTTPException(422, str(e)) from e
        with lock:
            result = engine.triage(doc["text"])
        low_ocr = doc["ocr_confidence"] is not None and doc["ocr_confidence"] < OCR_REVIEW_BELOW
        if low_ocr:
            result["needs_review"] = True  # a poor scan never gets one-click approval
        return {**result, "runbook": engine.runbooks.get(result["runbook_id"]), "agent": None,
                "document": {k: doc[k] for k in ("text", "fields", "method", "pages", "ocr_confidence")},
                "low_ocr_confidence": low_ocr}

    @app.post("/api/feedback")
    def feedback(request: FeedbackRequest):
        nonlocal count
        with lock:
            result = engine.triage(request.text)
            label = OOS if result["out_of_scope"] else result["runbook_id"]
            if request.action == "approve" and result["needs_review"]:
                raise HTTPException(409, "Confidence is below the threshold: edit and approve, or escalate")
            if request.action == "edit" and request.runbook_id:
                label = request.runbook_id
            learned = request.action != "escalate"
            if learned and label != OOS and label not in engine.runbooks:
                raise HTTPException(422, "Choose a valid runbook_id")
            count += 1
            entry = {"id": f"FB-{count}", "time": datetime.now(timezone.utc).isoformat(), "action": request.action,
                     "text": engine.redact(request.text), "runbook_id": label, "priority": result["priority"],
                     "reply": engine.redact(request.reply) if request.reply else None, "learned": learned}
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a") as f:
                f.write(json.dumps(entry) + "\n")
            if learned:
                engine.learn(entry["id"], entry["text"], label, entry["priority"])
        return {"id": entry["id"], "action": request.action, "learned": learned, "runbook_id": label}

    return app


app = create_app()
