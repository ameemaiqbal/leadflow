import csv
import io
from datetime import timedelta
from email import message_from_bytes
from email.policy import default

import pytest

from app.config import settings
from app.services import outreach
from app.services.leads import clean_lead_data, create_lead, unsubscribe


@pytest.fixture
def lead(db, lead_data):
    lead = create_lead(db, clean_lead_data(lead_data))
    db.commit()
    return lead


def test_unapproved_message_cannot_be_sent_or_exported(db, lead):
    m = outreach.create_draft(db, lead)
    for fn in (outreach.mark_sent_manually, outreach.export_eml, outreach.send_via_smtp):
        with pytest.raises(outreach.OutreachError):
            fn(db, m)
    with pytest.raises(outreach.OutreachError):
        outreach.export_csv(db, [m])


def test_hold_and_reject_paths(db, lead):
    m = outreach.create_draft(db, lead)
    outreach.transition(db, m, "hold", "check pricing first")
    assert m.status == "on_hold" and m.reviewer_note == "check pricing first"
    outreach.transition(db, m, "reject")
    assert m.status == "rejected"
    with pytest.raises(outreach.OutreachError):
        outreach.transition(db, m, "approve")  # rejected must be reopened first
    outreach.transition(db, m, "reopen")
    assert m.status == "draft"


def test_editing_an_approved_message_requires_reapproval(db, lead):
    m = outreach.create_draft(db, lead)
    outreach.transition(db, m, "approve")
    outreach.edit_message(db, m, m.subject, m.body + "\nP.S. We grew 300% last year.")
    assert m.status == "draft" and m.approved_at is None and m.edited
    assert any("300%" in w for w in m.warning_list)  # edits are fact-checked too


def test_mark_sent_updates_lead_and_schedules_followup(db, lead):
    m = outreach.create_draft(db, lead)
    outreach.transition(db, m, "approve")
    outreach.mark_sent_manually(db, m)
    assert m.status == "sent" and m.sent_via == "manual"
    assert lead.status == "contacted"
    assert len(lead.open_followups) == 1
    with pytest.raises(outreach.OutreachError):
        outreach.edit_message(db, m, "x", "y")  # sent messages are immutable


def test_follow_up_draft_references_previous_message(db, lead):
    m = outreach.create_draft(db, lead)
    outreach.transition(db, m, "approve")
    outreach.mark_sent_manually(db, m)
    f = outreach.create_draft(db, lead, kind="follow_up")
    assert f.subject.startswith("Re: ") and m.subject in f.subject


def test_unsubscribed_lead_is_blocked_everywhere(db, lead):
    m = outreach.create_draft(db, lead)
    outreach.transition(db, m, "approve")
    unsubscribe(db, lead)
    assert m.status == "rejected"
    with pytest.raises(outreach.OutreachError):
        outreach.create_draft(db, lead)
    with pytest.raises(outreach.OutreachError):
        outreach.mark_sent_manually(db, m)


def test_csv_export_escapes_formulas(db, lead_data):
    lead = create_lead(db, clean_lead_data(lead_data | {"company": "=HYPERLINK(\"http://evil\")"}))
    m = outreach.create_draft(db, lead)
    outreach.transition(db, m, "approve")
    rows = list(csv.reader(io.StringIO(outreach.export_csv(db, [m]))))
    assert rows[1][4].startswith("'=")


def test_eml_has_unsubscribe_header(db, lead):
    m = outreach.create_draft(db, lead)
    outreach.transition(db, m, "approve")
    eml = outreach.export_eml(db, m).decode()
    assert "List-Unsubscribe:" in eml and "To: Ayesha Khan <ayesha.khan@indusfreight.example>" in eml


def test_eml_uses_crlf_so_outlook_reads_long_lines(db, lead):
    m = outreach.create_draft(db, lead)
    m.body = "Hi Bilal,\n\n" + "We remove repetitive manual work such as data entry and reporting. " * 4 + "\n\nBest regards,\n"
    outreach.transition(db, m, "approve")
    eml = outreach.export_eml(db, m)
    assert b"=\r\n" in eml  # the long line really was wrapped
    assert b"\n" not in eml.replace(b"\r\n", b"")  # every line ends with CRLF
    parsed = message_from_bytes(eml, policy=default)
    assert parsed.get_content().replace("\r\n", "\n") == m.body


def approved(db, lead):
    m = outreach.create_draft(db, lead)
    outreach.transition(db, m, "approve")
    return m


def test_daily_limit_blocks_every_way_out(db, lead, monkeypatch):
    monkeypatch.setattr(settings, "daily_send_limit", 1)
    monkeypatch.setattr(settings, "smtp_host", "smtp.example")
    monkeypatch.setattr(settings, "smtp_username", "user")
    monkeypatch.setattr(settings, "smtp_password", "pass")
    monkeypatch.setattr(outreach.smtplib, "SMTP", lambda *a, **k: pytest.fail("tried to send an email"))
    first, second = approved(db, lead), approved(db, lead)
    with pytest.raises(outreach.OutreachError, match="Daily sending limit"):
        outreach.export_csv(db, [first, second])  # 2 messages in one file, only 1 allowed
    outreach.mark_sent_manually(db, first)
    db.commit()
    for send in (outreach.send_via_smtp, outreach.export_eml, lambda db, m: outreach.export_csv(db, [m])):
        with pytest.raises(outreach.OutreachError, match="1 of 1"):
            send(db, second)
    assert second.status == "approved"
    outreach.mark_sent_manually(db, second)  # already sent by hand: must still be recorded
    assert second.status == "sent"


def test_daily_limit_starts_again_the_next_day(db, lead, monkeypatch):
    monkeypatch.setattr(settings, "daily_send_limit", 1)
    first, second = approved(db, lead), approved(db, lead)
    outreach.mark_sent_manually(db, first)
    db.commit()
    assert outreach.limit_message(db)
    first.sent_at -= timedelta(days=1)
    db.commit()
    assert outreach.export_eml(db, second)
