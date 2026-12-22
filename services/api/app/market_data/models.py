"""Market data for sales planning: India Post offices (pincodes) and restaurants and hotels in each city.

Post offices are public reference data shared by every company; restaurant lists belong to the company that uploaded them."""
import uuid
from datetime import datetime
from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Index, Integer, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base, utcnow


class PostOffice(Base):
    __tablename__ = 'ref_post_offices'
    __table_args__ = (UniqueConstraint('pincode', 'office_name', name='uq_ref_post_office'),
                      Index('ix_ref_post_office_state_district', 'state', 'district'))
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    pincode: Mapped[str] = mapped_column(String(6), index=True)
    office_name: Mapped[str] = mapped_column(String(150))
    office_type: Mapped[str] = mapped_column(String(10), default='')
    delivery: Mapped[str] = mapped_column(String(20), default='')
    division: Mapped[str] = mapped_column(String(100), default='')
    region: Mapped[str] = mapped_column(String(100), default='')
    circle: Mapped[str] = mapped_column(String(100), default='')
    district: Mapped[str] = mapped_column(String(100), default='')
    state: Mapped[str] = mapped_column(String(100), default='')
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class MarketOutlet(Base):
    """A restaurant, café, hotel or other food business from an uploaded market list: a possible customer, not yet a prospect."""
    __tablename__ = 'market_outlets'
    __table_args__ = (UniqueConstraint('company_id', 'source_id', name='uq_market_outlet_source'),
                      Index('ix_market_outlet_city', 'company_id', 'city'),
                      Index('ix_market_outlet_pincode', 'company_id', 'pincode'))
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), index=True)
    source_id: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(250))
    kind: Mapped[str] = mapped_column(String(50), default='')
    cuisines: Mapped[str] = mapped_column(Text, default='')
    diet: Mapped[str] = mapped_column(String(100), default='')
    locality: Mapped[str] = mapped_column(String(150), default='')
    city: Mapped[str] = mapped_column(String(100), default='')
    state: Mapped[str] = mapped_column(String(100), default='')
    pincode: Mapped[str | None] = mapped_column(String(6))
    pincode_source: Mapped[str] = mapped_column(String(10), default='')   # file, address (found in the address text) or nearby (from neighbouring places)
    pincode_confidence: Mapped[int | None] = mapped_column(SmallInteger)   # percent, for pincodes taken from nearby places
    address: Mapped[str] = mapped_column(Text, default='')
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    hours: Mapped[str] = mapped_column(String(300), default='')
    cost_for_two: Mapped[int | None] = mapped_column(Integer)
    price_band: Mapped[int | None] = mapped_column(SmallInteger)
    menu_items: Mapped[str] = mapped_column(Text, default='')
    url: Mapped[str] = mapped_column(String(500), default='')
    phone: Mapped[str] = mapped_column(String(100), default='')     # one or more numbers, comma separated
    email: Mapped[str] = mapped_column(String(200), default='')
    website: Mapped[str] = mapped_column(String(500), default='')   # the place's own site; url is the listing page at the source
    email_status: Mapped[str] = mapped_column(String(20), default='')   # '' not checked, valid, invalid (bad address), no_mail_server (domain takes no mail)
    email_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    manual_edit: Mapped[bool] = mapped_column(Boolean, default=False)   # edited or added by hand: later file uploads leave it alone
    website_status: Mapped[str] = mapped_column(String(20), default='')   # '' not read; found, nothing, robots (site asks not to be read), skipped, failed
    website_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    contacts_from: Mapped[str] = mapped_column(String(40), default='')  # where an email or phone was filled in from, e.g. 'website'
    star_class: Mapped[str] = mapped_column(String(40), default='')     # official classification as published, e.g. '5-Star Deluxe', '4-Star with Alcohol'
    star_rank: Mapped[int] = mapped_column(SmallInteger, default=0)     # 5, 4, 3, 2, 1 for star hotels; 0 for none or other classes (B&B, homestay)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default='true')   # False: deleted on the Places page (archived; places are never deleted)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class PincodeArea(Base):
    """A pincode's delivery area: its boundary, the people living in it and the pincodes that border it.
    Shared reference data, the basis for drawing sales territories as connected groups of pincodes."""
    __tablename__ = 'ref_pincode_areas'
    __table_args__ = (Index('ix_ref_pincode_area_state_district', 'state', 'district'),)
    pincode: Mapped[str] = mapped_column(String(6), primary_key=True)
    offices: Mapped[list] = mapped_column(JSONB, default=list)
    district: Mapped[str] = mapped_column(String(100), default='')
    state: Mapped[str] = mapped_column(String(100), default='')
    population: Mapped[int] = mapped_column(Integer, default=0)
    population_year: Mapped[int] = mapped_column(SmallInteger)
    area_km2: Mapped[float] = mapped_column(Float, default=0)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    neighbours: Mapped[list] = mapped_column(JSONB, default=list)   # pincodes that share a border
    boundary: Mapped[dict] = mapped_column(JSONB)                  # GeoJSON geometry, simplified for maps
    approximate: Mapped[bool] = mapped_column(Boolean, default=False)   # no official boundary: drawn from post office locations
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class MarketTerritory(Base):
    """A sales territory proposed from pincode populations: a contiguous group of pincodes inside one city."""
    __tablename__ = 'market_territories'
    __table_args__ = (UniqueConstraint('company_id', 'code', name='uq_market_territory_code'),
                      Index('ix_market_territory_city', 'company_id', 'city'))
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), index=True)
    city: Mapped[str] = mapped_column(String(100))
    grade: Mapped[str] = mapped_column(String(1))
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    population: Mapped[int] = mapped_column(Integer, default=0)
    outlets: Mapped[int] = mapped_column(Integer, default=0)
    pincode_count: Mapped[int] = mapped_column(Integer, default=0)
    area_km2: Mapped[float] = mapped_column(Float, default=0)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    colour: Mapped[int] = mapped_column(SmallInteger, default=0)   # map colour index; neighbouring territories differ
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MarketTerritoryPincode(Base):
    """Which territory a pincode belongs to. A pincode is in at most one territory per company."""
    __tablename__ = 'market_territory_pincodes'
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), primary_key=True)
    pincode: Mapped[str] = mapped_column(String(6), primary_key=True)
    territory_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('market_territories.id', ondelete='CASCADE'), index=True)


class ContactBlock(Base):
    """Email addresses and phone numbers that must not be contacted: unsubscribes, bounces, complaints, DND (NCPR) numbers and manual blocks.
    Every mailer and calling list is checked against this list before it goes out."""
    __tablename__ = 'market_contact_blocks'
    __table_args__ = (UniqueConstraint('company_id', 'channel', 'value', name='uq_market_contact_block'),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), index=True)
    channel: Mapped[str] = mapped_column(String(10))            # email or phone
    value: Mapped[str] = mapped_column(String(200))             # lower-case email, or the last 10 digits of an Indian number
    reason: Mapped[str] = mapped_column(String(20))             # unsubscribed, bounced, complaint, dnd, manual
    note: Mapped[str] = mapped_column(String(300), default='')
    source: Mapped[str] = mapped_column(String(30), default='') # page, import, unsubscribe link
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
