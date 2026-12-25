"""Small JSON API (documented automatically at /docs) so other tools, e.g. n8n or a
web form, can push leads in and read the pipeline."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Lead
from ..services import dedupe
from ..services import leads as svc
from ..services.stats import dashboard_stats

router = APIRouter(prefix="/api", tags=["api"])


class LeadIn(BaseModel):
    first_name: str = ""
    last_name: str = ""
    email: str = ""
    phone: str = ""
    job_title: str = ""
    company: str = ""
    website: str = ""
    industry: str = ""
    company_size: int | None = None
    country: str = ""
    city: str = ""
    source: str = "other"
    tags: str = ""
    notes: str = Field("", max_length=5000)


def lead_out(lead: Lead) -> dict:
    return {
        "id": lead.id, "name": lead.full_name, "email": lead.email, "phone": lead.phone,
        "job_title": lead.job_title, "company": lead.company, "industry": lead.industry,
        "company_size": lead.company_size, "country": lead.country, "city": lead.city,
        "source": lead.source, "tags": lead.tag_list, "status": lead.status,
        "score": lead.score, "priority": lead.priority, "score_reasons": lead.reasons,
        "summary": lead.summary, "created_at": lead.created_at.isoformat(),
    }


@router.get("/leads")
def list_leads(status: str | None = None, priority: str | None = None, db: Session = Depends(get_db)):
    stmt = select(Lead).order_by(Lead.score.desc())
    if status:
        stmt = stmt.where(Lead.status == status)
    if priority:
        stmt = stmt.where(Lead.priority == priority)
    return [lead_out(x) for x in db.scalars(stmt).all()]


@router.get("/leads/{lead_id}")
def get_lead(lead_id: int, db: Session = Depends(get_db)):
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    return lead_out(lead)


@router.post("/leads", status_code=201)
def create_lead(payload: LeadIn, force: bool = False, db: Session = Depends(get_db)):
    """Create a lead. Exact duplicates are always refused (409). Likely duplicates are
    refused unless `force=true`."""
    try:
        data = svc.clean_lead_data(payload.model_dump())
    except svc.ValidationError as e:
        raise HTTPException(422, str(e)) from e
    matches = dedupe.find_duplicates(db, data)
    if matches and (matches[0].confidence == "exact" or not force):
        raise HTTPException(409, {"detail": "Duplicate lead", "matches": [
            {"lead_id": m.lead_id, "confidence": m.confidence, "reason": m.reason} for m in matches]})
    lead = svc.create_lead(db, data)
    db.commit()
    return lead_out(lead)


@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    s = dashboard_stats(db)
    return {k: v for k, v in s.items() if k not in ("overdue", "due_today", "top_uncontacted", "recent")} | {
        "overdue_followups": len(s["overdue"]), "followups_due_today": len(s["due_today"]),
    }
