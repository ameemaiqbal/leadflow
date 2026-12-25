"""Duplicate detection.

A lead is compared on normalized keys:

  exact   same email (case-insensitive) or same phone (last 10 digits)  -> blocked
  likely  same company domain + similar person name (fuzzy >= 85)     -> user must confirm
          similar company name (>= 90) + similar person name (>= 85)

Fuzzy matching uses RapidFuzz token_sort_ratio, so "Ali Khan" ~ "Khan Ali" and
"Sara Ahmed" ~ "Sarah Ahmed".
"""
from __future__ import annotations

from dataclasses import dataclass

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Lead
from . import normalize as n

NAME_THRESHOLD = 85
COMPANY_THRESHOLD = 90


@dataclass
class Keys:
    email: str
    phone: str
    domain: str
    company: str
    person: str

    @classmethod
    def from_data(cls, d: dict) -> Keys:
        return cls(
            email=n.normalize_email(d.get("email", "")),
            phone=n.normalize_phone(d.get("phone", "")),
            domain=n.company_domain(d.get("email", ""), d.get("website", "")),
            company=n.normalize_company(d.get("company", "")),
            person=n.normalize_person(d.get("first_name", ""), d.get("last_name", "")),
        )

    @classmethod
    def from_lead(cls, lead: Lead) -> Keys:
        return cls(
            email=lead.email_norm,
            phone=lead.phone_norm,
            domain=lead.domain_norm,
            company=n.normalize_company(lead.company),
            person=n.normalize_person(lead.first_name, lead.last_name),
        )


@dataclass
class Match:
    confidence: str  # "exact" | "likely"
    reason: str
    lead_id: int | None = None  # existing lead, or None for an in-file row
    row: int | None = None  # CSV row number for in-file duplicates
    name: str = ""


def compare(a: Keys, b: Keys) -> tuple[str, str] | None:
    """Return (confidence, reason) if a and b look like the same lead, else None."""
    if a.email and a.email == b.email:
        return "exact", f"Same email ({a.email})"
    if a.phone and a.phone == b.phone:
        return "exact", "Same phone number"
    if a.person and b.person:
        name_sim = fuzz.token_sort_ratio(a.person, b.person)
        if name_sim >= NAME_THRESHOLD:
            if a.domain and a.domain == b.domain:
                return "likely", f"Same company domain ({a.domain}) and similar name ({name_sim:.0f}% match)"
            if a.company and b.company:
                comp_sim = fuzz.token_sort_ratio(a.company, b.company)
                if comp_sim >= COMPANY_THRESHOLD:
                    return "likely", (
                        f"Similar name ({name_sim:.0f}%) at similar company ({comp_sim:.0f}%)"
                    )
    return None


def find_duplicates(db: Session, data: dict, exclude_id: int | None = None) -> list[Match]:
    keys = Keys.from_data(data)
    stmt = select(Lead)
    if exclude_id:
        stmt = stmt.where(Lead.id != exclude_id)
    # Exact-key candidates come from indexed columns; fuzzy candidates need a scan.
    # A full scan is fine for the expected size (a few thousand leads); see docs/limitations.
    leads = db.scalars(stmt).all()
    matches: list[Match] = []
    for lead in leads:
        result = compare(keys, Keys.from_lead(lead))
        if result:
            matches.append(Match(result[0], result[1], lead_id=lead.id, name=lead.display_name))
    matches.sort(key=lambda m: m.confidence != "exact")
    return matches


def scan_existing(db: Session) -> list[tuple[Lead, Lead, str, str]]:
    """Find pairs of saved leads that look like duplicates (e.g. saved with 'add anyway')."""
    leads = db.scalars(select(Lead).order_by(Lead.id)).all()
    keys = [(lead, Keys.from_lead(lead)) for lead in leads]
    pairs = []
    for i, (a, ka) in enumerate(keys):
        for b, kb in keys[i + 1:]:
            result = compare(ka, kb)
            if result:
                pairs.append((a, b, result[0], result[1]))
    return pairs
