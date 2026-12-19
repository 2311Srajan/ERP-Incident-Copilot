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

`python scripts/eval.py` scores the engine on two held-out sets of 60 tickets each (52 SAP, 8 out of scope). `--set 2` runs the second one. Full output: [set 1](reports/eval_results.json), [set 2](reports/eval_results_set2.json).

| Measure | Set 1 before | **Set 1 now** | Set 2 before | **Set 2 now** |
|---|---|---|---|---|
| Correct runbook (1 of 26) | 55.8% (29/52) | **71.2% (37/52)** | 61.5% (32/52) | **76.9% (40/52)** |
| Correct module | 63.5% (33/52) | **75.0% (39/52)** | 69.2% (36/52) | **82.7% (43/52)** |
| Correct priority | 65.4% (34/52) | **73.1% (38/52)** | 75.0% (39/52) | **69.2% (36/52)** |
| Out-of-scope recall | 4/8 | **6/8** | 2/8 | **4/8** |
| Accuracy above the confidence threshold | 77.3% (17/22) | **95.2% (20/21)** | 90.0% (18/20) | **100% (16/16)** |
| Tickets above the threshold | 36.7% | **35.0%** | 33.3% | **26.7%** |

Over both sets the correct runbook rate went from 58.7% (61/104) to **74.0% (77/104)**, 95% interval 64.9% to 81.5%. Triage latency was 0.65 ms at p50 and 1.1 ms at p95 (Python engine).

**What changed.** The first version knew mostly SAP wording, so it missed tickets in plain language ("my boss never got the purchase order to sign off"). [data/paraphrases.json](data/paraphrases.json) adds 210 plain-language training tickets in English and Hinglish. The threshold was then re-tuned on training tickets only, from 0.6 to 0.7.

**How to read this.** About 1 in 4 runbooks is still wrong, so a person approves every ticket. Priority got worse on set 2. Confident suggestions are now more reliable, but only about 3 in 10 tickets reach the threshold.

**How the test was kept fair.** The new training tickets were written without opening either held-out file, none of them matches a held-out ticket, and the change was committed before scoring. Both sets were scored once after it and nothing was tuned on the result. Two limits: both sets had already been used to score the earlier version, and an AI assistant helped write the training and test tickets, so real tickets could be harder.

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
| Scanned PDF | 1.12% | 9.37% | 58/60 | 60/60 | 453 ms / 591 ms |

**What went wrong first, and the fixes** (found by reading the outputs on set 1):

- Scanned PDFs were re-rendered at 300 dpi, which upscaled 150 dpi pixels and added noise: CER was **56.9%**. OCR now runs on the embedded page image at its own resolution: **0.81%**.
- A stray mark before a label (`‘Department:`) merged two fields. Labels now allow leading punctuation.
- OCR misread labels and IDs (`Ticket 1D:`, `Ticket {D:-EVAL-24`, `EVAL-Ot`). Labels are matched with a small edit distance, and only the number in the ID is repaired (O→0, t→1...). Ticket ID reads went from 86.7% to 100% on set 1.
- That ID repair first assumed IDs look like `EVAL-07`. On set 2 (`EVAL2-01`) it read **0%** correctly. The repair now keeps whatever prefix was read and fixes only the part after the last separator. The set 2 ID figures above are after that fix; CER, WER and runbook agreement were not changed by it.

With the current engine, every set 2 document got the same runbook as its clean text. The earlier engine had one mismatch: OCR read "party" as "patty", so errors in key nouns can matter more than the overall CER suggests. Documents are synthetic and generated, so real phone photos (shadows, perspective, handwriting) will be harder.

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

## RPA bot for a screen without an API

Some service desks only have a web form. [rpa/bot.py](rpa/bot.py) (Playwright) triages each ticket and types it into [a demo form](rpa/legacy_form.html), then reads the saved row back to check it.

- Confident suggestions go to **Pending approval**, the rest to **Manual review**. The bot approves nothing.
- Personal data is redacted before it is typed.
- A log stops a re-run from typing a ticket twice. Failures are logged with a screenshot.

In the test, all 60 tickets of held-out set 1 were typed and verified, and a second run skipped all 60. That checks the typing, not whether the suggestion was right.

```bash
pip install playwright==1.63.0 && playwright install chromium
python -m rpa.bot
```

## watsonx Orchestrate agent

[orchestrate/](orchestrate/) packages the engine for IBM watsonx Orchestrate: two read-only Python tools (`triage_ticket`, `get_runbook`) and a [native agent](orchestrate/agents/sap_ticket_agent.yaml) that must say when a suggestion is uncertain.

CI loads the tools and the agent spec with IBM's Agent Development Kit (2.20.0) and runs the tools locally. **It has not been deployed to an Orchestrate instance yet**, so the agent's conversations are untested. To deploy it to your own instance and ask it one test question:

```bash
./orchestrate/deploy.sh
```

It installs the kit in its own folder, then asks for your service instance URL and API key (the key is typed hidden and is not saved in this repository).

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
- Out-of-scope detection is weak: it caught 10 of 16 held-out cases.
- Confidence is a score, not a calibrated probability.
- Redaction is rule-based. It catches emails, phone numbers and common ways of writing names and user IDs, but can miss a name with no cue such as "my name is".
- The API has no login. Do not expose it publicly.
- The LLM agent has not been run against the live Gemini service yet.

## Licence

[MIT](LICENSE)
