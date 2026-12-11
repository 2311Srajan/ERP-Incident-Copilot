# ERP Incident Copilot

Triage for SAP support tickets, with a human making every decision.

**Live demo:** https://2311srajan.github.io/ERP-Incident-Copilot/

> **All data is SYNTHETIC.** The tickets and runbooks were written for this project. Nothing here is connected to a real SAP system.

## The problem

SAP support (AMS) teams handle a steady flow of L1/L2 tickets: a PO stuck in approval, an IDoc in status 51, a locked user. Most have a known fix, but someone still has to read the ticket, find the runbook, set the priority and write back. Tickets also arrive vague, misspelt or in Hinglish.

## What it does

Paste a ticket, and the copilot:

1. Suggests the SAP module, the priority (P1 to P4) and a confidence score.
2. Shows the matching runbook with T-codes, and the three most similar past tickets.
3. Drafts a reply to the user.
4. Routes non-SAP requests (laptop, Wi-Fi, leave) away from the runbooks.

## Human in the loop

| Decision | What happens |
|---|---|
| **Approve** | Accepts the suggestion. Switched off when confidence is below the threshold. The API enforces this too. |
| **Edit and approve** | The engineer corrects the runbook or the reply first. |
| **Escalate to L2** | Logged and passed on. Nothing is learned from it. |

Approved and edited tickets go back into the search index, so later suggestions use them. Nothing is sent to users or posted to SAP.

## Results

These numbers come from `python scripts/eval.py` on 60 held-out tickets (52 SAP, 8 out of scope). The full output is in [reports/eval_results.json](reports/eval_results.json).

| Measure | Result | Tickets | 95% interval |
|---|---|---|---|
| Correct runbook (1 of 26) | 55.8% | 29/52 | 42.3% to 68.4% |
| Correct module | 63.5% | 33/52 | 49.9% to 75.2% |
| Correct priority | 65.4% | 34/52 | 51.8% to 76.8% |
| Out-of-scope precision | 57.1% | 4/7 | 25.0% to 84.2% |
| Out-of-scope recall | 50.0% | 4/8 | 21.5% to 78.5% |
| Accuracy above the confidence threshold | 77.3% | 17/22 | 56.6% to 89.9% |
| Tickets above the threshold | 36.7% | 22/60 | 25.6% to 49.3% |

Triage latency was 0.63 ms at p50 and 1.3 ms at p95 (Python engine, on a laptop).

**How to read this.** On the training tickets, with each ticket's whole template left out, accuracy was 92.8%. On held-out tickets it fell to 55.8%. Word matching copes with familiar phrasing and struggles when users describe a problem in new words. The confidence score helps (77.3% above the threshold, 55.8% overall on SAP tickets), but 5 of 22 confident suggestions were still wrong. That is why a person approves every ticket.

**How the test was kept fair.** The engine and threshold were committed before the held-out tickets were written (see the git history), and nothing was tuned after the first run. The same author, working with an AI assistant, wrote both sets, so real tickets could be harder.

## Document intake: PDF and scanned tickets (OCR)

Tickets often arrive as a PDF form or a phone photo of a printout. `POST /api/triage/document` takes a PDF, PNG or JPG:

1. A PDF with a text layer is read directly (pypdf).
2. A scanned PDF or an image goes through Tesseract OCR after greyscale, auto-contrast and binarisation.
3. The form's fields (Ticket ID, Reported by, Department, Date, Description) are extracted, and only the description goes to triage.
4. If the mean OCR word confidence is below 0.80, one-click approval is switched off.

**How it was tested.** `scripts/make_documents.py` renders each held-out ticket three ways: a digital PDF, a "photocopy" (150 dpi, slight rotation, blur, speckle noise, JPEG quality 55) and the same scan saved as an image-only PDF. `scripts/eval_ocr.py` measures character and word error rate (CER, WER) of the description, exact Ticket ID reads, and whether triage on the document picks the same runbook as triage on the clean text.

Results on the **second held-out set** (`--set 2`, 60 tickets that were not looked at while the OCR code was written):

