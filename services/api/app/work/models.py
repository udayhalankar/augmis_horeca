"""Actionable operational work, personal notifications and durable mail delivery."""
import uuid
from datetime import datetime
from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint, CheckConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base, utcnow
from app.sales.models import Owned

class Rule(Owned, Base):
    __tablename__ = 'work_rules'
    __table_args__ = (UniqueConstraint('company_id', 'kind'),)
    kind: Mapped[str] = mapped_column(String(40))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    role: Mapped[str] = mapped_column(String(60))
    escalation_role: Mapped[str] = mapped_column(String(60), default='owner')
    due_hours: Mapped[int] = mapped_column(default=24)
    escalation_hours: Mapped[int] = mapped_column(default=24)
    lead_days: Mapped[int] = mapped_column(default=30)
    email_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(default=1)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

class Task(Owned, Base):
    __tablename__ = 'work_tasks'
    __table_args__ = (UniqueConstraint('company_id', 'source_key'), CheckConstraint("status IN ('open','in_progress','completed','cancelled','resolved')", name='ck_work_task_status'))
    source_key: Mapped[str | None] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(40), index=True)
    title: Mapped[str] = mapped_column(String(240))
    description: Mapped[str] = mapped_column(Text)
    source_path: Mapped[str] = mapped_column(String(100), default='')
    source_id: Mapped[uuid.UUID | None]
    facts: Mapped[dict] = mapped_column(JSONB, default=dict)
    required_permission: Mapped[str] = mapped_column(String(100), default='work.view')
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'), index=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    status: Mapped[str] = mapped_column(String(20), default='open', index=True)
    priority: Mapped[str] = mapped_column(String(12), default='normal')
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    episode: Mapped[int] = mapped_column(default=1)
    version: Mapped[int] = mapped_column(default=1)

class Event(Owned, Base):
    __tablename__ = 'work_events'
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('work_tasks.id'), index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    action: Mapped[str] = mapped_column(String(40))
    note: Mapped[str] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSONB, default=dict)

class Notification(Owned, Base):
    external_recipient: Mapped[bool] = mapped_column(default=False, server_default='false')
    __tablename__ = 'work_notifications'
    __table_args__ = (UniqueConstraint('company_id', 'recipient_id', 'event_key'),)
    recipient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'), index=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('work_tasks.id'))
    event_key: Mapped[str] = mapped_column(String(220))
    title: Mapped[str] = mapped_column(String(240))
    body: Mapped[str] = mapped_column(Text)
    source_path: Mapped[str] = mapped_column(String(100), default='/work')
    required_permission: Mapped[str] = mapped_column(String(100), default='work.view')
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_status: Mapped[str] = mapped_column(String(24), default='queued', index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str] = mapped_column(String(200), default='')


class SupplierNotice(Owned,Base):
    __tablename__='work_supplier_notices'
    __table_args__=(UniqueConstraint('company_id','event_key'),)
    event_key:Mapped[str]=mapped_column(String(200))
    supplier_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('suppliers.id'))
    purchase_order_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('procurement_documents.id'))
    title:Mapped[str]=mapped_column(String(240))
    body:Mapped[str]=mapped_column(Text)
    status:Mapped[str]=mapped_column(String(30),default='queued')
    attempts:Mapped[int]=mapped_column(default=0)
    next_attempt:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)
    last_error:Mapped[str]=mapped_column(String(500),default='')
    submitted_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
