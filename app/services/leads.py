"""Lead create / update / status helpers. All writes go through here so that
normalized keys, scores and the activity log always stay consistent."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import LEAD_STATUSES, SOURCES, Activity, FollowUp, Lead, Message, Suppression, now
from . import normalize as n
from .scoring import apply_score

EDITABLE_FIELDS = [
    "first_name", "last_name", "email", "phone", "job_title", "company", "website",
    "industry", "company_size", "country", "city", "source", "tags", "notes",
]


class ValidationError(ValueError):
    pass


def clean_lead_data(raw: dict) -> dict:
    """Trim and validate user/CSV input. Raises ValidationError with a readable message."""
    d = {k: n.clean(raw.get(k, "")) for k in EDITABLE_FIELDS}
    d["email"] = n.normalize_email(d["email"])
    d["company_size"] = n.parse_int(raw.get("company_size", ""))
    src = d["source"].lower().replace(" ", "_").replace("-", "_")
    d["source"] = src if src in SOURCES else ("other" if src else "other")
    d["tags"] = ", ".join(t.strip().lower() for t in d["tags"].split(",") if t.strip())
    if d["website"] and not d["website"].startswith(("http://", "https://")):
        d["website"] = "https://" + d["website"]

    if not (d["first_name"] or d["last_name"] or d["company"]):
        raise ValidationError("A lead needs at least a name or a company.")
    if not (d["email"] or d["phone"]):
        raise ValidationError("A lead needs an email or a phone number so it can be contacted.")
    if d["email"] and not n.is_valid_email(d["email"]):
        raise ValidationError(f"'{d['email']}' is not a valid email address.")
    return d


def _refresh_keys(lead: Lead) -> None:
    lead.email_norm = n.normalize_email(lead.email)
    lead.phone_norm = n.normalize_phone(lead.phone)
    lead.domain_norm = n.company_domain(lead.email, lead.website)


def log(db: Session, lead: Lead, type_: str, description: str) -> Activity:
    act = Activity(lead=lead, type=type_, description=description, created_at=now())
    db.add(act)
    return act


def is_suppressed(db: Session, email: str) -> bool:
    e = n.normalize_email(email)
    return bool(e) and db.scalar(select(Suppression.id).where(Suppression.email_norm == e)) is not None


def create_lead(db: Session, data: dict, *, how: str = "created") -> Lead:
    lead = Lead(**data, status="new")
    _refresh_keys(lead)
    if is_suppressed(db, lead.email):
        lead.status = "unsubscribed"
    apply_score(lead)
    db.add(lead)
    db.flush()
    log(db, lead, how, "Lead added manually" if how == "created" else "Lead imported from CSV")
    return lead


def update_lead(db: Session, lead: Lead, data: dict) -> list[str]:
    changed = []
    for k in EDITABLE_FIELDS:
        if k in data and getattr(lead, k) != data[k]:
            changed.append(k)
            setattr(lead, k, data[k])
    if changed:
        _refresh_keys(lead)
        apply_score(lead)
        log(db, lead, "updated", "Updated: " + ", ".join(changed))
    return changed


def merge_into(db: Session, lead: Lead, data: dict) -> list[str]:
    """Fill only the empty fields of an existing lead (used for CSV 'merge' mode)."""
    filled = []
    for k in EDITABLE_FIELDS:
        new = data.get(k)
        if new not in (None, "") and getattr(lead, k) in (None, ""):
            setattr(lead, k, new)
            filled.append(k)
    if data.get("notes") and data["notes"] not in (lead.notes or ""):
        lead.notes = f"{lead.notes}\n{data['notes']}".strip()
        filled.append("notes")
    if filled:
        _refresh_keys(lead)
        apply_score(lead)
        log(db, lead, "merged", "Merged duplicate CSV row, filled: " + ", ".join(sorted(set(filled))))
    return filled


def set_status(db: Session, lead: Lead, status: str, note: str = "") -> None:
    if status not in LEAD_STATUSES:
        raise ValidationError(f"Unknown status '{status}'")
    if status == lead.status:
        return
    if lead.status == "unsubscribed" and status != "unsubscribed":
        raise ValidationError("This lead unsubscribed. Remove them from the do-not-contact list first.")
    if status == "unsubscribed":
        unsubscribe(db, lead, note or "Marked as do-not-contact")
        return
    old = lead.status
    lead.status = status
    apply_score(lead)
    log(db, lead, "status_change", f"Status: {old} → {status}" + (f" ({note})" if note else ""))


def unsubscribe(db: Session, lead: Lead, reason: str = "Unsubscribe request") -> None:
    """Respect an opt-out: suppress the email, stop follow-ups, hold unsent drafts."""
    old = lead.status
    lead.status = "unsubscribed"
    if lead.email_norm and not is_suppressed(db, lead.email_norm):
        db.add(Suppression(email_norm=lead.email_norm, reason=reason[:200]))
    for f in lead.followups:
        if not f.done:
            f.done, f.completed_at = True, now()
            f.note = (f.note + " [cancelled: unsubscribed]").strip()
    for m in lead.messages:
        if m.status in ("draft", "approved", "on_hold"):
            m.status = "rejected"
            m.reviewer_note = "Auto-rejected: lead unsubscribed"
    apply_score(lead)
    log(db, lead, "unsubscribed", f"Do-not-contact ({reason}). Status was '{old}'.")


def resubscribe(db: Session, lead: Lead) -> None:
    sup = db.scalar(select(Suppression).where(Suppression.email_norm == lead.email_norm))
    if sup:
        db.delete(sup)
    lead.status = "new"
    apply_score(lead)
    log(db, lead, "status_change", "Removed from do-not-contact list (status reset to new)")


def add_followup(db: Session, lead: Lead, due: date | None = None, note: str = "", days: int = 3) -> FollowUp:
    due = due or (date.today() + timedelta(days=days))
    f = FollowUp(lead=lead, due_date=due, note=note)
    db.add(f)
    log(db, lead, "followup_created", f"Follow-up scheduled for {due:%d %b %Y}" + (f": {note}" if note else ""))
    return f


def complete_followup(db: Session, f: FollowUp, outcome: str = "") -> None:
    f.done, f.completed_at = True, now()
    if outcome:
        f.note = (f.note + f" | Outcome: {outcome}").strip(" |")
    log(db, f.lead, "followup_done", "Follow-up done" + (f": {outcome}" if outcome else ""))


def last_sent_message(lead: Lead) -> Message | None:
    sent = [m for m in lead.messages if m.status == "sent" and m.sent_at]
    return max(sent, key=lambda m: m.sent_at) if sent else None


def merge_leads(db: Session, keep: Lead, drop: Lead) -> None:
    """Merge `drop` into `keep`: fill empty fields, move history, then delete `drop`."""
    if keep.id == drop.id:
        raise ValidationError("Cannot merge a lead with itself.")
    data = {k: getattr(drop, k) for k in EDITABLE_FIELDS}
    for k in EDITABLE_FIELDS:
        if data[k] not in (None, "") and getattr(keep, k) in (None, ""):
            setattr(keep, k, data[k])
    if drop.notes and drop.notes not in (keep.notes or ""):
        keep.notes = f"{keep.notes}\n{drop.notes}".strip()
    tags = sorted(set(keep.tag_list) | set(drop.tag_list))
    keep.tags = ", ".join(tags)
    for collection in ("messages", "activities", "followups"):
        for item in list(getattr(drop, collection)):
            item.lead = keep
    if drop.status == "unsubscribed":
        unsubscribe(db, keep, "Merged lead had unsubscribed")
    _refresh_keys(keep)
    apply_score(keep)
    log(db, keep, "merged", f"Merged duplicate lead #{drop.id} ({drop.display_name}) into this lead")
    db.flush()
    db.delete(drop)
