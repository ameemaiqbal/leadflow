"""End-to-end tests through the HTTP interface, the same way a user clicks through the app."""
import re

import pytest

from app.config import BUILT_IN_STATUSES, Settings, settings
from app.models import LEAD_STATUSES

from .conftest import DATA


def test_all_pages_load(client):
    for url in ["/", "/leads", "/leads/new", "/import", "/messages", "/followups", "/leads/duplicates",
                "/api/leads", "/api/stats", "/docs"]:
        assert client.get(url).status_code == 200, url


def test_add_lead_blocks_exact_and_confirms_likely_duplicates(client, lead_data):
    r = client.post("/leads/new", data=lead_data, follow_redirects=False)
    assert r.status_code == 303
    r = client.post("/leads/new", data=lead_data | {"email": "AYESHA.KHAN@indusfreight.example"})
    assert r.status_code == 409 and "already exists" in r.text
    likely = lead_data | {"first_name": "Aisha", "email": "aisha@indusfreight.example", "phone": ""}
    r = client.post("/leads/new", data=likely)
    assert r.status_code == 409 and "save it anyway" in r.text
    r = client.post("/leads/new", data=likely | {"confirm_duplicate": "yes"}, follow_redirects=False)
    assert r.status_code == 303
    assert len(client.get("/api/leads").json()) == 2


def test_validation_errors_are_shown(client):
    r = client.post("/leads/new", data={"first_name": "No", "company": "Contact"})
    assert r.status_code == 422 and "email or a phone" in r.text


def test_full_workflow(client):
    # import
    r = client.post("/import", files={"file": ("leads.csv", (DATA / "sample_leads.csv").read_bytes(), "text/csv")})
    token = re.search(r"/import/([a-f0-9]{32})/commit", r.text).group(1)
    r = client.post(f"/import/{token}/commit", data={"duplicate_action": "skip", "likely_action": "skip"})
    assert "60 added" in r.text
    top = client.get("/api/leads").json()[0]
    # analyse, draft, approve, send
    assert client.post(f"/leads/{top['id']}/analyze").status_code == 200
    r = client.post(f"/leads/{top['id']}/messages", data={"channel": "email", "tone": "friendly"},
                    follow_redirects=False)
    mid = int(re.search(r"/messages/(\d+)", r.headers["location"]).group(1))
    r = client.get(f"/messages/{mid}/eml", follow_redirects=True)
    assert "Only approved messages" in r.text
    client.post(f"/messages/{mid}/approve")
    assert client.get(f"/messages/{mid}/eml").headers["content-type"].startswith("message/rfc822")
    client.post(f"/messages/{mid}/mark-sent")
    lead = client.get(f"/api/leads/{top['id']}").json()
    assert lead["status"] == "contacted"
    assert "upcoming" in client.get("/followups").text
    # reply received closes follow-ups
    client.post(f"/leads/{top['id']}/log", data={"type": "reply_received", "description": "Wants a call"})
    assert client.get(f"/api/leads/{top['id']}").json()["status"] == "replied"
    assert "Nothing here" in client.get("/followups").text


def test_bulk_generate_creates_drafts_only(client):
    r = client.post("/import", files={"file": ("l.csv", (DATA / "sample_leads.csv").read_bytes(), "text/csv")})
    token = re.search(r"/import/([a-f0-9]{32})/commit", r.text).group(1)
    client.post(f"/import/{token}/commit")
    r = client.post("/messages/bulk-generate", data={"limit": 3})
    assert "Created 3 draft(s)" in r.text
    assert client.get("/api/stats").json()["by_msg"] == {"draft": 3, "approved": 0, "on_hold": 0,
                                                         "rejected": 0, "sent": 0}


def test_import_rejects_non_csv_and_bad_tokens(client):
    r = client.post("/import", files={"file": ("x.txt", b"hello", "text/plain")})
    assert r.status_code == 400
    assert client.post("/import/..%2F..%2Fetc/commit").status_code == 404
    assert client.post("/import/" + "a" * 32 + "/commit").status_code == 404


def test_api_rejects_duplicates(client, lead_data):
    payload = lead_data | {"company_size": 120}
    assert client.post("/api/leads", json=payload).status_code == 201
    r = client.post("/api/leads", json=payload)
    assert r.status_code == 409


def test_basic_auth_when_configured(client, monkeypatch):
    monkeypatch.setattr(settings, "app_username", "admin")
    monkeypatch.setattr(settings, "app_password", "s3cret")
    assert client.get("/").status_code == 401
    assert client.get("/", auth=("admin", "wrong")).status_code == 401
    assert client.get("/", auth=("admin", "s3cret")).status_code == 200


def test_html_is_escaped(client, lead_data):
    client.post("/leads/new", data=lead_data | {"first_name": "<script>alert(1)</script>"})
    assert "<script>alert(1)</script>" not in client.get("/leads").text


@pytest.mark.parametrize("value, expected", [
    ("", BUILT_IN_STATUSES),
    ("New, Contacted, Replied, Meeting, qualified, won, lost, unsubscribed, meeting",
     ["new", "contacted", "replied", "meeting", "qualified", "won", "lost", "unsubscribed"]),
    ("new, meeting", ["new", "meeting", "contacted", "replied", "qualified", "won", "lost", "unsubscribed"]),
])
def test_statuses_come_from_env_and_built_in_ones_always_stay(monkeypatch, value, expected):
    monkeypatch.setenv("LEAD_STATUSES", value)
    assert Settings().lead_statuses == expected


def test_custom_status_works_and_is_not_lost_when_removed(client, lead_data):
    LEAD_STATUSES.append("meeting")
    try:
        client.post("/leads/new", data=lead_data)
        assert "Status set to meeting" in client.post("/leads/1/status", data={"status": "meeting"}).text
        assert "ayesha.khan" in client.get("/leads/export.csv?status=meeting").text
        assert client.get("/api/stats").json()["by_status"]["meeting"] == 1
    finally:
        LEAD_STATUSES.remove("meeting")
    # "meeting" is gone from the settings, but the lead still has it
    assert "<option selected>meeting</option>" in client.get("/leads/1").text
    assert client.get("/api/stats").json()["by_status"]["meeting"] == 1
    assert "Unknown status" in client.post("/leads/1/status", data={"status": "nonsense"}).text


def test_daily_limit_is_shown_instead_of_the_send_buttons(client, lead_data, monkeypatch):
    client.post("/leads/new", data=lead_data)
    client.post("/leads/1/messages")
    client.post("/messages/1/approve")
    assert "Download .eml" in client.get("/messages/1").text
    monkeypatch.setattr(settings, "daily_send_limit", 0)
    page = client.get("/messages/1").text
    assert "Daily sending limit" in page and "mark as sent" in page
    assert "Download .eml" not in page and "Open in mail app" not in page and "Copy text" not in page
    assert "Daily sending limit" in client.get("/messages/export.csv").text
