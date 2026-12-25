"""Fill an EMPTY database with synthetic demo data so every screen has something to show.

    python scripts/seed_demo.py           # refuses if leads already exist
    python scripts/seed_demo.py --reset   # deletes the database file first

It imports data/sample_leads.csv, then simulates a few days of work: drafts,
approvals, sends (recorded as manual sends, nothing is emailed), a reply, an
unsubscribe and an overdue follow-up.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import func, select  # noqa: E402

from app.config import settings  # noqa: E402
from app.database import Base, SessionLocal, engine, init_db  # noqa: E402
from app.models import Lead  # noqa: E402
from app.services import csv_import, outreach  # noqa: E402
from app.services import leads as svc  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"


def main() -> None:
    if "--reset" in sys.argv:
        Base.metadata.drop_all(engine)
    init_db()
    db = SessionLocal()
    if db.scalar(select(func.count(Lead.id))):
        sys.exit("Database already has leads. Use --reset to start over.")

    preview = csv_import.build_preview(db, (DATA / "sample_leads.csv").read_text(encoding="utf-8"))
    s = csv_import.commit_import(db, preview)
    print(f"Imported {s.created} leads ({s.skipped} duplicates skipped, {s.invalid} invalid)")

    top = db.scalars(select(Lead).order_by(Lead.score.desc()).limit(8)).all()
    sent = []
    for i, lead in enumerate(top):
        m = outreach.create_draft(db, lead, tone="professional" if i % 2 else "friendly")
        if i < 4:
            outreach.transition(db, m, "approve")
            outreach.mark_sent_manually(db, m)
            sent.append(lead)
        elif i == 4:
            outreach.transition(db, m, "approve")
        elif i == 5:
            outreach.transition(db, m, "hold", "Check their company size first")
    # simulate outcomes
    svc.log(db, sent[0], "reply_received", "Replied: interested, asked for a call next week")
    svc.set_status(db, sent[0], "replied", "reply logged")
    for f in sent[0].open_followups:
        svc.complete_followup(db, f, "lead replied")
    svc.add_followup(db, sent[0], date.today() + timedelta(days=4), "Discovery call")
    svc.set_status(db, sent[1], "qualified", "Good fit after call")
    svc.unsubscribe(db, sent[2], "Asked not to be contacted")
    overdue = sent[3].open_followups[0]
    overdue.due_date = date.today() - timedelta(days=1)
    db.commit()
    print(f"Demo data ready. AI provider: {settings.ai_provider}. Start the app: uvicorn app.main:app")


if __name__ == "__main__":
    main()
