"""RECLAIM foundation: one settings row per company, the pilot services and the cities it serves."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import JSON, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, LargeBinary, Numeric, String, Text, UniqueConstraint, text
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
    subscription_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal('500'))  # monthly, for providers of subscription services
    places_version: Mapped[int] = mapped_column(Integer, default=0)                            # which built-in place list this company has (service.PLACES_VERSION)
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
    proposed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('reclaim_accounts.id'), nullable=True)   # a provider suggested it
    proposal: Mapped[str] = mapped_column(String(10), default='')          # '' (staff made it) | pending | approved | declined
    proposal_note: Mapped[str] = mapped_column(Text, default='')           # staff's reason when declining


class City(Owned, Base):
    """A place RECLAIM lists: a city, a town, an area within one (a village or a locality), or a temple or other place of worship.
    Providers choose a native place and the places they serve; requesters see only places someone serves."""
    __tablename__ = 'reclaim_cities'
    __table_args__ = (Index('uq_reclaim_place_name', 'company_id', text('lower(name)'), text('lower(district)'), text('lower(state)'), unique=True),
                      CheckConstraint("kind IN ('city','town','area','temple')", name='ck_reclaim_place_kind'),
                      Index('uq_reclaim_place_temple', 'company_id', 'temple_id', unique=True, postgresql_where=text('temple_id IS NOT NULL')),
                      CheckConstraint('latitude BETWEEN 6 AND 38 AND longitude BETWEEN 68 AND 98', name='ck_reclaim_city_india'))
    name: Mapped[str] = mapped_column(String(120))
    state: Mapped[str] = mapped_column(String(80))
    district: Mapped[str] = mapped_column(String(80), default='')
    kind: Mapped[str] = mapped_column(String(10), default='city')
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('reclaim_cities.id'), nullable=True)   # an area's town or city
    proposed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('reclaim_accounts.id'), nullable=True)
    proposal: Mapped[str] = mapped_column(String(10), default='')          # '' | pending | approved | declined
    proposal_note: Mapped[str] = mapped_column(Text, default='')
    aliases: Mapped[list] = mapped_column(JSONB, default=list)   # other spellings people search for
    geonames_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pincode: Mapped[str] = mapped_column(String(6), default='')        # an area added from the post office list
    temple_id: Mapped[int | None] = mapped_column(Integer, nullable=True)   # the entry in the shared temple list it was added from
    map_ref: Mapped[str] = mapped_column(String(40), default='')   # the OpenStreetMap object a suggested place was found as, e.g. N123456
    latitude: Mapped[Decimal] = mapped_column(Numeric(8, 5))     # city centre, used to find the next nearest provider
    longitude: Mapped[Decimal] = mapped_column(Numeric(8, 5))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class Temple(Base):
    """A temple or other place of worship in India, shared by every company: major temples checked by hand, Wikidata (CC0) and
    OpenStreetMap (ODbL). Searched by name or other names; one becomes a company's place (a City of kind temple) only when someone picks it."""
    __tablename__ = 'reclaim_temples'
    __table_args__ = (Index('ix_reclaim_temple_name', text('lower(name) text_pattern_ops')),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    aliases: Mapped[str] = mapped_column(Text, default='')        # other names, separated by ;
    find: Mapped[str] = mapped_column(Text, default='')           # lower-case name and other names, for searching
    near: Mapped[str] = mapped_column(String(120), default='')    # the nearest listed town
    district: Mapped[str] = mapped_column(String(80), default='')
    state: Mapped[str] = mapped_column(String(80))
    latitude: Mapped[Decimal] = mapped_column(Numeric(8, 5))
    longitude: Mapped[Decimal] = mapped_column(Numeric(8, 5))
    religion: Mapped[str] = mapped_column(String(12), default='hindu')
    source: Mapped[str] = mapped_column(String(40), default='')   # curated | wikidata:Q… | osm:n…
    fame: Mapped[int] = mapped_column(Integer, default=0)         # 1000+ for hand-checked temples, else Wikipedia languages; searched first
    grp: Mapped[str] = mapped_column(String(30), default='')      # Jyotirlinga, Ashtavinayak, Shakti Peeth…


class Locality(Base):
    """An area of India by post office (India Post directory via GeoNames), shared by every company. Searched by name or PIN;
    one becomes a company's place (a City of kind area) only when someone picks it."""
    __tablename__ = 'reclaim_localities'
    __table_args__ = (Index('ix_reclaim_locality_name', text('lower(name) text_pattern_ops')), Index('ix_reclaim_locality_pin', 'pincode'))
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    pincode: Mapped[str] = mapped_column(String(6))
    district: Mapped[str] = mapped_column(String(80))
    state: Mapped[str] = mapped_column(String(80))
    latitude: Mapped[Decimal] = mapped_column(Numeric(8, 5))
    longitude: Mapped[Decimal] = mapped_column(Numeric(8, 5))
    accuracy: Mapped[int] = mapped_column(Integer)        # 1: only the district's centre is known ... 4: the place itself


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
    phone: Mapped[str] = mapped_column(String(16))                                          # with the country code, e.g. +919820012345
    email: Mapped[str] = mapped_column(String(254))
    address: Mapped[str] = mapped_column(Text)
    pincode: Mapped[str] = mapped_column(String(12))                                        # PIN in India, postal code elsewhere
    country: Mapped[str] = mapped_column(String(2), default='IN')
    city_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('reclaim_cities.id'), nullable=True)   # a city RECLAIM serves (people in India)
    city_name: Mapped[str] = mapped_column(String(120), default='')                         # where someone abroad lives
    service_ids: Mapped[list] = mapped_column(JSONB, default=list)                       # providers: what they offer
    requested_service_ids: Mapped[list] = mapped_column(JSONB, default=list)             # approved providers: services in a new group, waiting for a staff check
    city_ids: Mapped[list] = mapped_column(JSONB, default=list)                          # providers: where they work
    experience: Mapped[str] = mapped_column(Text, default='')
    qualification: Mapped[str] = mapped_column(Text, default='')                         # e.g. a priest's training and the temples they serve
    qualification_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)   # staff checked it against the proof
    police_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)   # staff checked the police verification; needed for family care
    about: Mapped[str] = mapped_column(Text, default='')                                 # providers: a short introduction on their profile
    languages: Mapped[list] = mapped_column(JSONB, default=list)                         # providers: languages they work in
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
    notify_email: Mapped[bool] = mapped_column(Boolean, default=True)
    notify_whatsapp: Mapped[bool] = mapped_column(Boolean, default=False)                # only with the person's opt-in
    registered_at_place: Mapped[dict] = mapped_column(JSONB, default=dict)               # where the phone was at registration (lat, lng, accuracy, at); staff only, for fraud checks
    version: Mapped[int] = mapped_column(Integer, default=1)


