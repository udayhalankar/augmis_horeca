import uuid
from datetime import datetime
from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint, Index, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base, utcnow
from app.sales.models import Owned

class Matrix(Owned, Base):
    __tablename__ = 'approval_matrices'
    name: Mapped[str] = mapped_column(String(150))
    version: Mapped[int] = mapped_column(default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    priority: Mapped[int] = mapped_column(default=100)
    rules: Mapped[dict] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))

class Request(Owned, Base):
    __tablename__ = 'approval_requests'
    __table_args__ = (UniqueConstraint('company_id','source','source_id','source_version'),
        Index('uq_approval_active_source','company_id','source','source_id',unique=True,postgresql_where=text("status IN ('pending','clarification')")),)
    source: Mapped[str] = mapped_column(String(40), index=True)
    source_id: Mapped[uuid.UUID]
    source_version: Mapped[int]
    code: Mapped[str] = mapped_column(String(80))
    approval_type: Mapped[str] = mapped_column(String(40), index=True)
    module: Mapped[str] = mapped_column(String(30))
    requested_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    excluded: Mapped[list] = mapped_column(JSONB, default=list)
    permission: Mapped[str] = mapped_column(String(100))
    context: Mapped[dict] = mapped_column(JSONB)
    steps: Mapped[list] = mapped_column(JSONB)
    level: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(24), default='pending', index=True)
    version: Mapped[int] = mapped_column(default=1)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    escalated: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class Event(Owned, Base):
    __tablename__ = 'approval_events'
    request_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('approval_requests.id'), index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    action: Mapped[str] = mapped_column(String(40))
    note: Mapped[str] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSONB, default=dict)

class Delegation(Owned, Base):
    __tablename__ = 'approval_delegations'
    delegator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    delegate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    approval_type: Mapped[str] = mapped_column(String(40))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(default=1)
    note: Mapped[str] = mapped_column(Text)

class Proposal(Owned, Base):
    __tablename__ = 'approval_proposals'
    kind: Mapped[str] = mapped_column(String(30))
    target_id: Mapped[uuid.UUID]
    target_version: Mapped[int]
    before: Mapped[str] = mapped_column(String(60))
    after: Mapped[str] = mapped_column(String(60))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default='pending')
    version: Mapped[int] = mapped_column(default=1)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
