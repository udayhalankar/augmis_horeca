"""Supplier finder: searches you start, the supplier leads they produce (every fact with its source page), and opt-outs."""
import uuid
from datetime import datetime
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base, utcnow
from app.sales.models import Owned


class Search(Owned, Base):
    __tablename__ = 'supplier_finder_searches'
    __table_args__ = (CheckConstraint("status IN ('queued','running','completed','failed','cancelled')", name='ck_supplier_search_status'),
                      CheckConstraint('max_leads BETWEEN 1 AND 50', name='ck_supplier_search_size'))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    categories: Mapped[list] = mapped_column(JSONB, default=list)   # what we want to buy, e.g. ["paper cups", "bagasse containers"]
    area: Mapped[str] = mapped_column(String(160))                    # city / state / region
    state_code: Mapped[str] = mapped_column(String(2), default='')     # GST state code for the area, when known
    keywords: Mapped[str] = mapped_column(String(300), default='')
    max_leads: Mapped[int] = mapped_column(Integer, default=15)
    status: Mapped[str] = mapped_column(String(12), default='queued')
    stop_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    candidates: Mapped[int] = mapped_column(Integer, default=0)
    leads_created: Mapped[int] = mapped_column(Integer, default=0)
    duplicates: Mapped[int] = mapped_column(Integer, default=0)
    sites_checked: Mapped[int] = mapped_column(Integer, default=0)
    web_searches: Mapped[int] = mapped_column(Integer, default=0)
    ai_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    ai_output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    log: Mapped[list] = mapped_column(JSONB, default=list)
    message: Mapped[str] = mapped_column(String(500), default='')


class Lead(Owned, Base):
    __tablename__ = 'supplier_leads'
    __table_args__ = (CheckConstraint("status IN ('new','approved','invited','registered','rejected','duplicate','opted_out')", name='ck_supplier_lead_status'),
                      Index('uq_supplier_lead_domain', 'company_id', 'domain', unique=True, postgresql_where=text("domain <> ''")),
                      Index('uq_supplier_lead_invite_token', 'invite_token', unique=True, postgresql_where=text("invite_token <> ''")))
    search_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('supplier_finder_searches.id'), index=True)
    company_name: Mapped[str] = mapped_column(String(200))
    website: Mapped[str] = mapped_column(String(300), default='')
    domain: Mapped[str] = mapped_column(String(200), default='')
    city: Mapped[str] = mapped_column(String(120), default='')
    state: Mapped[str] = mapped_column(String(80), default='')
    summary: Mapped[str] = mapped_column(Text, default='')
    supplies: Mapped[list] = mapped_column(JSONB, default=list)
    business_type: Mapped[str] = mapped_column(String(40), default='')
    fit: Mapped[int] = mapped_column(Integer, default=0)            # 0-100, AI judgement of fit with the search
    score: Mapped[int] = mapped_column(Integer, default=0)          # 0-100, evidence-based score (see service.score)
    reasons: Mapped[list] = mapped_column(JSONB, default=list)
    gstins: Mapped[list] = mapped_column(JSONB, default=list)
    fssai: Mapped[list] = mapped_column(JSONB, default=list)
    certifications: Mapped[list] = mapped_column(JSONB, default=list)
    emails: Mapped[list] = mapped_column(JSONB, default=list)
    phones: Mapped[list] = mapped_column(JSONB, default=list)
    sources: Mapped[list] = mapped_column(JSONB, default=list)        # where the company was found (search results)
    pages_checked: Mapped[list] = mapped_column(JSONB, default=list)  # pages of its own site that were read
    contact_persons: Mapped[list] = mapped_column(JSONB, default=list)  # [{name, designation, source}] as published on the site
    address: Mapped[str] = mapped_column(String(500), default='')
    pincode: Mapped[str] = mapped_column(String(6), default='')
    year_established: Mapped[str] = mapped_column(String(10), default='')
    products: Mapped[list] = mapped_column(JSONB, default=list)       # [{name, category, specs, url}] listed on the supplier's site
    status: Mapped[str] = mapped_column(String(12), default='new')
    duplicate_supplier_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('suppliers.id'))
    invite_email: Mapped[str] = mapped_column(String(254), default='')
    invite_token: Mapped[str] = mapped_column(String(64), default='')
    invite_channel: Mapped[str] = mapped_column(String(10), default='')   # email (sent by the system) or manual (sent by a person)
    invited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    followed_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))   # the one reminder, if sent
    registered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))    # opened the registration from the invitation
    application_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('supplier_applications.id'))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str] = mapped_column(String(500), default='')
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class OptOut(Owned, Base):
    """Never invite this e-mail address (or anyone at this domain) again."""
    __tablename__ = 'supplier_finder_optouts'
    __table_args__ = (UniqueConstraint('company_id', 'email', 'domain', name='uq_supplier_optout'),)
    email: Mapped[str] = mapped_column(String(254), default='')
    domain: Mapped[str] = mapped_column(String(200), default='')
    reason: Mapped[str] = mapped_column(String(300), default='')
    source: Mapped[str] = mapped_column(String(10), default='link')   # link (the supplier clicked opt-out) or manual
