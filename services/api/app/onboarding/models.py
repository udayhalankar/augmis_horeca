"""Private supplier intake, compliance evidence and reviewed canonical enrollment."""
import uuid
from datetime import date, datetime
from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base, utcnow
from app.sales.models import Owned

class Settings(Base):
    __tablename__ = 'supplier_registration_settings'
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), primary_key=True)
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    title: Mapped[str] = mapped_column(String(200))
    validity_days: Mapped[int] = mapped_column(Integer, default=365)
    alert_days: Mapped[int] = mapped_column(Integer, default=30)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (CheckConstraint('validity_days BETWEEN 1 AND 1095 AND alert_days BETWEEN 1 AND 180', name='ck_supplier_registration_days'),)

class Application(Owned, Base):
    __tablename__ = 'supplier_applications'
    code: Mapped[str] = mapped_column(String(60))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('suppliers.id'), index=True)
    status: Mapped[str] = mapped_column(String(30), default='draft')
    version: Mapped[int] = mapped_column(Integer, default=1)
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    bank_encrypted: Mapped[str] = mapped_column(Text, default='')
    bank_last4: Mapped[str] = mapped_column(String(4), default='')
    procurement_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    finance_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    valid_until: Mapped[date | None] = mapped_column(Date)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (UniqueConstraint('company_id','code'), CheckConstraint("status IN ('draft','submitted','changes_requested','procurement_reviewed','finance_validated','approved','active','rejected')", name='ck_supplier_application_status'),)

class Document(Owned, Base):
    __tablename__ = 'supplier_compliance_documents'
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('supplier_applications.id'), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(80))
    sha256: Mapped[str] = mapped_column(String(64))
    expires_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default='pending')
    version: Mapped[int] = mapped_column(Integer, default=1)
    verified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    review_note: Mapped[str] = mapped_column(Text, default='')
    __table_args__ = (CheckConstraint("status IN ('pending','verified','rejected','superseded')", name='ck_supplier_compliance_status'),)

class Enrollment(Owned, Base):
    __tablename__ = 'supplier_enrollments'
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('suppliers.id'), unique=True)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('supplier_applications.id'))
    valid_until: Mapped[date] = mapped_column(Date)

class Event(Owned, Base):
    __tablename__ = 'supplier_onboarding_events'
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('supplier_applications.id'), index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    action: Mapped[str] = mapped_column(String(60))
    note: Mapped[str] = mapped_column(Text, default='')
    data: Mapped[dict] = mapped_column(JSONB, default=dict)

class RateBucket(Base):
    __tablename__ = 'supplier_registration_rate_buckets'
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), primary_key=True)
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    window: Mapped[int] = mapped_column(Integer, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)
