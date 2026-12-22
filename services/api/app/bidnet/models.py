"""BIDNET: supplier scoring, contracts with versions and staged approval, clarifications and disputes,
approval chains and the buyer team. Auctions, bids, awards and purchase orders stay in app.auctions / app.procurement."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Numeric, String, Text, UniqueConstraint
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
    compliance: Mapped[dict] = mapped_column(JSONB, default=dict)  # checklist frozen when the award is sent for approval
    updated_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    version: Mapped[int] = mapped_column(default=1)


class Settings(Owned, Base):
    """The company's BIDNET policy. compliance: {checks: [required check keys], mode: penalty|exclude, penalty: points}."""
    __tablename__ = 'bidnet_settings'
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), unique=True)
    compliance: Mapped[dict] = mapped_column(JSONB)
    contract: Mapped[dict] = mapped_column(JSONB, default=dict)  # legacy: {quantity_tolerance, extras_cap}; now in rules
    rules: Mapped[dict] = mapped_column(JSONB, default=dict)  # {rule key: {value, min, max, locked}} (see rules.py)
    updated_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    version: Mapped[int] = mapped_column(default=1)


class Contract(Owned, Base):
    __tablename__ = 'bidnet_contracts'
    __table_args__ = (UniqueConstraint('company_id', 'code'), UniqueConstraint('award_id'), CheckConstraint(
        "status IN ('draft','extras_quote','extras_quoted','pending_approval','changes_requested','rejected','approved','sent','accepted','declined','not_accepted','cancelled')", name='ck_bidnet_contract_status'))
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
        CheckConstraint("kind IN ('review','approval')", name='ck_bidnet_step_kind'), CheckConstraint("rule IN ('all','min')", name='ck_bidnet_step_rule'))
    contract_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bidnet_contracts.id'), index=True)
    number: Mapped[int]  # contract version
    position: Mapped[int]
    stage: Mapped[int]
    name: Mapped[str] = mapped_column(String(120))
    lane: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(20), default='review')
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))  # only this person may decide the step
    mandatory: Mapped[bool] = mapped_column(Boolean, default=False)                 # the stage cannot finish without this step
    rule: Mapped[str] = mapped_column(String(10), default='all')                     # the stage's rule: all, or at least min_approvals
    min_approvals: Mapped[int] = mapped_column(default=0)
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
        CheckConstraint("waiting_on IN ('buyer','supplier','nobody')", name='ck_bidnet_case_waiting'),
        CheckConstraint("priority IN ('normal','high')", name='ck_bidnet_case_priority'))
    code: Mapped[str] = mapped_column(String(30))
    kind: Mapped[str] = mapped_column(String(20))
    subject: Mapped[str] = mapped_column(String(300))
    tag: Mapped[str] = mapped_column(String(30), default='')
    priority: Mapped[str] = mapped_column(String(10), default='normal')
    escalated_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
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


class SignCode(Owned, Base):
    """A one-time code emailed to the supplier contact to sign a contract. Not in the change history (see migration)."""
    __tablename__ = 'bidnet_sign_codes'
    contract_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bidnet_contracts.id'), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    code_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    channel: Mapped[str] = mapped_column(String(10), default='email')  # email | sms


class SupplierDocument(Owned, Base):
    """A compliance document uploaded by the supplier in BIDNET. Counts for the compliance gate once verified by a buyer."""
    __tablename__ = 'bidnet_supplier_documents'
    __table_args__ = (CheckConstraint("kind IN ('gst','registration','pan','compliance','certificate')", name='ck_bidnet_supplier_doc_kind'),
                      CheckConstraint("status IN ('pending','verified','rejected','superseded')", name='ck_bidnet_supplier_doc_status'))
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('suppliers.id'), index=True)
    auction_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('sourcing_auctions.id'))
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    file: Mapped[dict] = mapped_column(JSONB)
    expires_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default='pending')
    uploaded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str] = mapped_column(Text, default='')
    version: Mapped[int] = mapped_column(default=1)


class BuyerRules(Owned, Base):
    """A buyer entity's own rule defaults (within the company ranges). Phase 1: the company itself is the buyer entity."""
    __tablename__ = 'bidnet_buyer_rules'
    __table_args__ = (UniqueConstraint('company_id', 'buyer_id'),)
    buyer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    values: Mapped[dict] = mapped_column(JSONB, default=dict)
    updated_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    version: Mapped[int] = mapped_column(default=1)


class Deviation(Owned, Base):
    """Something a supplier did against a commitment (did not sign a won award, missed the deadline...). Always
    recorded; shown in evaluations so buyers can decide. Never deleted; withdrawn with a reason if recorded in error."""
    __tablename__ = 'bidnet_deviations'
    __table_args__ = (CheckConstraint("kind IN ('non_acceptance','missed_deadline','withdrawn_after_award','other')", name='ck_bidnet_deviation_kind'),
                      CheckConstraint("status IN ('active','withdrawn')", name='ck_bidnet_deviation_status'))
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('suppliers.id'), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    auction_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('sourcing_auctions.id'))
    contract_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('bidnet_contracts.id'))
    note: Mapped[str] = mapped_column(Text, default='')
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))  # empty: recorded by the system
    status: Mapped[str] = mapped_column(String(20), default='active')
    withdrawn_reason: Mapped[str] = mapped_column(Text, default='')
    version: Mapped[int] = mapped_column(default=1)


class Deposit(Owned, Base):
    """A bid deposit (EMD) recorded by the buyer. The money itself is handled outside the system."""
    __tablename__ = 'bidnet_deposits'
    __table_args__ = (UniqueConstraint('auction_id', 'revision', 'supplier_id'),
                      CheckConstraint("status IN ('received','refunded','forfeit_recorded')", name='ck_bidnet_deposit_status'))
    auction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sourcing_auctions.id'), index=True)
    revision: Mapped[int] = mapped_column()
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('suppliers.id'), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    reference: Mapped[str] = mapped_column(String(200))
    received_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default='received')
    note: Mapped[str] = mapped_column(Text, default='')
    recorded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    version: Mapped[int] = mapped_column(default=1)
