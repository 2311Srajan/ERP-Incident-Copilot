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
