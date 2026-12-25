"""Database tables.

Lead        one potential client (person + company)
Message     an outreach draft and its approval lifecycle
Activity    communication history / audit trail for a lead
FollowUp    a scheduled reminder to contact a lead again
Suppression emails that must never be contacted (unsubscribe / do-not-contact)
"""
from __future__ import annotations

import json
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

LEAD_STATUSES = ["new", "contacted", "replied", "qualified", "won", "lost", "unsubscribed"]
MESSAGE_STATUSES = ["draft", "approved", "on_hold", "rejected", "sent"]
CHANNELS = ["email", "linkedin"]
SOURCES = ["referral", "inbound", "website", "event", "linkedin", "cold_list", "other"]
ACTIVITY_TYPES = [
    "created", "imported", "updated", "status_change", "note", "call", "meeting",
    "reply_received", "message_generated", "message_approved", "message_rejected",
    "message_on_hold", "message_sent", "message_exported", "followup_created",
    "followup_done", "unsubscribed", "merged",
]


def now() -> datetime:
    return datetime.now().replace(microsecond=0)


class Lead(Base):
    __tablename__ = "leads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    first_name: Mapped[str] = mapped_column(String(80), default="")
    last_name: Mapped[str] = mapped_column(String(80), default="")
    email: Mapped[str] = mapped_column(String(200), default="", index=True)
    phone: Mapped[str] = mapped_column(String(40), default="")
    job_title: Mapped[str] = mapped_column(String(120), default="")
    company: Mapped[str] = mapped_column(String(160), default="")
    website: Mapped[str] = mapped_column(String(200), default="")
    industry: Mapped[str] = mapped_column(String(80), default="")
    company_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    country: Mapped[str] = mapped_column(String(80), default="")
    city: Mapped[str] = mapped_column(String(80), default="")
    source: Mapped[str] = mapped_column(String(40), default="other")
    tags: Mapped[str] = mapped_column(String(200), default="")  # comma separated
    notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)

    # normalized keys used for duplicate detection
    email_norm: Mapped[str] = mapped_column(String(200), default="", index=True)
    phone_norm: Mapped[str] = mapped_column(String(20), default="", index=True)
    domain_norm: Mapped[str] = mapped_column(String(120), default="", index=True)

    # analysis
    score: Mapped[int] = mapped_column(Integer, default=0)
    priority: Mapped[str] = mapped_column(String(10), default="Low")
    score_reasons: Mapped[str] = mapped_column(Text, default="[]")  # JSON list
    summary: Mapped[str] = mapped_column(Text, default="")
    summary_source: Mapped[str] = mapped_column(String(40), default="")

    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)

    messages: Mapped[list[Message]] = relationship(
        back_populates="lead", cascade="all, delete-orphan", order_by="Message.created_at.desc()"
    )
    activities: Mapped[list[Activity]] = relationship(
        back_populates="lead", cascade="all, delete-orphan", order_by="Activity.created_at.desc()"
    )
    followups: Mapped[list[FollowUp]] = relationship(
        back_populates="lead", cascade="all, delete-orphan", order_by="FollowUp.due_date"
    )

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def display_name(self) -> str:
        return self.full_name or self.email or self.company or f"Lead #{self.id}"

    @property
    def reasons(self) -> list[dict]:
        try:
            return json.loads(self.score_reasons or "[]")
        except json.JSONDecodeError:
            return []

    @property
    def tag_list(self) -> list[str]:
        return [t.strip() for t in self.tags.split(",") if t.strip()]

    @property
    def do_not_contact(self) -> bool:
        return self.status == "unsubscribed"

    @property
    def open_followups(self) -> list[FollowUp]:
        return [f for f in self.followups if not f.done]


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(String(20), default="email")
    kind: Mapped[str] = mapped_column(String(20), default="initial")  # initial | follow_up
    tone: Mapped[str] = mapped_column(String(20), default="professional")
    subject: Mapped[str] = mapped_column(String(200), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    generated_by: Mapped[str] = mapped_column(String(60), default="")
    facts_used: Mapped[str] = mapped_column(Text, default="{}")  # JSON dict given to the AI
    warnings: Mapped[str] = mapped_column(Text, default="[]")  # JSON list from grounding check
    reviewer_note: Mapped[str] = mapped_column(Text, default="")
    edited: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    sent_via: Mapped[str] = mapped_column(String(20), default="")  # smtp | export | manual

    lead: Mapped[Lead] = relationship(back_populates="messages")

    @property
    def warning_list(self) -> list[str]:
        try:
            return json.loads(self.warnings or "[]")
        except json.JSONDecodeError:
            return []

    @property
    def facts(self) -> dict:
        try:
            return json.loads(self.facts_used or "{}")
        except json.JSONDecodeError:
            return {}

    @property
    def editable(self) -> bool:
        return self.status in ("draft", "on_hold", "approved")


class Activity(Base):
    __tablename__ = "activities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(30))
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)

    lead: Mapped[Lead] = relationship(back_populates="activities")


class FollowUp(Base):
    __tablename__ = "followups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    due_date: Mapped[date] = mapped_column(Date, index=True)
    note: Mapped[str] = mapped_column(Text, default="")
    done: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    lead: Mapped[Lead] = relationship(back_populates="followups")

    @property
    def state(self) -> str:
        if self.done:
            return "done"
        today = date.today()
        if self.due_date < today:
            return "overdue"
        if self.due_date == today:
            return "today"
        return "upcoming"


class Suppression(Base):
    __tablename__ = "suppressions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email_norm: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    reason: Mapped[str] = mapped_column(String(200), default="unsubscribed")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
