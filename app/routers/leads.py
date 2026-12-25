"""Lead pages: list/filter, add (with duplicate check), detail, edit, status,
analysis (score + AI summary), interaction log, unsubscribe, merge, export."""
from __future__ import annotations

import csv
import io
from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Lead
from ..services import ai, dedupe
from ..services import leads as svc
from ..services.normalize import safe_csv_cell
from ..services.scoring import apply_score
from ..web import redirect, render

router = APIRouter()

SORTS = {
    "score": Lead.score.desc(),
    "newest": Lead.created_at.desc(),
    "name": Lead.first_name.asc(),
    "company": Lead.company.asc(),
}

INTERACTIONS = {
    "note": "Note",
    "call": "Phone call",
    "meeting": "Meeting",
    "reply_received": "Reply received",
}


def get_lead(db: Session, lead_id: int) -> Lead:
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    return lead


def filtered_query(q: str, status: str, priority: str, industry: str, source: str, tag: str, sort: str):
    stmt = select(Lead)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Lead.first_name.ilike(like), Lead.last_name.ilike(like),
                              Lead.email.ilike(like), Lead.company.ilike(like),
                              Lead.job_title.ilike(like), Lead.city.ilike(like)))
    if status:
        stmt = stmt.where(Lead.status == status)
    if priority:
        stmt = stmt.where(Lead.priority == priority)
    if industry:
        stmt = stmt.where(Lead.industry == industry)
    if source:
        stmt = stmt.where(Lead.source == source)
    if tag:
        stmt = stmt.where(Lead.tags.ilike(f"%{tag}%"))
    return stmt.order_by(SORTS.get(sort, SORTS["score"]), Lead.id.desc())


@router.get("/leads")
def list_leads(request: Request, q: str = "", status: str = "", priority: str = "", industry: str = "",
               source: str = "", tag: str = "", sort: str = "score", db: Session = Depends(get_db)):
    leads = db.scalars(filtered_query(q, status, priority, industry, source, tag, sort)).all()
    industries = sorted(x for x in db.scalars(select(Lead.industry).distinct()) if x)
    all_tags = sorted({t for tags in db.scalars(select(Lead.tags)) for t in
                       (x.strip() for x in tags.split(",")) if t})
    return render(request, "leads_list.html", leads=leads, industries=industries, all_tags=all_tags,
                  f=dict(q=q, status=status, priority=priority, industry=industry, source=source,
                         tag=tag, sort=sort))


@router.get("/leads/export.csv")
def export_leads(q: str = "", status: str = "", priority: str = "", industry: str = "",
                 source: str = "", tag: str = "", sort: str = "score", db: Session = Depends(get_db)):
    leads = db.scalars(filtered_query(q, status, priority, industry, source, tag, sort)).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    cols = ["id", "first_name", "last_name", "email", "phone", "job_title", "company", "website",
            "industry", "company_size", "country", "city", "source", "tags", "status", "score", "priority"]
    w.writerow(cols)
    for lead in leads:
        w.writerow([safe_csv_cell(getattr(lead, c)) for c in cols])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=leads-{date.today()}.csv"})


@router.get("/leads/new")
def new_lead_form(request: Request):
    return render(request, "lead_form.html", lead=None, data={}, error="", matches=[])


@router.post("/leads/new")
async def create_lead(request: Request, db: Session = Depends(get_db)):
    form = dict(await request.form())
    try:
        data = svc.clean_lead_data(form)
    except svc.ValidationError as e:
        return render(request, "lead_form.html", 422, lead=None, data=form, error=str(e), matches=[])

    matches = dedupe.find_duplicates(db, data)
    exact = [m for m in matches if m.confidence == "exact"]
    if exact:
        return render(request, "lead_form.html", 409, lead=None, data=form, matches=matches,
                      error="This lead already exists, so it was not saved. Open the existing lead to update it.")
    if matches and form.get("confirm_duplicate") != "yes":
        return render(request, "lead_form.html", 409, lead=None, data=form, matches=matches, confirm=True,
                      error="This looks like a lead you already have. Check the matches below.")
    if svc.is_suppressed(db, data["email"]):
        form_note = " This email is on the do-not-contact list, so it was saved as unsubscribed."
    else:
        form_note = ""
    lead = svc.create_lead(db, data)
    db.commit()
    return redirect(f"/leads/{lead.id}", "Lead added." + form_note)


@router.get("/leads/duplicates")
def duplicates(request: Request, db: Session = Depends(get_db)):
    return render(request, "duplicates.html", pairs=dedupe.scan_existing(db))


@router.post("/leads/merge")
def merge(keep_id: int = Form(...), drop_id: int = Form(...), db: Session = Depends(get_db)):
    keep, drop = get_lead(db, keep_id), get_lead(db, drop_id)
    try:
        svc.merge_leads(db, keep, drop)
    except svc.ValidationError as e:
        return redirect("/leads/duplicates", str(e), "error")
    db.commit()
    return redirect(f"/leads/{keep.id}", f"Lead #{drop_id} merged into this lead.")


