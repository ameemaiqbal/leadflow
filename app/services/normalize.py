"""Cleaning and validation helpers shared by manual entry, CSV import and dedupe."""
from __future__ import annotations

import re
from urllib.parse import urlparse

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

# Personal mailbox providers: two leads on gmail.com are NOT the same company.
FREE_EMAIL_DOMAINS = {
    "gmail.com", "googlemail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com",
    "icloud.com", "aol.com", "proton.me", "protonmail.com", "yandex.com", "mail.com",
    "gmx.com", "zoho.com",
}

COMPANY_SUFFIXES = re.compile(
    r"\b(inc|inc\.|llc|ltd|ltd\.|limited|pvt|private|co|corp|corporation|company|gmbh|plc|group)\b\.?",
    re.I,
)


def clean(value) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def normalize_email(email: str) -> str:
    return clean(email).lower()


def is_valid_email(email: str) -> bool:
    return bool(EMAIL_RE.match(clean(email)))


def normalize_phone(phone: str) -> str:
    """Keep digits only and compare the last 10, so '+92 300-1234567' == '03001234567'."""
    digits = re.sub(r"\D", "", clean(phone))
    return digits[-10:] if len(digits) >= 7 else ""


def domain_from_website(website: str) -> str:
    w = clean(website).lower()
    if not w:
        return ""
    if "://" not in w:
        w = "http://" + w
    host = urlparse(w).hostname or ""
    return host.removeprefix("www.")


def company_domain(email: str, website: str) -> str:
    """Business domain for a lead: website first, else email domain unless it is a free provider."""
    d = domain_from_website(website)
    if d:
        return d
    e = normalize_email(email)
    if "@" in e:
        d = e.split("@", 1)[1]
        if d not in FREE_EMAIL_DOMAINS:
            return d
    return ""


def normalize_company(name: str) -> str:
    n = COMPANY_SUFFIXES.sub("", clean(name).lower())
    n = re.sub(r"[^a-z0-9 ]", "", n)
    return re.sub(r"\s+", " ", n).strip()


def normalize_person(first: str, last: str) -> str:
    return re.sub(r"[^a-z ]", "", f"{clean(first)} {clean(last)}".lower()).strip()


def parse_int(value) -> int | None:
    v = re.sub(r"[^\d]", "", clean(value))
    return int(v) if v else None


def safe_csv_cell(value) -> str:
    """Stop CSV formula injection when an exported file is opened in Excel / Sheets."""
    s = "" if value is None else str(value)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s
