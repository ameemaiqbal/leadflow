import httpx
import pytest

from app.config import settings
from app.services import ai
from app.services.leads import clean_lead_data, create_lead


def test_offline_draft_uses_only_facts_and_has_unsubscribe(db, lead_data):
    lead = create_lead(db, clean_lead_data(lead_data))
    d = ai.generate_message(lead)
    assert d.generated_by == "offline-template"
    assert "Ayesha" in d.body and "Indus Freight" in d.subject
    assert ai.UNSUBSCRIBE_LINE in d.body
    assert d.warnings == []
    assert d.facts["Company"] == "Indus Freight"
    assert "Email" not in d.facts  # contact details are not given to the AI


def test_grounding_check_flags_invented_claims():
    facts = {"Company": "Indus Freight", "Number of employees": "120"}
    text = ("Congratulations on your recent funding! You grew 45% last year. "
            "See indus-freight-news.com. Hi [First Name]. We work with 120 staff teams. Book a 15-minute call.")
    w = " ".join(ai.grounding_check(text, facts))
    assert "45%" in w
    assert "congratulations" in w and "funding" in w
    assert "indus-freight-news.com" in w
    assert "[First Name]" in w
    assert "'120'" not in w      # backed by the facts
    assert "'15'" not in w       # meeting length, not a claim


def test_provider_failure_falls_back_to_offline(db, lead_data, monkeypatch):
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    lead = create_lead(db, clean_lead_data(lead_data))
    d = ai.generate_message(lead)
    assert d.generated_by == "offline-template"
    assert any("AI provider failed" in w for w in d.warnings)


def test_llm_output_is_parsed_and_checked(db, lead_data, monkeypatch):
    monkeypatch.setattr(settings, "ai_provider", "groq")
    monkeypatch.setitem(ai.PROVIDERS, "groq", lambda s, u: '```json\n{"subject": "Hello", '
                        '"body": "Hi Ayesha, I saw your recent award. We help 300 firms."}\n```')
    lead = create_lead(db, clean_lead_data(lead_data))
    d = ai.generate_message(lead)
    assert d.generated_by.startswith("groq")
    assert any("300" in w for w in d.warnings)
    assert any("award" in w for w in d.warnings)


def test_offline_summary_mentions_score_and_reasons(db, lead_data):
    lead = create_lead(db, clean_lead_data(lead_data))
    text, source = ai.summarize(lead)
    assert source == "offline-template"
    assert f"{lead.score}/100" in text and "Decision maker" in text


@pytest.fixture
def fake_gemini(monkeypatch):
    """Replace the network and the clock: replies come from a list, waits are only recorded."""
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    replies, waits = [], []
    monkeypatch.setattr(ai.httpx, "post", lambda *a, **k: replies.pop(0))
    monkeypatch.setattr(ai.time, "sleep", waits.append)
    return replies, waits


def gemini_ok():
    text = '{"subject": "Hello", "body": "Hi Ayesha, would a short call be useful?"}'
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}]})


def test_gemini_busy_is_retried_until_it_works(db, lead_data, fake_gemini):
    replies, waits = fake_gemini
    replies += [httpx.Response(503, text="busy"), httpx.Response(503, text="busy"), gemini_ok()]
    d = ai.generate_message(create_lead(db, clean_lead_data(lead_data)))
    assert d.generated_by.startswith("gemini")
    assert d.warnings == []
    assert waits == [2, 4]


def test_gemini_still_busy_after_three_tries_uses_template(db, lead_data, fake_gemini):
    replies, waits = fake_gemini
    replies += [httpx.Response(503, text="busy") for _ in range(4)]
    d = ai.generate_message(create_lead(db, clean_lead_data(lead_data)))
    assert d.generated_by == "offline-template"
    assert any("HTTP 503 (try 3 of 3)" in w for w in d.warnings)
    assert len(replies) == 1     # exactly 3 calls were made
    assert waits == [2, 4]       # no useless wait after the last try


@pytest.mark.parametrize("status", [400, 404, 429])
def test_gemini_other_errors_are_not_retried(db, lead_data, fake_gemini, status):
    replies, waits = fake_gemini
    replies += [httpx.Response(status, text="error"), gemini_ok()]
    d = ai.generate_message(create_lead(db, clean_lead_data(lead_data)))
    assert d.generated_by == "offline-template"
    assert len(replies) == 1 and waits == []