class Document(Owned, Base):
    """A provider's proof (PAN card, ID, qualification, police verification), stored encrypted. Seen only by its owner and RECLAIM staff."""
    __tablename__ = 'reclaim_documents'
    __table_args__ = (CheckConstraint("kind IN ('selfie','pan','id_proof','qualification','police','other')", name='ck_reclaim_document_kind'),)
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
                      Index('uq_reclaim_member_invite', 'invite_token_hash', unique=True, postgresql_where=text('invite_token_hash IS NOT NULL')),
                      Index('uq_reclaim_member_phone', 'phone', unique=True, postgresql_where=text("status = 'active' AND phone IS NOT NULL")))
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
    updates_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)   # last time Home showed their updates
    updates_opened: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")      # keys of updates they opened; Home does not show those again
    phone: Mapped[str | None] = mapped_column(String(16), nullable=True)      # verified mobile used to sign in, with the country code


class Subscription(Owned, Base):
    """A provider's paid month(s) for subscription services. Recorded by staff until a payment partner is connected."""
    __tablename__ = 'reclaim_subscriptions'
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_accounts.id'), index=True)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    reference: Mapped[str] = mapped_column(String(120))
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'), nullable=True)   # empty when an offer was applied automatically
    offer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('reclaim_offers.id'), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(10), default='active')    # active | cancelled


