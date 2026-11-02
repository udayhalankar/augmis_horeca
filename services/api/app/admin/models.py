import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import Base, utcnow


class DocumentSequence(Base):
    __tablename__ = 'document_sequences'
    __table_args__ = (UniqueConstraint('company_id', 'document_type', name='uq_sequence_company_type'),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), index=True)
    document_type: Mapped[str] = mapped_column(String(40))
    prefix: Mapped[str] = mapped_column(String(30))
    padding: Mapped[int] = mapped_column(Integer, default=5)
    next_value: Mapped[int] = mapped_column(Integer, default=1)
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class FinancialYear(Base):
    __tablename__ = 'financial_years'
    __table_args__ = (UniqueConstraint('company_id', 'name', name='uq_financial_year_company_name'),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), index=True)
    name: Mapped[str] = mapped_column(String(60))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    is_closed: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CompanySettings(Base):
    __tablename__ = 'company_settings'
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), primary_key=True)
    legal_name: Mapped[str] = mapped_column(String(200), default='')
    gstin: Mapped[str] = mapped_column(String(15), default='')
    pan: Mapped[str] = mapped_column(String(10), default='')
    address: Mapped[dict] = mapped_column(JSONB, default=dict)
    phone: Mapped[str] = mapped_column(String(40), default='')
    email: Mapped[str] = mapped_column(String(254), default='')
    currency: Mapped[str] = mapped_column(String(3), default='INR')
    timezone: Mapped[str] = mapped_column(String(60), default='Asia/Kolkata')
    gst_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    state_code: Mapped[str] = mapped_column(String(10), default='')
    tax_rounding_places: Mapped[int] = mapped_column(Integer, default=2)
    current_financial_year_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('financial_years.id'), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
