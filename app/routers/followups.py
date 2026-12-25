"""Follow-up reminders: list (overdue / today / upcoming), schedule, complete, snooze."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import FollowUp, Lead
from ..services import leads as svc
from ..web import redirect, render

router = APIRouter()


def get_followup(db: Session, fid: int) -> FollowUp:
    f = db.get(FollowUp, fid)
    if not f:
        raise HTTPException(404, "Follow-up not found")
    return f


@router.get("/followups")
def followups(request: Request, show: str = "open", db: Session = Depends(get_db)):
    stmt = select(FollowUp).order_by(FollowUp.due_date, FollowUp.id)
    stmt = stmt.where(FollowUp.done.is_(show == "done"))
    items = db.scalars(stmt).all()
    groups = {"overdue": [], "today": [], "upcoming": [], "done": []}
    for f in items:
        groups[f.state].append(f)
    return render(request, "followups.html", groups=groups, show=show)


@router.post("/leads/{lead_id}/followups")
def schedule(lead_id: int, due_date: date = Form(...), note: str = Form(""), db: Session = Depends(get_db)):
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    if lead.status == "unsubscribed":
        return redirect(f"/leads/{lead_id}", "This lead unsubscribed. No follow-ups allowed.", "error")
    if due_date < date.today():
        return redirect(f"/leads/{lead_id}", "Pick today or a future date.", "error")
    svc.add_followup(db, lead, due_date, note.strip())
    db.commit()
    return redirect(f"/leads/{lead_id}#followups", f"Follow-up scheduled for {due_date:%d %b %Y}.")


@router.post("/followups/{fid}/done")
def done(fid: int, outcome: str = Form(""), next_url: str = Form("/followups"), db: Session = Depends(get_db)):
    f = get_followup(db, fid)
    if not f.done:
        svc.complete_followup(db, f, outcome.strip())
        db.commit()
    return redirect(next_url if next_url.startswith("/") and not next_url.startswith("//") else "/followups",
                    "Follow-up marked done.")


@router.post("/followups/{fid}/snooze")
def snooze(fid: int, days: int = Form(2), next_url: str = Form("/followups"), db: Session = Depends(get_db)):
    f = get_followup(db, fid)
    days = max(1, min(days, 30))
    f.due_date = max(f.due_date, date.today()) + timedelta(days=days)
    svc.log(db, f.lead, "followup_created", f"Follow-up snoozed to {f.due_date:%d %b %Y}")
    db.commit()
    return redirect(next_url if next_url.startswith("/") and not next_url.startswith("//") else "/followups",
                    f"Snoozed to {f.due_date:%d %b %Y}.")
