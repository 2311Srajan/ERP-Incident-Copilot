import pytest
from fastapi.testclient import TestClient

from api.main import create_app

CLEAR = "IDoc status 51 for invoice, please check"
VAGUE = "Something is wrong with the report numbers since yesterday"


@pytest.fixture
def path(tmp_path):
    return tmp_path / "feedback.jsonl"


@pytest.fixture
def client(path):
    return TestClient(create_app(path))


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_runbooks(client):
    assert len(client.get("/api/runbooks").json()) == 26


def test_triage_works_without_the_agent(client):
    body = client.post("/api/triage", json={"text": CLEAR}).json()
    assert body["runbook"]["id"] == "RB-INT-01"
    assert body["agent"] is None


def test_triage_rejects_empty_text(client):
    assert client.post("/api/triage", json={"text": ""}).status_code == 422


def test_agent_answer_is_used(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    answer = {"label": "RB-MM-01", "priority": "P2", "reason": "why", "reply": "Drafted", "steps": []}
    monkeypatch.setattr("api.main.run_agent", lambda *args, **kwargs: answer)
    body = client.post("/api/triage", json={"text": CLEAR, "use_llm": True}).json()
    assert body["runbook"]["id"] == "RB-MM-01" and body["draft_reply"] == "Drafted"
    assert body["needs_review"], "the agent and the search engine disagree"


def test_agent_failure_falls_back_to_search_result(client, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("network")
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr("api.main.run_agent", fail)
    body = client.post("/api/triage", json={"text": CLEAR, "use_llm": True}).json()
    assert body["runbook"]["id"] == "RB-INT-01" and body["agent"] is None


def test_approve_is_refused_below_threshold(client):
    assert client.post("/api/feedback", json={"text": VAGUE, "action": "approve"}).status_code == 409


def test_approved_ticket_is_indexed_and_survives_restart(client, path):
    before = client.get("/health").json()["tickets_indexed"]
    body = client.post("/api/feedback", json={"text": CLEAR, "action": "approve"}).json()
    assert body["learned"]
    assert client.get("/health").json()["tickets_indexed"] == before + 1
    assert TestClient(create_app(path)).get("/health").json()["tickets_indexed"] == before + 1


def test_edit_can_correct_the_runbook(client):
    body = client.post("/api/feedback", json={"text": VAGUE, "action": "edit", "runbook_id": "RB-BC-01"}).json()
    assert body["runbook_id"] == "RB-BC-01" and body["learned"]


def test_edit_with_unknown_runbook_is_rejected(client):
    body = {"text": VAGUE, "action": "edit", "runbook_id": "NOPE"}
    assert client.post("/api/feedback", json=body).status_code == 422


def test_escalated_ticket_is_logged_but_not_learned(client, path):
    body = client.post("/api/feedback", json={"text": VAGUE + " a.b@example.com", "action": "escalate"}).json()
    assert not body["learned"]
    assert "a.b@example.com" not in path.read_text()
