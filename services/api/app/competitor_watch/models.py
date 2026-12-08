"""Competitor watch: the sites we monitor, each polite crawl, what we saw (facts and prices only) and new-product suggestions."""
import uuid
from datetime import datetime
from decimal import Decimal
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base, utcnow
from app.sales.models import Owned


class Site(Owned, Base):
    __tablename__ = 'competitor_sites'
    __table_args__ = (UniqueConstraint('company_id', 'base_url', name='uq_competitor_site_url'),
                      CheckConstraint("schedule IN ('manual','daily','weekly','monthly')", name='ck_competitor_site_schedule'),
                      CheckConstraint('max_pages BETWEEN 1 AND 500', name='ck_competitor_site_pages'),
                      CheckConstraint('delay_seconds BETWEEN 5 AND 300', name='ck_competitor_site_delay'),
                      CheckConstraint("mode IN ('html','browser','manual')", name='ck_competitor_site_mode'))
    name: Mapped[str] = mapped_column(String(120))
    base_url: Mapped[str] = mapped_column(String(300))
    seed_urls: Mapped[list] = mapped_column(JSONB, default=list)          # category pages or sitemaps to start from
    include_patterns: Mapped[list] = mapped_column(JSONB, default=list)   # URL path fragments that mark product pages, e.g. "/product/"
    max_pages: Mapped[int] = mapped_column(Integer, default=40)
    delay_seconds: Mapped[int] = mapped_column(Integer, default=10)
    schedule: Mapped[str] = mapped_column(String(10), default='weekly')
    mode: Mapped[str] = mapped_column(String(10), default='html')   # html: read pages as delivered; browser: run their JavaScript first; manual: never visit
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    terms_confirmed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    terms_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str] = mapped_column(Text, default='')
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)


class Run(Owned, Base):
    __tablename__ = 'competitor_runs'
    __table_args__ = (CheckConstraint("status IN ('queued','running','completed','blocked','failed','cancelled')", name='ck_competitor_run_status'),)
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('competitor_sites.id'), index=True)
    status: Mapped[str] = mapped_column(String(12), default='queued')
    trigger: Mapped[str] = mapped_column(String(12), default='schedule')
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pages_fetched: Mapped[int] = mapped_column(Integer, default=0)
    pages_disallowed: Mapped[int] = mapped_column(Integer, default=0)
    products_seen: Mapped[int] = mapped_column(Integer, default=0)
    price_changes: Mapped[int] = mapped_column(Integer, default=0)
    suggestions: Mapped[int] = mapped_column(Integer, default=0)
    pictures: Mapped[int] = mapped_column(Integer, default=0)
    stop_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    ai_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    ai_output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    log: Mapped[list] = mapped_column(JSONB, default=list)   # [{url, outcome}] - an audit trail of every request
    message: Mapped[str] = mapped_column(String(500), default='')


class Listing(Owned, Base):
    """One competitor product page. Facts only - never their description text or photos."""
    __tablename__ = 'competitor_listings'
    __table_args__ = (UniqueConstraint('site_id', 'url', name='uq_competitor_listing_url'),)
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('competitor_sites.id'), index=True)
    url: Mapped[str] = mapped_column(String(600))
    name: Mapped[str] = mapped_column(String(300))
    brand: Mapped[str] = mapped_column(String(120), default='')
    category: Mapped[str] = mapped_column(String(160), default='')
    pack_size: Mapped[str] = mapped_column(String(120), default='')
    specs: Mapped[list] = mapped_column(JSONB, default=list)
    currency: Mapped[str] = mapped_column(String(3), default='INR')
    price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    previous_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    price_unit: Mapped[str] = mapped_column(String(60), default='')
    availability: Mapped[str] = mapped_column(String(30), default='unknown')
    source: Mapped[str] = mapped_column(String(12), default='structured')   # structured (schema.org on the page), ai, ai-list (read from a listing page) or manual
    matched_product_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('products.id'), index=True)
    match_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    price_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Observation(Owned, Base):
    __tablename__ = 'competitor_observations'
    listing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('competitor_listings.id'), index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('competitor_runs.id'))   # empty for prices entered by hand
    price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    availability: Mapped[str] = mapped_column(String(30), default='unknown')


class Suggestion(Owned, Base):
    """A new-product draft in our own words, waiting for a person to open it in the product editor and approve it."""
    __tablename__ = 'competitor_suggestions'
    __table_args__ = (UniqueConstraint('listing_id', name='uq_competitor_suggestion_listing'),
                      CheckConstraint("status IN ('pending','approved','dismissed')", name='ck_competitor_suggestion_status'))
    listing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('competitor_listings.id'))
    status: Mapped[str] = mapped_column(String(10), default='pending')
    draft: Mapped[dict] = mapped_column(JSONB, default=dict)
    product_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('products.id'))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str] = mapped_column(String(300), default='')