@router.post("/leads/rescore-all")
def rescore_all(db: Session = Depends(get_db)):
    leads = db.scalars(select(Lead)).all()
    for lead in leads:
        apply_score(lead)
    db.commit()
    return redirect("/leads", f"Re-scored {len(leads)} leads.")


@router.get("/leads/{lead_id}")
def lead_detail(request: Request, lead_id: int, db: Session = Depends(get_db)):
    lead = get_lead(db, lead_id)
    return render(request, "lead_detail.html", lead=lead, interactions=INTERACTIONS,
                  matches=dedupe.find_duplicates(db, {
                      "email": lead.email, "phone": lead.phone, "website": lead.website,
                      "company": lead.company, "first_name": lead.first_name, "last_name": lead.last_name,
                  }, exclude_id=lead.id), today=date.today())


@router.get("/leads/{lead_id}/edit")
def edit_form(request: Request, lead_id: int, db: Session = Depends(get_db)):
    lead = get_lead(db, lead_id)
    data = {k: (getattr(lead, k) if getattr(lead, k) is not None else "") for k in svc.EDITABLE_FIELDS}
    return render(request, "lead_form.html", lead=lead, data=data, error="", matches=[])


@router.post("/leads/{lead_id}/edit")
async def edit_lead(request: Request, lead_id: int, db: Session = Depends(get_db)):
    lead = get_lead(db, lead_id)
    form = dict(await request.form())
    try:
        data = svc.clean_lead_data(form)
    except svc.ValidationError as e:
        return render(request, "lead_form.html", 422, lead=lead, data=form, error=str(e), matches=[])
    exact = [m for m in dedupe.find_duplicates(db, data, exclude_id=lead.id) if m.confidence == "exact"]
    if exact:
        return render(request, "lead_form.html", 409, lead=lead, data=form, matches=exact,
                      error="Another lead already uses this email or phone number.")
    changed = svc.update_lead(db, lead, data)
    db.commit()
    return redirect(f"/leads/{lead.id}", f"Saved ({len(changed)} field(s) changed)." if changed else "No changes.")


@router.post("/leads/{lead_id}/status")
def change_status(lead_id: int, status: str = Form(...), note: str = Form(""), db: Session = Depends(get_db)):
    lead = get_lead(db, lead_id)
    try:
        svc.set_status(db, lead, status, note)
    except svc.ValidationError as e:
        return redirect(f"/leads/{lead.id}", str(e), "error")
    db.commit()
    return redirect(f"/leads/{lead.id}", f"Status set to {status}.")


@router.post("/leads/{lead_id}/analyze")
def analyze(lead_id: int, db: Session = Depends(get_db)):
    lead = get_lead(db, lead_id)
    apply_score(lead)
    lead.summary, lead.summary_source = ai.summarize(lead)
    db.commit()
    return redirect(f"/leads/{lead.id}#analysis", f"Analysis updated ({lead.summary_source}).")


@router.post("/leads/{lead_id}/log")
def log_interaction(lead_id: int, type: str = Form(...), description: str = Form(""),
                    db: Session = Depends(get_db)):
    lead = get_lead(db, lead_id)
    if type not in INTERACTIONS:
        return redirect(f"/leads/{lead.id}", "Unknown interaction type.", "error")
    svc.log(db, lead, type, description.strip() or INTERACTIONS[type])
    msg = f"{INTERACTIONS[type]} logged."
    if type == "reply_received" and lead.status in ("new", "contacted"):
        svc.set_status(db, lead, "replied", "reply logged")
        for f in lead.open_followups:
            svc.complete_followup(db, f, "lead replied")
        msg += " Status moved to replied and open follow-ups closed."
    db.commit()
    return redirect(f"/leads/{lead.id}#history", msg)


@router.post("/leads/{lead_id}/unsubscribe")
def unsubscribe(lead_id: int, reason: str = Form("Unsubscribe request"), db: Session = Depends(get_db)):
    lead = get_lead(db, lead_id)
    svc.unsubscribe(db, lead, reason)
    db.commit()
    return redirect(f"/leads/{lead.id}", "Lead marked do-not-contact. Follow-ups cancelled, unsent drafts rejected.")


@router.post("/leads/{lead_id}/resubscribe")
def resubscribe(lead_id: int, db: Session = Depends(get_db)):
    lead = get_lead(db, lead_id)
    svc.resubscribe(db, lead)
    db.commit()
    return redirect(f"/leads/{lead.id}", "Removed from do-not-contact list.")


@router.post("/leads/{lead_id}/delete")
def delete_lead(lead_id: int, db: Session = Depends(get_db)):
    lead = get_lead(db, lead_id)
    name = lead.display_name
    db.delete(lead)
    db.commit()
    return redirect("/leads", f"Deleted {name}. (Any unsubscribe stays on the suppression list.)")
