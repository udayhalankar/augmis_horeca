"""BIDNET: supplier scoring, contracts with versions and staged approval, clarifications and disputes,
approval chains and the buyer team. Auctions, bids, awards and purchase orders stay in app.auctions / app.procurement."""
import uuid
from datetime import datetime
from decimal import Decimal
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base
from app.sales.models import Owned


class Scorecard(Owned, Base):
    """The buyer's weighted evaluation of the final bids of one auction revision."""
    __tablename__ = 'bidnet_scorecards'
    __table_args__ = (UniqueConstraint('auction_id', 'revision'),)
    auction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auctions.id'), index=True)
    revision: Mapped[int]
    weights: Mapped[dict] = mapped_column(JSONB)
    scores: Mapped[dict] = mapped_column(JSONB, default=dict)  # supplier_id -> technical, commercial, delivery, lead_days, ...
    selected_bid_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('sourcing_auction_bids.id'))
    comment: Mapped[str] = mapped_column(Text, default='')
    award_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('sourcing_auction_awards.id'))
    updated_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    version: Mapped[int] = mapped_column(default=1)


class Contract(Owned, Base):
    __tablename__ = 'bidnet_contracts'
    __table_args__ = (UniqueConstraint('company_id', 'code'), UniqueConstraint('award_id'), CheckConstraint(
        "status IN ('draft','pending_approval','changes_requested','rejected','approved','sent','accepted','declined')", name='ck_bidnet_contract_status'))
    code: Mapped[str] = mapped_column(String(30))
    auction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auctions.id'), index=True)
    award_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auction_awards.id'))
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('suppliers.id'), index=True)
    purchase_order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('procurement_documents.id'))
    status: Mapped[str] = mapped_column(String(30), default='draft', index=True)
    current: Mapped[int] = mapped_column(default=1)  # current version number
    chain_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('bidnet_approval_chains.id'))
    chain_name: Mapped[str] = mapped_column(String(160), default='')
    respond_by: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    response: Mapped[dict] = mapped_column(JSONB, default=dict)  # supplier's answer: decision, comments, signed document
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    version: Mapped[int] = mapped_column(default=1)


class ContractVersion(Owned, Base):
    """Every saved change to a contract is a new version; older versions are never changed."""
    __tablename__ = 'bidnet_contract_versions'
    __table_args__ = (UniqueConstraint('contract_id', 'number'),)
    contract_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bidnet_contracts.id'), index=True)
    number: Mapped[int]
    label: Mapped[str] = mapped_column(String(200))
    terms: Mapped[dict] = mapped_column(JSONB)
    lines: Mapped[list] = mapped_column(JSONB)
    documents: Mapped[list] = mapped_column(JSONB, default=list)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(30, 2))
    tax: Mapped[Decimal] = mapped_column(Numeric(30, 2))
    total: Mapped[Decimal] = mapped_column(Numeric(30, 2))
    change_reason: Mapped[str] = mapped_column(Text, default='')
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))


class ContractStep(Owned, Base):
    """One approval step of one contract version, copied from the approval chain when the version is submitted."""
    __tablename__ = 'bidnet_contract_steps'
    __table_args__ = (UniqueConstraint('contract_id', 'number', 'position'), CheckConstraint(
        "state IN ('waiting','current','approved','rejected','changes_requested','skipped')", name='ck_bidnet_step_state'),
        CheckConstraint("kind IN ('review','approval')", name='ck_bidnet_step_kind'))
    contract_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bidnet_contracts.id'), index=True)
    number: Mapped[int]  # contract version
    position: Mapped[int]
    stage: Mapped[int]
    name: Mapped[str] = mapped_column(String(120))
    lane: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(20), default='review')
    state: Mapped[str] = mapped_column(String(20), default='waiting')
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    comment: Mapped[str] = mapped_column(Text, default='')


class Case(Owned, Base):
    """A clarification or technical question (usually before or during an auction) or a dispute (after the PO)."""
    __tablename__ = 'bidnet_cases'
    __table_args__ = (UniqueConstraint('company_id', 'code'), CheckConstraint(
        "kind IN ('clarification','technical','dispute')", name='ck_bidnet_case_kind'),
        CheckConstraint("status IN ('open','closed','converted')", name='ck_bidnet_case_status'),
        CheckConstraint("waiting_on IN ('buyer','supplier','nobody')", name='ck_bidnet_case_waiting'))
    code: Mapped[str] = mapped_column(String(30))
    kind: Mapped[str] = mapped_column(String(20))
    subject: Mapped[str] = mapped_column(String(300))
    auction_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('sourcing_auctions.id'), index=True)
    contract_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('bidnet_contracts.id'), index=True)
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('suppliers.id'), index=True)
    status: Mapped[str] = mapped_column(String(20), default='open', index=True)
    waiting_on: Mapped[str] = mapped_column(String(20), default='buyer')
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    converted_to: Mapped[int | None]  # contract version created from a dispute
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    version: Mapped[int] = mapped_column(default=1)


class CaseMessage(Owned, Base):
    __tablename__ = 'bidnet_case_messages'
    __table_args__ = (CheckConstraint("side IN ('buyer','supplier','internal')", name='ck_bidnet_message_side'),)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bidnet_cases.id'), index=True)
    side: Mapped[str] = mapped_column(String(20))
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    body: Mapped[str] = mapped_column(Text)
    attachments: Mapped[list] = mapped_column(JSONB, default=list)


class ApprovalChain(Owned, Base):
    __tablename__ = 'bidnet_approval_chains'
    __table_args__ = (CheckConstraint("match IN ('all','any')", name='ck_bidnet_chain_match'),)
    name: Mapped[str] = mapped_column(String(160))
    match: Mapped[str] = mapped_column(String(10), default='all')
    steps: Mapped[list] = mapped_column(JSONB)       # [{name, lane, kind, parallel}]
    conditions: Mapped[list] = mapped_column(JSONB, default=list)  # [{field, op, value}]
    priority: Mapped[int] = mapped_column(default=100)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    version: Mapped[int] = mapped_column(default=1)


class TeamMember(Owned, Base):
    __tablename__ = 'bidnet_team_members'
    __table_args__ = (UniqueConstraint('company_id', 'user_id'),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    role: Mapped[str] = mapped_column(String(60))
    lane: Mapped[str] = mapped_column(String(40))
    duty: Mapped[str] = mapped_column(String(120), default='')
    approval_limit: Mapped[Decimal] = mapped_column(Numeric(30, 2), default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(default=1)


class RolePermissions(Owned, Base):
    __tablename__ = 'bidnet_role_permissions'
    __table_args__ = (UniqueConstraint('company_id', 'role'),)
    role: Mapped[str] = mapped_column(String(60))
    permissions: Mapped[list] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(default=1)
