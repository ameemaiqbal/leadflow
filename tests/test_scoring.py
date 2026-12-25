from app.models import Lead
from app.services.leads import clean_lead_data, create_lead
from app.services.scoring import score_lead


def test_ideal_lead_scores_high_with_reasons(db, lead_data):
    lead = create_lead(db, clean_lead_data(lead_data))
    assert lead.priority == "High"
    assert lead.score >= 70
    texts = " ".join(r["text"] for r in lead.reasons)
    assert "Decision maker" in texts and "target industries" in texts and "referral" in texts
    # the score is exactly the (clamped) sum of the reasons shown to the user
    assert lead.score == max(0, min(100, sum(r["points"] for r in lead.reasons)))


def test_sparse_lead_scores_low(db):
    lead = create_lead(db, clean_lead_data({"company": "Unknown Co", "phone": "0300 1234567", "source": "cold_list"}))
    assert lead.priority == "Low"
    assert any("No valid email" in r["text"] for r in lead.reasons)


def test_unsubscribed_is_never_prioritised():
    lead = Lead(first_name="A", email="a@b.example", email_norm="a@b.example", job_title="CEO",
                industry="Logistics", company_size=50, source="referral", status="unsubscribed")
    score, priority, _ = score_lead(lead)
    assert priority == "Low" and score == 0


def test_interest_words_in_notes_add_points(db, lead_data):
    plain = create_lead(db, clean_lead_data(lead_data | {"notes": "", "email": "x@one.example", "phone": ""}))
    keen = create_lead(db, clean_lead_data(lead_data | {"notes": "Requested a demo", "email": "y@two.example", "phone": ""}))
    assert keen.score > plain.score