class Case(Owned, Base):
    """A request for a service. Public details are shown to matching providers; the exact address and phone only after acceptance."""
    __tablename__ = 'reclaim_cases'
    __table_args__ = (UniqueConstraint('company_id', 'code', name='uq_reclaim_case_code'),
                      CheckConstraint("status IN ('open','in_review','returned','rejected','accepted','delivered','disputed','closed','cancelled')", name='ck_reclaim_case_status'))
    code: Mapped[str] = mapped_column(String(20))
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_accounts.id'), index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_services.id'), index=True)
    city_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_cities.id'), index=True)
    title: Mapped[str] = mapped_column(String(120))
    details: Mapped[str] = mapped_column(Text)
    locality: Mapped[str] = mapped_column(String(120))          # shown to providers
    address: Mapped[str] = mapped_column(Text, default='')      # private until acceptance
    contact_phone: Mapped[str] = mapped_column(String(16))      # private until acceptance; with the country code
    preferred_date: Mapped[date | None] = mapped_column(Date, nullable=True)   # family care: the day care starts
    place_type: Mapped[str] = mapped_column(String(20), default='')            # family care: home, hospital, worship… (cases.PLACE_TYPES)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)   # family care: when care starts and ends
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    needs: Mapped[list] = mapped_column(JSONB, default=list)                    # family care: special needs (cases.NEEDS); providers see them
    needs_note: Mapped[str] = mapped_column(Text, default='')                   # family care: other needs, in the person's words
    person_age: Mapped[int | None] = mapped_column(Integer, nullable=True)       # family care: age of the person cared for
    attendant: Mapped[str] = mapped_column(String(10), default='any')           # family care: preferred attendant (cases.ATTENDANTS)
    budget: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    flags: Mapped[list] = mapped_column(JSONB, default=list)    # why it waits for a reviewer
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_response_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    review_note: Mapped[str] = mapped_column(Text, default='')
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)      # the requester removed a cancelled request from their list
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)     # the provider sent proof of completion
    review_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)     # then completion is accepted automatically
    reminded: Mapped[list] = mapped_column(JSONB, default=list)                                        # reminder days already sent
    completed_how: Mapped[str] = mapped_column(String(20), default='')                                 # accepted | automatic | arbitration
    completion_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)   # the requester opened the finished request
    submitted_at_place: Mapped[dict] = mapped_column(JSONB, default=dict)                              # where the requester was when posting (if shared); staff only
    meeting_kind: Mapped[str] = mapped_column(String(10), default='')                                  # link | jitsi
    meeting_url: Mapped[str] = mapped_column(String(500), default='')
    meeting_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    service_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)   # the provider started; their location is shared until completion
    version: Mapped[int] = mapped_column(Integer, default=1)


class Response(Owned, Base):
    """A provider's offer for a case: their price, message and when they can do it."""
    __tablename__ = 'reclaim_responses'
    __table_args__ = (CheckConstraint("status IN ('sent','withdrawn','accepted','declined')", name='ck_reclaim_response_status'),
                      CheckConstraint("kind IN ('accept','counter')", name='ck_reclaim_response_kind'),
                      Index('uq_reclaim_response_live', 'case_id', 'account_id', unique=True, postgresql_where=text("status IN ('sent','accepted')")))
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_cases.id'), index=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_accounts.id'), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    kind: Mapped[str] = mapped_column(String(10), default='counter')   # accept: the request as posted; counter: different price or date
    included: Mapped[list] = mapped_column(JSONB, default=list)          # what the price covers, from INCLUDED
    message: Mapped[str] = mapped_column(Text, default='')               # an optional short note, checked for contact details
    available_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(10), default='sent')
    version: Mapped[int] = mapped_column(Integer, default=1)


class Offer(Owned, Base):
    """Free months of subscription for newly approved providers, e.g. "1 year free for the first 1000 providers"."""
    __tablename__ = 'reclaim_offers'
    __table_args__ = (CheckConstraint('free_months BETWEEN 1 AND 36', name='ck_reclaim_offer_months'), CheckConstraint('max_providers IS NULL OR max_providers > 0', name='ck_reclaim_offer_limit'))
    name: Mapped[str] = mapped_column(String(120))
    free_months: Mapped[int] = mapped_column(Integer)
    max_providers: Mapped[int | None] = mapped_column(Integer, nullable=True)   # empty: no limit
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)           # empty: until switched off
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class Notification(Owned, Base):
    """One email or WhatsApp message to send (an outbox): written with the change that causes it, sent and retried in the background."""
    __tablename__ = 'reclaim_notifications'
    __table_args__ = (CheckConstraint("channel IN ('email','whatsapp')", name='ck_reclaim_notification_channel'),
                      CheckConstraint("status IN ('pending','sent','failed','skipped')", name='ck_reclaim_notification_status'))
    account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('reclaim_accounts.id'), nullable=True, index=True)   # empty for an arbitrator
    case_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('reclaim_cases.id'), nullable=True, index=True)
    event: Mapped[str] = mapped_column(String(30))       # new_request, response, chosen, not_chosen
    channel: Mapped[str] = mapped_column(String(10))
    recipient: Mapped[str] = mapped_column(String(254))  # email address, or phone number with country code
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    params: Mapped[dict] = mapped_column(JSON, default=dict)   # WhatsApp template values
    status: Mapped[str] = mapped_column(String(10), default='pending', index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(String(300), default='')
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Payment(Owned, Base):
    """The requester's payment for a case, held by RECLAIM until the work is accepted (or an arbitrator decides), then released
    to the provider less commission, refunded, or split. Simulated until a payment partner is connected."""
    __tablename__ = 'reclaim_payments'
    __table_args__ = (CheckConstraint("status IN ('held','released','refunded','split')", name='ck_reclaim_payment_status'),
                      UniqueConstraint('case_id', name='uq_reclaim_payment_case'))
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_cases.id'))
    response_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_responses.id'))
    payer_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_accounts.id'), index=True)
    provider_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_accounts.id'), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    commission_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2))     # 0 for subscription services
    provider_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)   # paid out, after commission
    commission: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    refund_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(10), default='held', index=True)
    method: Mapped[str] = mapped_column(String(20), default='simulated')
    reference: Mapped[str] = mapped_column(String(120))
    paid_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    settled_how: Mapped[str] = mapped_column(String(20), default='')    # accepted | automatic | arbitration


