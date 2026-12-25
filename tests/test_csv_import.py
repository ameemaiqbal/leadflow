from app.models import Lead
from app.services import csv_import
from app.services.leads import clean_lead_data, create_lead, unsubscribe

from .conftest import DATA


def test_header_aliases():
    m = csv_import.map_headers(["Full Name", "Email Address", "Company Name", "Employees", "Lead Source"])
    assert m == {"Full Name": "full_name", "Email Address": "email", "Company Name": "company",
                 "Employees": "company_size", "Lead Source": "source"}


def test_full_name_is_split(db):
    p = csv_import.build_preview(db, "Name,Email\nHira Malik,hira@acme.example\n")
    assert p.rows[0].data["first_name"] == "Hira" and p.rows[0].data["last_name"] == "Malik"


def test_sample_file_preview_flags_problems(db):
    text = (DATA / "sample_leads.csv").read_text(encoding="utf-8")
    p = csv_import.build_preview(db, text)
    assert p.count("new") == 60
    assert p.count("in_file_duplicate") == 2
    assert p.count("invalid") == 2


def test_second_batch_detects_overlap_with_saved_leads(db):
    first = csv_import.build_preview(db, (DATA / "sample_leads.csv").read_text(encoding="utf-8"))
    csv_import.commit_import(db, first)
    second = csv_import.build_preview(db, (DATA / "sample_leads_batch2.csv").read_text(encoding="utf-8"))
    assert second.count("new") == 12
    assert second.count("duplicate") == 1
    assert second.count("likely_duplicate") == 2


def test_commit_skip_vs_merge(db, lead_data):
    lead = create_lead(db, clean_lead_data(lead_data | {"city": ""}))
    db.commit()
    text = "email,first_name,last_name,city\nayesha.khan@indusfreight.example,Ayesha,Khan,Lahore\n"
    s = csv_import.commit_import(db, csv_import.build_preview(db, text), duplicate_action="skip")
    assert s.skipped == 1 and db.get(Lead, lead.id).city == ""
    s = csv_import.commit_import(db, csv_import.build_preview(db, text), duplicate_action="merge")
    assert s.merged == 1 and db.get(Lead, lead.id).city == "Lahore"
    assert db.query(Lead).count() == 1


def test_suppressed_email_is_not_imported(db, lead_data):
    lead = create_lead(db, clean_lead_data(lead_data))
    unsubscribe(db, lead)
    db.delete(lead)
    db.commit()
    p = csv_import.build_preview(db, "email,first_name\nayesha.khan@indusfreight.example,Ayesha\n")
    assert p.rows[0].status == "suppressed"


def test_missing_contact_column_is_rejected(db):
    import pytest
    from app.services.leads import ValidationError
    with pytest.raises(ValidationError):
        csv_import.build_preview(db, "name,company\nA,B\n")
