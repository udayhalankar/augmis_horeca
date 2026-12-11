"""RECLAIM foundation: one settings row per company, the pilot services and the cities it serves."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, LargeBinary, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base, utcnow
from app.sales.models import Owned


class Settings(Base):
    __tablename__ = 'reclaim_settings'
    __table_args__ = (CheckConstraint('commission_percent BETWEEN 0 AND 50', name='ck_reclaim_commission'),
                      CheckConstraint('review_days BETWEEN 2 AND 30', name='ck_reclaim_review_days'),
                      CheckConstraint('provider_response_hours BETWEEN 1 AND 168', name='ck_reclaim_provider_hours'),
                      Index('uq_reclaim_one_open', text('(true)'), unique=True, postgresql_where=text('is_open')))   # one company runs RECLAIM
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), primary_key=True)
    is_open: Mapped[bool] = mapped_column(Boolean, default=False)                              # new registrations and cases
    commission_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal('10'))  # copied onto each agreement at award
    review_days: Mapped[int] = mapped_column(Integer, default=7)                               # requester's time to review submitted work
    reminder_days: Mapped[list] = mapped_column(JSONB, default=lambda: [3, 6])
    provider_response_hours: Mapped[int] = mapped_column(Integer, default=24)                  # then the case goes to the next nearest provider
    auto_approve: Mapped[bool] = mapped_column(Boolean, default=True)                          # approve business providers when the GST check passes
    subscription_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal('499'))  # monthly, for providers of subscription services
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Service(Owned, Base):
    __tablename__ = 'reclaim_services'
    __table_args__ = (UniqueConstraint('company_id', 'code', name='uq_reclaim_service_code'),)
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default='')
    rules: Mapped[list] = mapped_column(JSONB, default=list)     # what providers must never do, shown to both sides
    category: Mapped[str] = mapped_column(String(20), default='business')
    model: Mapped[str] = mapped_column(String(20), default='commission')   # commission: paid through RECLAIM; subscription: providers subscribe, parties settle directly
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class City(Owned, Base):
    __tablename__ = 'reclaim_cities'
    __table_args__ = (Index('uq_reclaim_city_name', 'company_id', text('lower(name)'), text('lower(state)'), unique=True),
                      CheckConstraint('latitude BETWEEN 6 AND 38 AND longitude BETWEEN 68 AND 98', name='ck_reclaim_city_india'))
    name: Mapped[str] = mapped_column(String(120))
    state: Mapped[str] = mapped_column(String(80))
    aliases: Mapped[list] = mapped_column(JSONB, default=list)   # other spellings people search for
    latitude: Mapped[Decimal] = mapped_column(Numeric(8, 5))     # city centre, used to find the next nearest provider
    longitude: Mapped[Decimal] = mapped_column(Numeric(8, 5))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class Account(Owned, Base):
    """Someone registered with RECLAIM: a person or a business. Every account can ask for services at once;
    offering services is a separate application (provider_status) that staff approve."""
    __tablename__ = 'reclaim_accounts'
    __table_args__ = (UniqueConstraint('company_id', 'code', name='uq_reclaim_account_code'),
                      CheckConstraint("holder IN ('individual','business')", name='ck_reclaim_account_holder'),
                      CheckConstraint("status IN ('active','suspended')", name='ck_reclaim_account_status'),
                      CheckConstraint("provider_status IN ('none','pending','returned','approved','rejected')", name='ck_reclaim_provider_status'))
    code: Mapped[str] = mapped_column(String(20))
    holder: Mapped[str] = mapped_column(String(10), default='individual')
    status: Mapped[str] = mapped_column(String(20), default='active', index=True)               # the account as a whole
    provider_status: Mapped[str] = mapped_column(String(20), default='none', index=True)        # the application to offer services
    legal_name: Mapped[str] = mapped_column(String(200))                                        # a person's full name, or the registered business name
    trade_name: Mapped[str] = mapped_column(String(200), default='')
    gstin: Mapped[str] = mapped_column(String(15), default='')                                  # businesses only
    pan_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)             # providers; kept encrypted
    pan_last4: Mapped[str] = mapped_column(String(4), default='')
    contact_name: Mapped[str] = mapped_column(String(150))
    phone: Mapped[str] = mapped_column(String(10))
    email: Mapped[str] = mapped_column(String(254))
    address: Mapped[str] = mapped_column(Text)
    pincode: Mapped[str] = mapped_column(String(6))
    city_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_cities.id'))
    service_ids: Mapped[list] = mapped_column(JSONB, default=list)                       # providers: what they offer
    requested_service_ids: Mapped[list] = mapped_column(JSONB, default=list)             # approved providers: services in a new group, waiting for a staff check
    city_ids: Mapped[list] = mapped_column(JSONB, default=list)                          # providers: where they work
    experience: Mapped[str] = mapped_column(Text, default='')
    qualification: Mapped[str] = mapped_column(Text, default='')                         # e.g. a priest's training and the temples they serve
    terms_version: Mapped[str] = mapped_column(String(40))
    terms_accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)   # registration, or the last provider application
    gst_confirmed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'), nullable=True)
    gst_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    gst_outcome: Mapped[str] = mapped_column(String(20), default='')
    gst_check: Mapped[dict] = mapped_column(JSONB, default=dict)
    review_note: Mapped[str] = mapped_column(Text, default='')
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class Document(Owned, Base):
    """A provider's proof (PAN card, ID, qualification), stored encrypted. Seen only by its owner and RECLAIM staff."""
    __tablename__ = 'reclaim_documents'
    __table_args__ = (CheckConstraint("kind IN ('pan','id_proof','qualification','other')", name='ck_reclaim_document_kind'),)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_accounts.id'), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(60))
    size: Mapped[int] = mapped_column(Integer)
    encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))


