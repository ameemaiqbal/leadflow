"""Outreach drafts: generate, review queue, edit, approve/hold/reject, send or export."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Lead, Message
from ..services import outreach
from ..web import redirect, render

router = APIRouter()


def get_message(db: Session, message_id: int) -> Message:
    msg = db.get(Message, message_id)
    if not msg:
        raise HTTPException(404, "Message not found")
    return msg


@router.post("/leads/{lead_id}/messages")
def generate(lead_id: int, channel: str = Form("email"), tone: str = Form("professional"),
             kind: str = Form("initial"), db: Session = Depends(get_db)):
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    try:
        msg = outreach.create_draft(db, lead, channel, tone, kind)
    except outreach.OutreachError as e:
        return redirect(f"/leads/{lead_id}", str(e), "error")
    db.commit()
    return redirect(f"/messages/{msg.id}", "Draft created. Review it before approving.")


@router.post("/messages/bulk-generate")
def bulk_generate(limit: int = Form(5), tone: str = Form("professional"), db: Session = Depends(get_db)):
    """Draft emails for the top-scoring new leads that don't already have an open draft."""
    limit = max(1, min(limit, 25))
    leads = db.scalars(select(Lead).where(Lead.status == "new", Lead.email != "")
                       .order_by(Lead.score.desc())).all()
    made = 0
    for lead in leads:
        if made >= limit:
            break
        if any(m.status in ("draft", "approved", "on_hold") for m in lead.messages):
            continue
        try:
            outreach.create_draft(db, lead, "email", tone, "initial")
            made += 1
        except outreach.OutreachError:
            continue
    db.commit()
    return redirect("/messages?status=draft", f"Created {made} draft(s) for your top new leads. Nothing was sent.")


@router.get("/messages")
def queue(request: Request, status: str = "draft", db: Session = Depends(get_db)):
    stmt = select(Message).order_by(Message.updated_at.desc())
    if status:
        stmt = stmt.where(Message.status == status)
    rows = dict(db.execute(select(Message.status, func.count()).group_by(Message.status)).all())
    counts = {s: rows.get(s, 0) for s in ("draft", "on_hold", "approved", "rejected", "sent")}
    return render(request, "messages.html", messages=db.scalars(stmt).all(), status=status, counts=counts)


@router.get("/messages/export.csv")
def export_all_approved(db: Session = Depends(get_db)):
    msgs = db.scalars(select(Message).where(Message.status == "approved")).all()
    try:
        data = outreach.export_csv(db, msgs)
    except outreach.OutreachError as e:
        return redirect("/messages?status=approved", str(e), "error")
    db.commit()
    return Response(data, media_type="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=approved-messages-{date.today()}.csv"})


@router.get("/messages/{message_id}")
def detail(request: Request, message_id: int, db: Session = Depends(get_db)):
    msg = get_message(db, message_id)
    can, why = outreach.can_contact(db, msg.lead)
    return render(request, "message_detail.html", m=msg, can_contact=can, why=why,
                  limit_message=outreach.limit_message(db),
                  mailto=outreach.mailto_link(msg) if msg.channel == "email" else "")


@router.post("/messages/{message_id}/edit")
def edit(message_id: int, subject: str = Form(""), body: str = Form(...), db: Session = Depends(get_db)):
    msg = get_message(db, message_id)
    was_approved = msg.status == "approved"
    try:
        outreach.edit_message(db, msg, subject, body)
    except outreach.OutreachError as e:
        return redirect(f"/messages/{msg.id}", str(e), "error")
    db.commit()
    note = " It was approved, so it needs approval again." if was_approved and msg.status == "draft" else ""
    return redirect(f"/messages/{msg.id}", "Changes saved." + note)


@router.post("/messages/{message_id}/send")
def send(message_id: int, db: Session = Depends(get_db)):
    msg = get_message(db, message_id)
    try:
        outreach.send_via_smtp(db, msg)
    except outreach.OutreachError as e:
        return redirect(f"/messages/{msg.id}", str(e), "error")
    db.commit()
    return redirect(f"/messages/{msg.id}", "Email sent. A follow-up reminder was scheduled.")


@router.post("/messages/{message_id}/mark-sent")
def mark_sent(message_id: int, db: Session = Depends(get_db)):
    msg = get_message(db, message_id)
    try:
        outreach.mark_sent_manually(db, msg)
    except outreach.OutreachError as e:
        return redirect(f"/messages/{msg.id}", str(e), "error")
    db.commit()
    return redirect(f"/messages/{msg.id}", "Recorded as sent. A follow-up reminder was scheduled.")


@router.get("/messages/{message_id}/eml")
def download_eml(message_id: int, db: Session = Depends(get_db)):
    msg = get_message(db, message_id)
    try:
        data = outreach.export_eml(db, msg)
    except outreach.OutreachError as e:
        return redirect(f"/messages/{msg.id}", str(e), "error")
    db.commit()
    return Response(data, media_type="message/rfc822",
                    headers={"Content-Disposition": f"attachment; filename=message-{msg.id}.eml"})


@router.post("/messages/{message_id}/{action}")
def act(message_id: int, action: str, note: str = Form(""), db: Session = Depends(get_db)):
    msg = get_message(db, message_id)
    try:
        outreach.transition(db, msg, action, note.strip())
    except outreach.OutreachError as e:
        return redirect(f"/messages/{msg.id}", str(e), "error")
    db.commit()
    labels = {"approve": "Approved", "hold": "Put on hold", "reject": "Rejected", "reopen": "Moved back to draft"}
    return redirect(f"/messages/{msg.id}", f"{labels[action]}.")
