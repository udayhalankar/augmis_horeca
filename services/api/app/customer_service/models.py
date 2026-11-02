"""Cases own the resolution chain; stock, orders and money remain canonical."""
import uuid
from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, String, Text, Integer, Boolean, LargeBinary, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base
from app.sales.models import Owned

class Case(Owned, Base):
    __tablename__ = 'service_cases'
    __table_args__ = (UniqueConstraint('company_id', 'code'),)
    code: Mapped[str] = mapped_column(String(60))
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sales_orders.id'), index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('customers.id'), index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    category: Mapped[str] = mapped_column(String(30), index=True)
    priority: Mapped[str] = mapped_column(String(15))
    subject: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    complainant: Mapped[str] = mapped_column(String(150))
    email: Mapped[str] = mapped_column(String(254))
    phone: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(30), default='open', index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    response_due: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    resolution_due: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lines: Mapped[list] = mapped_column(JSONB)
    root_cause: Mapped[str] = mapped_column(Text, default='')
    resolution: Mapped[dict] = mapped_column(JSONB, default=dict)
    tracking_hash: Mapped[str] = mapped_column(String(64))

class Rma(Owned, Base):
    __tablename__ = 'service_rmas'
    __table_args__ = (UniqueConstraint('case_id'), UniqueConstraint('company_id', 'code'))
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('service_cases.id'), index=True)
    code: Mapped[str] = mapped_column(String(60))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    status: Mapped[str] = mapped_column(String(24), default='pending_approval')
    version: Mapped[int] = mapped_column(Integer, default=1)
    lines: Mapped[list] = mapped_column(JSONB)
    reference: Mapped[str] = mapped_column(String(200))

class Event(Owned, Base):
    __tablename__ = 'service_events'
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('service_cases.id'), index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    kind: Mapped[str] = mapped_column(String(50))
    public: Mapped[bool] = mapped_column(Boolean, default=True)
    message: Mapped[str] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSONB, default=dict)

class Attachment(Owned, Base):
    __tablename__ = 'service_attachments'
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('service_cases.id'), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(60))
    encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))

class Policy(Base):
    __tablename__ = 'service_policies'
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    data: Mapped[dict] = mapped_column(JSONB)

class Notification(Owned, Base):
    __tablename__ = 'service_notifications'
    __table_args__ = (UniqueConstraint('event_id', 'recipient'),)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('service_cases.id'), index=True)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('service_events.id'))
    recipient: Mapped[str] = mapped_column(String(254))
    subject: Mapped[str] = mapped_column(String(250))
    encrypted_body: Mapped[bytes] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(String(24), default='queued', index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str] = mapped_column(String(200), default='')
