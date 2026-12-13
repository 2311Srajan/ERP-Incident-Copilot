# Ticket Intake API (.NET)

An ASP.NET Core 8 (C#) service in front of the Python triage engine. It collects tickets from a portal, email, phone or document source, checks and redacts them, asks the Python API (`POST /api/triage`) for the module, priority and runbook, and stores the result.

> **All data is synthetic**, as in the rest of this repo.

```
client --> .NET Intake API --> validate --> redact PII --> Python triage API (FastAPI)
                 |                                              |
                 +------ JSON Lines store <---- result ---------+
                          (pending_triage if the triage API is down; retry later)
```

## What it does

- **Validates** each ticket (text 3 to 5000 characters, known source) and returns field-level `400` errors.
- **Redacts** emails, phone numbers and user IDs before the text is stored or sent anywhere. It reads the same rules from `data/engine_config.json` as the Python and TypeScript engines, and a test checks its output matches the Python engine exactly.
- **Never loses a ticket:** if the triage API is down or slow (5 s timeout), the ticket is saved as `pending_triage` and `POST /api/tickets/{id}/retry-triage` completes it later.
- **No duplicates:** an `Idempotency-Key` header makes resubmitting the same email or form safe.
- **Reports:** `GET /api/stats` counts tickets by status, module and priority, and how many need review.

The full API spec is in [openapi.yaml](openapi.yaml).

| Endpoint | Purpose |
|---|---|
| `POST /api/tickets` | Submit a ticket |
| `GET /api/tickets?status=&module=` | List and filter tickets |
| `GET /api/tickets/{id}` | One ticket |
| `POST /api/tickets/{id}/retry-triage` | Retry triage for a pending ticket |
| `GET /api/stats` | Counts for a dashboard |
| `GET /health` | Health check |

## Results

**Tests:** 10 tests, all passing: validation, redaction (including exact parity with the Python engine), store reload after restart, idempotency, triage outage and retry, stats, and a real HTTP call to a stand-in for the Python API. They run in CI.

**End to end:** the 60 held-out tickets in `data/tickets_eval.json` were sent one at a time to this service, running against the real Python triage API. All 60 were triaged and stored; latency through both services was 3.2 ms at p50 and 6.5 ms at p95 (one run, both services on one machine, release build).

## Run it

Needs the .NET 8 SDK. Start the Python API first (`uvicorn api.main:app`, from the repo root), then:

```bash
cd intake-dotnet/IntakeService
dotnet run --urls http://localhost:5080
```

```bash
curl -X POST localhost:5080/api/tickets -H "Content-Type: application/json" \
  -H "Idempotency-Key: mail-001" \
  -d '{"text":"PO 4500012345 stuck in approval, call 98765 43210","reportedBy":"Ravi","source":"email"}'
curl localhost:5080/api/stats
```

Settings (environment variables): `Intake__TriageUrl` (default `http://localhost:8000`), `Intake__StorePath` (default `var/intake/tickets.jsonl`), `Intake__ConfigPath` (default `../data/engine_config.json`).

## Tests

```bash
cd intake-dotnet/IntakeService.Tests
dotnet run
```

The tests use a small built-in runner instead of xUnit, so they need no NuGet packages.

## Limits

- The store is a JSON Lines file, fine for a demo; a real deployment would use a database.
- IDs are sequential per store file, so one store file should have one writer.