| Format | CER | WER | Ticket ID exact | Same runbook as clean text | Extraction p50 / p95 |
|---|---|---|---|---|---|
| Digital PDF | 0.00% | 0.00% | 60/60 | 60/60 | 2 ms / 4 ms |
| Scanned JPG | 1.00% | 7.85% | 58/60 | 60/60 | 462 ms / 575 ms |
| Scanned PDF | 1.12% | 9.37% | 58/60 | 59/60 | 453 ms / 591 ms |

**What went wrong first, and the fixes** (found by reading the outputs on set 1):

- Scanned PDFs were re-rendered at 300 dpi, which upscaled 150 dpi pixels and added noise: CER was **56.9%**. OCR now runs on the embedded page image at its own resolution: **0.81%**.
- A stray mark before a label (`‘Department:`) merged two fields. Labels now allow leading punctuation.
- OCR misread labels and IDs (`Ticket 1D:`, `Ticket {D:-EVAL-24`, `EVAL-Ot`). Labels are matched with a small edit distance, and only the number in the ID is repaired (O→0, t→1...). Ticket ID reads went from 86.7% to 100% on set 1.
- That ID repair first assumed IDs look like `EVAL-07`. On set 2 (`EVAL2-01`) it read **0%** correctly. The repair now keeps whatever prefix was read and fixes only the part after the last separator. The set 2 ID figures above are after that fix; CER, WER and runbook agreement were not changed by it.

The one set 2 disagreement: OCR read "party" as "patty", and the runbook changed. Word-level errors in key nouns matter more than the overall CER suggests. Documents are synthetic and generated, so real phone photos (shadows, perspective, handwriting) will be harder.

```bash
python scripts/make_documents.py && python scripts/eval_ocr.py
python scripts/make_documents.py --set 2 && python scripts/eval_ocr.py --set 2
curl -F "file=@data/documents/EVAL-01_scan.jpg" http://localhost:8000/api/triage/document
```
Needs the `tesseract` and `pdftoppm` (poppler) binaries; the Docker image installs both.

## Batch ETL pipeline in Apache Airflow

Besides the one-ticket API, the documents can be processed in batches. `pipeline/etl.py` is a four-step ETL, and `dags/erp_ticket_intake.py` schedules it daily in Airflow 3 (TaskFlow API, 2 retries per task, one run at a time):

```
extract  ->  transform  ->  quality_gate  ->  load
pypdf or     redact,        stop the run       dt=YYYY-MM-DD/
Tesseract    triage,        on bad input       tickets.jsonl, summary.csv, quality.json
OCR          flag low OCR
```

- Tasks pass only file paths through XCom. The data is staged as JSON, so a large inbox doesn't go through the Airflow database.
- The quality gate fails the run if more than 5% of files can't be read, more than 10% have no ticket ID, or any document has no text.
- The load writes one partition per run date and replaces it on a re-run, so running the same day twice doesn't duplicate rows.
- The ETL functions are plain Python, so they're unit tested without Airflow (`tests/test_pipeline.py`).

**What a run looks like.** The CI `airflow` job runs `airflow dags test` on the 180 documents that `scripts/make_documents.py` makes from the first held-out set (60 digital PDFs, 60 scanned JPGs, 60 scanned PDFs). All 180 were extracted and triaged, none failed, 2 came out without a ticket ID (both scans), and 113 were flagged for a person to review. The whole DAG ran in about 50 seconds on a GitHub runner.

```bash
pip install "apache-airflow==3.4.0" --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-3.4.0/constraints-3.13.txt"
python scripts/make_documents.py
export AIRFLOW__CORE__DAGS_FOLDER=$PWD/dags
airflow db migrate && airflow dags test erp_ticket_intake 2026-12-10
cat var/pipeline/warehouse/dt=2026-12-10/quality.json
```
Set `ERP_INBOX_DIR` to read another folder and `ERP_PIPELINE_DIR` to write somewhere else.

## How it works