class CaseFile(Owned, Base):
    """Proof of completion (from the provider) or evidence in a dispute (from either side), stored encrypted.
    The file is removed when it expires (review_days after upload), unless the case is in dispute."""
    __tablename__ = 'reclaim_case_files'
    __table_args__ = (CheckConstraint("kind IN ('proof','evidence')", name='ck_reclaim_case_file_kind'),)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_cases.id'), index=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_accounts.id'))
    uploaded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    kind: Mapped[str] = mapped_column(String(10))
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(60))
    size: Mapped[int] = mapped_column(Integer)
    encrypted: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)   # empty once removed
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    downloaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)   # first download by the requester
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Dispute(Owned, Base):
    """A disagreement about a case. Staff assign it to an arbitrator, who decides how the held payment is divided."""
    __tablename__ = 'reclaim_disputes'
    __table_args__ = (CheckConstraint("status IN ('waiting','assigned','decided')", name='ck_reclaim_dispute_status'),
                      CheckConstraint("side IN ('requester','provider')", name='ck_reclaim_dispute_side'),
                      Index('uq_reclaim_dispute_live', 'case_id', unique=True, postgresql_where=text("status <> 'decided'")))
    code: Mapped[str] = mapped_column(String(20))
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_cases.id'), index=True)
    raised_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    side: Mapped[str] = mapped_column(String(10))
    reason: Mapped[str] = mapped_column(Text)
    reply: Mapped[str] = mapped_column(Text, default='')          # the other side's account of it
    status: Mapped[str] = mapped_column(String(10), default='waiting', index=True)
    arbitrator_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'), nullable=True, index=True)
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'), nullable=True)
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provider_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)   # of the payment, before commission
    decision: Mapped[str] = mapped_column(Text, default='')
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class PhoneCode(Base):
    """A one-time code sent to a mobile number to sign in or register. Stored hashed; a verified code gives a short-lived
    registration token when the number has no account yet."""
    __tablename__ = 'reclaim_phone_codes'
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), index=True)
    phone: Mapped[str] = mapped_column(String(16), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)   # registration token, after verifying
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ip: Mapped[str] = mapped_column(String(64), default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CaseLocation(Owned, Base):
    """Where the provider was while doing the work (from Start service to completion)."""
    __tablename__ = 'reclaim_case_locations'
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_cases.id'), index=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_accounts.id'))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    lat: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    lng: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    accuracy: Mapped[int] = mapped_column(Integer, default=0)       # metres


class CaseEvent(Owned, Base):
    """One line in a request's history. 'seen_by' says who may read it: requester, provider (the chosen one, or the one it concerns), staff always."""
    __tablename__ = 'reclaim_case_events'
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_cases.id'), index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'), nullable=True)
    actor: Mapped[str] = mapped_column(String(12))                  # requester | provider | staff | arbitrator | system
    kind: Mapped[str] = mapped_column(String(40))
    text: Mapped[str] = mapped_column(Text)
    seen_by: Mapped[list] = mapped_column(JSONB, default=list)
    provider_account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('reclaim_accounts.id'), nullable=True)   # for provider-only lines: which provider


class Review(Owned, Base):
    """The requester's rating of the provider after the work is completed: 1 to 5 stars and a comment, with one reply from the provider.
    Shown on the provider's profile unless staff hid it."""
    __tablename__ = 'reclaim_reviews'
    __table_args__ = (UniqueConstraint('case_id', name='uq_reclaim_review_case'), CheckConstraint('stars BETWEEN 1 AND 5', name='ck_reclaim_review_stars'))
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_cases.id'))
    provider_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_accounts.id'), index=True)
    requester_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('reclaim_accounts.id'))
    written_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    stars: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str] = mapped_column(Text, default='')
    reply: Mapped[str] = mapped_column(Text, default='')
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    hidden_note: Mapped[str] = mapped_column(Text, default='')            # why staff hid it (seen by staff and the two sides)
