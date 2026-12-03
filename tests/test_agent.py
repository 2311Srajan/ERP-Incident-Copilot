import copy
import json

from engine.agent import merge, run_agent

SUBMIT = {"priority": "P3", "reason": "why", "reply": "Hello"}


def turn(name, **args):
    return {"role": "model", "parts": [{"functionCall": {"name": name, "args": args, "id": "c1"},
                                        "thoughtSignature": "sig"}]}


class FakeModel:
    """Plays back scripted turns and keeps every request it was sent."""

    def __init__(self, *turns):
        self.turns = list(turns)
        self.requests = []

    def __call__(self, body):
        self.requests.append(copy.deepcopy(body))
        return self.turns.pop(0) if len(self.turns) > 1 else self.turns[0]


def test_agent_searches_reads_and_submits(engine):
    model = FakeModel(turn("search_incidents", query="PO release"), turn("read_runbook", runbook_id="RB-MM-01"),
                      turn("submit_triage", runbook_id="RB-MM-01", **SUBMIT))
    answer = run_agent(engine, "boss approved but PO is stuck", model)
    assert answer["label"] == "RB-MM-01"
    assert answer["steps"] == ["Searched: PO release", "Read runbook RB-MM-01"]


def test_agent_never_sees_personal_data(engine):
    model = FakeModel(turn("submit_triage", runbook_id="UNKNOWN", **SUBMIT))
    run_agent(engine, "stuck, call 98765 43210 or a.b@example.com", model)
    sent = json.dumps(model.requests)
    assert "43210" not in sent and "a.b@example.com" not in sent


def test_runbook_must_be_read_before_submitting(engine):
    model = FakeModel(turn("submit_triage", runbook_id="RB-MM-01", **SUBMIT))
    assert run_agent(engine, "PO stuck", model) is None
    assert "error" in model.requests[1]["contents"][-1]["parts"][0]["functionResponse"]["response"]


def test_model_turn_is_returned_unchanged_with_call_id(engine):
    first = turn("read_runbook", runbook_id="RB-MM-01")
    model = FakeModel(first, turn("submit_triage", runbook_id="RB-MM-01", **SUBMIT))
    run_agent(engine, "PO stuck", model)
    contents = model.requests[1]["contents"]
    assert contents[1] == first
    assert contents[2]["parts"][0]["functionResponse"]["id"] == "c1"


def test_text_only_answer_is_not_accepted(engine):
    assert run_agent(engine, "PO stuck", FakeModel({"parts": [{"text": "Done"}]})) is None


def test_agreement_does_not_remove_a_review(engine):
    base = {**engine.triage("IDoc status 51 for invoice"), "needs_review": True}
    answer = {"label": "RB-INT-01", "steps": [], **SUBMIT}
    assert merge(engine, base, answer)["needs_review"]
    assert not merge(engine, {**base, "needs_review": False}, answer)["needs_review"]