class Member(Owned, Base):
    """A person who signs in for an account: its owner, or a provider's team member (invited by the owner)."""
    __tablename__ = 'reclaim_members'
    __table_args__ = (CheckConstraint("role IN ('owner','member')", name='ck_reclaim_member_role'),
                      CheckConstraint("status IN ('invited','active','removed','cancelled')", name='ck_reclaim_member_status'),
                      Index('uq_reclaim_member_user', 'user_id', unique=True, postgresql_where=text("status = 'active'")),
                      Index('uq_reclaim_member_invite', 'invite_token_hash', unique=True, postgresql_where=text('invite_token_hash IS NOT NULL')))
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_accounts.id'), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'), nullable=True)
    email: Mapped[str] = mapped_column(String(254))
    full_name: Mapped[str] = mapped_column(String(150))
    role: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10))
    invite_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    invite_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    invited_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'), nullable=True)
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Subscription(Owned, Base):
    """A provider's paid month(s) for subscription services. Recorded by staff until a payment partner is connected."""
    __tablename__ = 'reclaim_subscriptions'
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_accounts.id'), index=True)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    reference: Mapped[str] = mapped_column(String(120))
    recorded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    status: Mapped[str] = mapped_column(String(10), default='active')    # active | cancelled


class Case(Owned, Base):
    """A request for a service. Public details are shown to matching providers; the exact address and phone only after acceptance."""
    __tablename__ = 'reclaim_cases'
    __table_args__ = (UniqueConstraint('company_id', 'code', name='uq_reclaim_case_code'),
                      CheckConstraint("status IN ('open','in_review','returned','rejected','accepted','closed','cancelled')", name='ck_reclaim_case_status'))
    code: Mapped[str] = mapped_column(String(20))
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_accounts.id'), index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_services.id'), index=True)
    city_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_cities.id'), index=True)
    title: Mapped[str] = mapped_column(String(120))
    details: Mapped[str] = mapped_column(Text)
    locality: Mapped[str] = mapped_column(String(120))          # shown to providers
    address: Mapped[str] = mapped_column(Text, default='')      # private until acceptance
    contact_phone: Mapped[str] = mapped_column(String(10))      # private until acceptance
    preferred_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    budget: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    flags: Mapped[list] = mapped_column(JSONB, default=list)    # why it waits for a reviewer
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_response_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    review_note: Mapped[str] = mapped_column(Text, default='')
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class Response(Owned, Base):
    """A provider's offer for a case: their price, message and when they can do it."""
    __tablename__ = 'reclaim_responses'
    __table_args__ = (CheckConstraint("status IN ('sent','withdrawn','accepted','declined')", name='ck_reclaim_response_status'),
                      Index('uq_reclaim_response_live', 'case_id', 'account_id', unique=True, postgresql_where=text("status IN ('sent','accepted')")))
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_cases.id'), index=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_accounts.id'), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    message: Mapped[str] = mapped_column(Text)
    available_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(10), default='sent')
    version: Mapped[int] = mapped_column(Integer, default=1)
