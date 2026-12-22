"""Approved auction configuration, supplier participation and immutable live bids."""
import uuid
from sqlalchemy import CheckConstraint, ForeignKey, String, Text, UniqueConstraint, Index, text, DateTime, Numeric
from datetime import datetime
from decimal import Decimal
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base
from app.sales.models import Owned


class Auction(Owned, Base):
    __tablename__ = 'sourcing_auctions'
    __table_args__ = (UniqueConstraint('company_id', 'code'), CheckConstraint(
        "status IN ('draft','pending_approval','approved','scheduled','live','closed','evaluation','awarded','cancelled','rejected')",
        name='ck_auction_status'), Index('uq_auction_active_requisition','company_id','requisition_id',unique=True,
            postgresql_where=text("status NOT IN ('cancelled','rejected')")))
    code: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(30), default='draft', index=True)
    version: Mapped[int] = mapped_column(default=1)
    revision: Mapped[int] = mapped_column(default=1)
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('procurement_documents.id'))
    requisition_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('procurement_documents.id'), index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    edited_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    config: Mapped[dict] = mapped_column(JSONB)


class Snapshot(Owned, Base):
    __tablename__ = 'sourcing_auction_snapshots'
    __table_args__ = (UniqueConstraint('auction_id', 'revision', 'stage'),)
    auction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auctions.id'), index=True)
    revision: Mapped[int]
    stage: Mapped[str] = mapped_column(String(20))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    data: Mapped[dict] = mapped_column(JSONB)


class Event(Owned, Base):
    __tablename__ = 'sourcing_auction_events'
    auction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auctions.id'), index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    action: Mapped[str] = mapped_column(String(40))
    note: Mapped[str] = mapped_column(Text)
    revision: Mapped[int]


class Participant(Owned, Base):
    __tablename__ = 'sourcing_auction_participants'
    __table_args__ = (UniqueConstraint('auction_id','revision','contact_id'),
        CheckConstraint("qualification IN ('pending','qualified','rejected')",name='ck_auction_qualification'),
        CheckConstraint("participation IN ('invited','confirmed','declined','revoked')",name='ck_auction_participation'))
    auction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auctions.id'),index=True)
    revision: Mapped[int]
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('suppliers.id'))
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    invited_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    qualification: Mapped[str] = mapped_column(String(20),default='pending')
    participation: Mapped[str] = mapped_column(String(20),default='invited')
    version: Mapped[int] = mapped_column(default=1)
    evidence: Mapped[dict] = mapped_column(JSONB,default=dict)
    acceptance: Mapped[dict] = mapped_column(JSONB,default=dict)


class Question(Owned, Base):
    __tablename__ = 'sourcing_auction_questions'
    auction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auctions.id'),index=True)
    participant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auction_participants.id'))
    revision: Mapped[int]
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text,default='')
    answered_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    version: Mapped[int] = mapped_column(default=1)


class Round(Owned, Base):
    __tablename__='sourcing_auction_rounds'
    __table_args__=(UniqueConstraint('auction_id','revision'),CheckConstraint("phase IN ('waiting','live','paused','closed','cancelled','blocked')",name='ck_auction_round_phase'))
    auction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auctions.id'),index=True)
    revision: Mapped[int]
    phase: Mapped[str] = mapped_column(String(20),default='waiting')
    sequence: Mapped[int] = mapped_column(default=1)
    closes_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    extensions: Mapped[int] = mapped_column(default=0)
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    remaining_seconds: Mapped[Decimal | None] = mapped_column(Numeric(24,6))
    outcome: Mapped[str] = mapped_column(String(60),default='')
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Bid(Owned, Base):
    __tablename__='sourcing_auction_bids'
    __table_args__=(UniqueConstraint('auction_id','revision','sequence'),CheckConstraint('total > 0',name='ck_auction_bid_positive'))
    auction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auctions.id'),index=True)
    revision: Mapped[int]
    sequence: Mapped[int]
    participant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auction_participants.id'))
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('suppliers.id'))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    prices: Mapped[list] = mapped_column(JSONB)
    total: Mapped[Decimal] = mapped_column(Numeric(30,2))
    breakdown: Mapped[dict] = mapped_column(JSONB,default=dict)


class Attempt(Owned, Base):
    __tablename__='sourcing_auction_bid_attempts'
    __table_args__=(UniqueConstraint('company_id','actor_id','command_id'),)
    auction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auctions.id'),index=True)
    participant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auction_participants.id'))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    command_id: Mapped[uuid.UUID]
    fingerprint: Mapped[str] = mapped_column(String(64))
    acknowledgement: Mapped[dict] = mapped_column(JSONB)


class Evaluation(Owned, Base):
    __tablename__='sourcing_auction_evaluations'
    auction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auctions.id'),index=True)
    revision: Mapped[int]
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    snapshot: Mapped[dict] = mapped_column(JSONB)


class Award(Owned, Base):
    __tablename__='sourcing_auction_awards'
    __table_args__=(Index('uq_auction_active_award','auction_id','revision',unique=True,postgresql_where=text("status NOT IN ('rejected','withdrawn')")),
        UniqueConstraint('purchase_order_id'),CheckConstraint("status IN ('pending_approval','approved','rejected','withdrawn')",name='ck_auction_award_status'))
    auction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auctions.id'),index=True)
    revision: Mapped[int]
    evaluation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auction_evaluations.id'))
    bid_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auction_bids.id'))
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('suppliers.id'))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    purchase_order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('procurement_documents.id'))
    status: Mapped[str] = mapped_column(String(30),default='pending_approval')
    version: Mapped[int] = mapped_column(default=1)
    justification: Mapped[str] = mapped_column(Text)
