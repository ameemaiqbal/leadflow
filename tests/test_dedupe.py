from app.services import dedupe
from app.services import normalize as n
from app.services.dedupe import Keys
from app.services.leads import clean_lead_data, create_lead


def test_phone_normalization_ignores_format():
    assert n.normalize_phone("+92 300-1234567") == n.normalize_phone("0300 1234567") == "3001234567"
    assert n.normalize_phone("123") == ""  # too short to be a phone


def test_domain_prefers_website_and_ignores_free_mail():
    assert n.company_domain("a@x.example", "https://www.acme.example/about") == "acme.example"
    assert n.company_domain("someone@gmail.com", "") == ""
    assert n.company_domain("ceo@acme.example", "") == "acme.example"


def test_company_name_normalization():
    assert n.normalize_company("Indus Freight (Pvt) Ltd.") == n.normalize_company("indus freight")


def _k(**kw):
    base = {"first_name": "", "last_name": "", "email": "", "phone": "", "website": "", "company": ""}
    return Keys.from_data(base | kw)


def test_exact_email_match_is_case_insensitive():
    r = dedupe.compare(_k(email="Ali@Acme.example"), _k(email="ali@acme.example "))
    assert r[0] == "exact"


def test_exact_phone_match():
    r = dedupe.compare(_k(phone="+92 300 1234567"), _k(phone="03001234567"))
    assert r == ("exact", "Same phone number")


def test_likely_match_same_domain_similar_name():
    a = _k(first_name="Sara", last_name="Ahmed", email="sara@acme.example")
    b = _k(first_name="Sarah", last_name="Ahmed", email="s.ahmed@acme.example")
    assert dedupe.compare(a, b)[0] == "likely"


def test_likely_match_similar_company_and_name():
    a = _k(first_name="Ali", last_name="Raza", company="Swift Labs Pvt Ltd", email="ali@one.example")
    b = _k(first_name="Ali", last_name="Raza", company="Swift Labs", email="ali@two.example")
    assert dedupe.compare(a, b)[0] == "likely"


def test_different_people_same_company_are_not_duplicates():
    a = _k(first_name="Ali", last_name="Raza", email="ali@acme.example")
    b = _k(first_name="Hira", last_name="Malik", email="hira@acme.example")
    assert dedupe.compare(a, b) is None


def test_same_name_on_gmail_is_not_a_duplicate():
    a = _k(first_name="Ali", last_name="Khan", email="ali.khan1@gmail.com")
    b = _k(first_name="Ali", last_name="Khan", email="alikhan@gmail.com")
    assert dedupe.compare(a, b) is None


def test_find_duplicates_against_database(db, lead_data):
    create_lead(db, clean_lead_data(lead_data))
    db.commit()
    matches = dedupe.find_duplicates(db, clean_lead_data(lead_data | {"email": "AYESHA.KHAN@indusfreight.example"}))
    assert matches and matches[0].confidence == "exact"


def test_scan_existing_finds_saved_pairs(db, lead_data):
    create_lead(db, clean_lead_data(lead_data))
    create_lead(db, clean_lead_data(lead_data | {"first_name": "Aysha", "email": "a.khan@indusfreight.example",
                                                 "phone": ""}))
    db.commit()
    pairs = dedupe.scan_existing(db)
    assert len(pairs) == 1 and pairs[0][2] == "likely"
