"""Transparent, rule-based lead scoring (0-100).

Why rules and not an LLM? The score must be explainable, repeatable and free.
Every rule returns points and a human-readable reason, and the reasons are shown
next to the score in the UI. The AI is used for the narrative summary only.

The weights describe an "ideal customer profile" (ICP) that is configurable in .env:
TARGET_INDUSTRIES, IDEAL_MIN_EMPLOYEES, IDEAL_MAX_EMPLOYEES.
"""
from __future__ import annotations

import json
import re

from ..config import settings
from ..models import Lead
from . import normalize as n

SENIORITY = [
    (re.compile(r"\b(ceo|cto|coo|cfo|cmo|chief|founder|co-founder|owner|president|managing director|partner)\b", re.I), 25, "Decision maker"),
    (re.compile(r"\b(vp|vice president|director|head)\b", re.I), 18, "Senior leader"),
    (re.compile(r"\b(manager|lead|supervisor)\b", re.I), 10, "Manager"),
]

SOURCE_POINTS = {
    "referral": (15, "Came through a referral"),
    "inbound": (15, "Contacted us first (inbound)"),
    "website": (12, "Filled a form on our website"),
    "event": (8, "Met at an event"),
    "linkedin": (5, "Found on LinkedIn"),
    "cold_list": (2, "From a cold list"),
    "other": (2, "Other source"),
}

STATUS_POINTS = {
    "replied": (10, "Has replied to us"),
    "qualified": (15, "Marked as qualified"),
}

INTEREST_WORDS = re.compile(
    r"\b(interested|asked for|requested|demo|pricing|quote|budget|looking for|need[s]? help|urgent)\b", re.I
)


def score_lead(lead: Lead) -> tuple[int, str, list[dict]]:
    reasons: list[dict] = []

    def add(points: int, text: str) -> None:
        reasons.append({"points": points, "text": text})

    # 1. Role / seniority (max 25)
    for pattern, pts, label in SENIORITY:
        if lead.job_title and pattern.search(lead.job_title):
            add(pts, f"{label}: job title is '{lead.job_title}'")
            break
    else:
        if lead.job_title:
            add(4, f"Job title '{lead.job_title}' is not a clear decision maker")
        else:
            add(0, "No job title, so seniority is unknown")

    # 2. Industry fit (max 20)
    industry = (lead.industry or "").lower()
    if industry and any(t in industry or industry in t for t in settings.target_industries):
        add(20, f"Industry '{lead.industry}' is one of our target industries")
    elif industry:
        add(5, f"Industry '{lead.industry}' is outside our main targets")
    else:
        add(0, "Industry unknown")

    # 3. Company size fit (max 15)
    size = lead.company_size
    if size is None:
        add(0, "Company size unknown")
    elif settings.ideal_min_employees <= size <= settings.ideal_max_employees:
        add(15, f"{size} employees fits our ideal size ({settings.ideal_min_employees}-{settings.ideal_max_employees})")
    elif size < settings.ideal_min_employees:
        add(5, f"{size} employees is smaller than ideal")
    else:
        add(8, f"{size} employees is larger than ideal (longer sales cycle)")

    # 4. Source quality (max 15)
    pts, text = SOURCE_POINTS.get(lead.source or "other", SOURCE_POINTS["other"])
    add(pts, text)

    # 5. Interest signals in notes (max 10)
    hits = sorted({m.lower() for m in INTEREST_WORDS.findall(lead.notes or "")})
    if hits:
        add(10, f"Notes show buying interest ({', '.join(hits)})")

    # 6. Engagement (max 15)
    if lead.status in STATUS_POINTS:
        pts, text = STATUS_POINTS[lead.status]
        add(pts, text)

    # 7. Data quality: can we actually reach them? (max 10, can go negative)
    if n.is_valid_email(lead.email):
        if lead.email_norm.split("@")[-1] in n.FREE_EMAIL_DOMAINS:
            add(2, "Has a personal (free) email address, not a business one")
        else:
            add(6, "Has a valid business email")
    else:
        add(-5, "No valid email address")
    if lead.phone_norm:
        add(2, "Has a phone number")
    if lead.website:
        add(2, "Has a company website")

    total = max(0, min(100, sum(r["points"] for r in reasons)))
    if lead.status == "unsubscribed":
        reasons.append({"points": -total, "text": "Unsubscribed: must not be contacted, score set to 0"})
        total, priority = 0, "Low"
    elif lead.status == "lost":
        reasons.append({"points": 0, "text": "Status is 'lost': do not prioritise"})
        priority = "Low"
    else:
        priority = "High" if total >= 70 else "Medium" if total >= 40 else "Low"
    return total, priority, reasons


def apply_score(lead: Lead) -> None:
    lead.score, lead.priority, reasons = score_lead(lead)
    lead.score_reasons = json.dumps(reasons)
