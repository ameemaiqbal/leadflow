"""Numbers for the dashboard and /api/stats."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import LEAD_STATUSES, MESSAGE_STATUSES, Activity, FollowUp, Lead, Message


def _counts(db: Session, column, keys: list[str]) -> dict[str, int]:
    rows = dict(db.execute(select(column, func.count()).group_by(column)).all())
    # keys first, then any status still used in the database but no longer in .env
    return {k: rows.get(k, 0) for k in [*keys, *(r for r in rows if r not in keys)]}


def dashboard_stats(db: Session) -> dict:
    today = date.today()
    week_ago = today - timedelta(days=7)
    total = db.scalar(select(func.count(Lead.id))) or 0
    by_status = _counts(db, Lead.status, LEAD_STATUSES)
    by_priority = _counts(db, Lead.priority, ["High", "Medium", "Low"])
    by_msg = _counts(db, Message.status, MESSAGE_STATUSES)
    by_source = dict(db.execute(select(Lead.source, func.count()).group_by(Lead.source)
                                .order_by(func.count().desc())).all())
    by_industry = dict(db.execute(
        select(Lead.industry, func.count()).where(Lead.industry != "")
        .group_by(Lead.industry).order_by(func.count().desc()).limit(8)).all())

    open_fu = select(FollowUp).where(FollowUp.done.is_(False))
    overdue = db.scalars(open_fu.where(FollowUp.due_date < today).order_by(FollowUp.due_date)).all()
    due_today = db.scalars(open_fu.where(FollowUp.due_date == today)).all()
    upcoming = db.scalar(select(func.count(FollowUp.id)).where(
        FollowUp.done.is_(False), FollowUp.due_date > today)) or 0

    sent_week = db.scalar(select(func.count(Message.id)).where(
        Message.status == "sent", func.date(Message.sent_at) >= week_ago.isoformat())) or 0
    contacted = sum(by_status[s] for s in ("contacted", "replied", "qualified", "won", "lost"))
    replied = sum(by_status[s] for s in ("replied", "qualified", "won"))
    avg_score = db.scalar(select(func.avg(Lead.score))) or 0

    top_uncontacted = db.scalars(
        select(Lead).where(Lead.status == "new").order_by(Lead.score.desc()).limit(6)).all()
    recent = db.scalars(select(Activity).order_by(Activity.created_at.desc(), Activity.id.desc()).limit(10)).all()

    return {
        "total": total,
        "by_status": by_status,
        "by_priority": by_priority,
        "by_msg": by_msg,
        "by_source": by_source,
        "by_industry": by_industry,
        "overdue": overdue,
        "due_today": due_today,
        "upcoming": upcoming,
        "pending_approval": by_msg["draft"] + by_msg["on_hold"],
        "approved_unsent": by_msg["approved"],
        "sent_week": sent_week,
        "reply_rate": round(100 * replied / contacted) if contacted else 0,
        "avg_score": round(avg_score),
        "top_uncontacted": top_uncontacted,
        "recent": recent,
    }