```
 ticket
   |
   v
 normalise ------ synonyms (Hinglish, SAP jargon), typo correction,
   |              T-codes and error codes as strong features
   v
 TF-IDF + cosine search over past tickets and runbooks  <----------+
   |                                                               |
   v                                                               |
 weighted vote --> runbook, module, confidence                     |
   |                                                               |
   +-- priority rules --> P1 to P4                                 |
   +-- redaction --> optional LLM agent: search, read, submit      |
   v                                                               |
 engineer: approve / edit / escalate -- approved tickets ----------+
```

The engine exists twice: in Python for the API, and in TypeScript so that the demo runs fully in the browser. Both read the same files in `data/`. A test checks that they agree on all 60 held-out tickets.

| Folder | Contents |
|---|---|
| `engine/` | Python search engine and LLM agent |
| `api/` | FastAPI service |
| `web/` | TypeScript dashboard, built into `docs/` for GitHub Pages |
| `data/` | Runbooks, tickets and the shared engine config |
| `scripts/` | Training data generator, threshold tuning, evaluation |
| `pipeline/` | Batch ETL: extract, transform, quality check, load |
| `dags/` | Airflow DAG that schedules the batch ETL |
| `intake-dotnet/` | ASP.NET Core (C#) ticket-intake API in front of the Python triage API |

## Ticket intake API (.NET)

`intake-dotnet/` is an ASP.NET Core 8 (C#) service that collects tickets, validates them, redacts PII with the same rules as the Python engine, calls `POST /api/triage`, and stores the result. If the triage API is down, tickets are kept as `pending_triage` and can be retried; an `Idempotency-Key` header stops duplicates. Its 10 tests run in CI, and all 60 held-out tickets went through it and the Python API end to end (p95 6.5 ms). See [intake-dotnet/README.md](intake-dotnet/README.md) and [openapi.yaml](intake-dotnet/openapi.yaml).

## Run it

API, on http://localhost:8000/docs:

```bash
pip install -r requirements-dev.txt
uvicorn api.main:app
```

Or with Docker:

```bash
docker compose up --build
```

Dashboard:

```bash
cd web && npm ci && npm run dev
```

Tests and evaluation:

```bash
pytest -q
python scripts/eval.py
cd web && npm test
```

| Endpoint | Purpose |
|---|---|
| `POST /api/triage` | Triage a ticket: `{"text": "...", "use_llm": false}` |
| `POST /api/feedback` | Record a decision: `{"text": "...", "action": "approve"}`, or `edit` or `escalate` |
| `POST /api/triage/document` | Triage a PDF, PNG or JPG ticket (multipart `file`), with OCR for scans |
| `GET /api/runbooks` | List the runbooks |
| `GET /health` | Health check |

## Optional LLM agent

Word matching struggles when users describe a problem in new words. The agent (Gemini tool calling) is there for those tickets. It can:

1. `search_incidents`: look up past tickets, after restating the problem in SAP terms.
2. `read_runbook`: check that a runbook fits.
3. `submit_triage`: suggest the runbook, priority and reply.

Guardrails:

- It only gets redacted ticket text, and its tools cannot change anything.
- It cannot submit a runbook it has not read.
- If it disagrees with the search engine, one-click approval is switched off. It can add a review, never remove one.
- If it fails, the search engine's result stands.

Set `GEMINI_API_KEY` for the API and send `"use_llm": true`, or enter a key in the dashboard, where it stays in memory. Everything else works without a key.

**Not evaluated yet.** The agent is tested with a scripted model only. `python scripts/eval_agent.py` compares it with the search engine on a second held-out set, written after the agent was committed.

## Limitations

- Synthetic data only, and a small test set with wide intervals.
- Not connected to SAP or to a ticketing tool.
- Out-of-scope detection is weak: it caught 4 of 8 held-out cases.
- Confidence is a score, not a calibrated probability.
- Redaction is rule-based. It catches emails, phone numbers and common ways of writing names and user IDs, but can miss a name with no cue such as "my name is".
- The API has no login. Do not expose it publicly.
- The LLM agent has not been run against the live Gemini service yet.

## Licence

[MIT](LICENSE)
