import json
from pathlib import Path

import pytest

from engine import load_engine
from engine.index import edit_distance
from engine.llm import build_prompt, draft_with_gemini
from engine.priority import assign_priority

DATA = Path(__file__).resolve().parent.parent / "data"


# Normaliser

def test_synonyms_map_hinglish_and_jargon(engine):
    words = engine.normaliser.words
    assert words("godown me maal kam hai") == words("warehouse stock shortage")
    assert words("Purchase Order") == ["po"]


def test_words_drop_document_numbers_and_tcodes(engine):
    assert engine.normaliser.words("PO 4500012345 ME29N") == ["po"]


@pytest.mark.parametrize("text,expected", [
    ("cannot release in me29n", ["ME29N"]),
    ("MIGO then SU53, MIGO again", ["MIGO", "SU53"]),
    ("run PC00_M40_CALC", ["PC00_M40_CALC"]),
    ("migorate the amigo", []),
])
def test_tcode_extraction(engine, text, expected):
    assert engine.normaliser.extract_tcodes(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("error M7 021", ["M7 021"]),
    ("F5201 in FB50", ["F5 201"]),
    ("IDoc status 51", ["STATUS 51"]),
    ("status of PO 4500012345", []),
])
def test_error_code_extraction(engine, text, expected):
    assert engine.normaliser.extract_errors(text) == expected


def test_typo_is_corrected_to_known_word(engine):
    assert engine.index.correct("autorization") == "authorization"
    assert edit_distance("form", "from") == 1


# Redaction

@pytest.mark.parametrize("secret,text", [
    ("asha.k@example.com", "mail asha.k@example.com please"),
    ("98765 43210", "call 98765 43210"),
    ("9876543210", "my no 9876543210"),
    ("+91-98765-43210", "reach me +91-98765-43210"),
    ("022-2345 6789", "phone 022-2345 6789"),
    ("JSMITH", "user JSMITH cannot post"),
    ("rkumar01", "user id rkumar01"),
    ("Ravi Kumar", "My name is Ravi Kumar"),
    ("Priya Shah", "Regards,\nPriya Shah"),
])
def test_redaction_removes_personal_data(engine, secret, text):
    assert secret not in engine.redact(text)


def test_redaction_keeps_sap_references(engine):
    text = "PO 4500012345 MIGO M7 021 material MAT12345, user locked in SU01"
    assert engine.redact(text) == text


def test_llm_prompt_has_no_personal_data(engine):
    text = engine.redact("PO stuck, call 9876543210 or mail a.b@example.com")
    prompt = build_prompt(text, engine.runbooks["RB-MM-01"])
    assert "9876543210" not in prompt and "a.b@example.com" not in prompt


def test_no_key_means_no_llm_call(engine, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert draft_with_gemini("text", engine.runbooks["RB-MM-01"]) is None


# Priority

@pytest.mark.parametrize("text,default,expected", [
    ("Production system down", "P2", "P1"),
    ("nobody can log in", "P3", "P1"),
    ("month end blocked, period closed", "P2", "P1"),
    ("urgent, customer waiting", "P3", "P2"),
    ("not urgent, just asking", "P3", "P4"),
    ("PO is pending", "P3", "P3"),
    ("urgent", "P1", "P1"),
])
def test_priority_rules(engine, text, default, expected):
    assert assign_priority(text, engine.config["priority_rules"], default)[0] == expected


# Triage

def test_clear_ticket_is_confident_with_runbook(engine):
    r = engine.triage("IDoc status 51 for invoice, please check")
    assert r["runbook_id"] == "RB-INT-01" and not r["needs_review"]


def test_three_similar_tickets_from_different_templates(engine):
    similar = engine.triage("user locked in SU01")["similar"]
    assert len(similar) == 3 and len({s["text"] for s in similar}) == 3


@pytest.mark.parametrize("text", ["My laptop is broken", "Wi-Fi is not working", "I want to apply for leave"])
def test_out_of_scope_is_routed_away(engine, text):
    r = engine.triage(text)
    assert r["out_of_scope"] and r["runbook_id"] is None


def test_gibberish_needs_human_review(engine):
    r = engine.triage("qqq zzz 123")
    assert r["confidence"] == 0 and r["needs_review"] and r["module"] == "Unclassified"


def test_learning_adds_redacted_ticket_and_changes_result():
    engine = load_engine()
    text = "zorblatt widget flickers, mail a.b@example.com"
    assert engine.triage(text)["needs_review"]
    stored = engine.learn("FB-1", text, "RB-BC-02", "P3")
    assert "a.b@example.com" not in stored["text"]
    assert engine.triage(text)["runbook_id"] == "RB-BC-02"


# Data

def test_eval_tickets_are_not_in_train():
    train = {t["text"].lower() for t in json.loads((DATA / "tickets_train.json").read_text())}
    held_out = {t["text"].lower() for t in json.loads((DATA / "tickets_eval.json").read_text())}
    assert len(held_out) == 60 and not train & held_out
