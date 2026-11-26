import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint, Text, Index, text, CheckConstraint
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


class OrgUnit(Base):
    __tablename__='organisation_units'
    __table_args__=(UniqueConstraint('company_id','code'),CheckConstraint('parent_id IS NULL OR parent_id <> id',name='ck_org_unit_parent'))
    id: Mapped[uuid.UUID]=mapped_column(UUID(as_uuid=True),primary_key=True,default=uuid.uuid4)
    company_id: Mapped[uuid.UUID]=mapped_column(ForeignKey('companies.id'),index=True)
    parent_id: Mapped[uuid.UUID|None]=mapped_column(ForeignKey('organisation_units.id'),nullable=True)
    code: Mapped[str]=mapped_column(String(40))
    name: Mapped[str]=mapped_column(String(150))
    category: Mapped[str]=mapped_column(String(30))
    description: Mapped[str]=mapped_column(Text,default='')
    is_active: Mapped[bool]=mapped_column(Boolean,default=True)
    version: Mapped[int]=mapped_column(Integer,default=1)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)


class OrgPosition(Base):
    __tablename__='organisation_positions'
    __table_args__=(UniqueConstraint('company_id','code'),Index('uq_org_unit_head','unit_id',unique=True,postgresql_where=text("position_type = 'Head' AND is_active")))
    id: Mapped[uuid.UUID]=mapped_column(UUID(as_uuid=True),primary_key=True,default=uuid.uuid4)
    company_id: Mapped[uuid.UUID]=mapped_column(ForeignKey('companies.id'),index=True)
    unit_id: Mapped[uuid.UUID]=mapped_column(ForeignKey('organisation_units.id'),index=True)
    code: Mapped[str]=mapped_column(String(40))
    name: Mapped[str]=mapped_column(String(150))
    position_type: Mapped[str]=mapped_column(String(30))
    description: Mapped[str]=mapped_column(Text,default='')
    is_active: Mapped[bool]=mapped_column(Boolean,default=True)
    version: Mapped[int]=mapped_column(Integer,default=1)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)


class OrgAssignment(Base):
    __tablename__='organisation_assignments'
    __table_args__=(CheckConstraint('end_date IS NULL OR end_date >= start_date',name='ck_org_assignment_dates'),)
    id: Mapped[uuid.UUID]=mapped_column(UUID(as_uuid=True),primary_key=True,default=uuid.uuid4)
    company_id: Mapped[uuid.UUID]=mapped_column(ForeignKey('companies.id'),index=True)
    position_id: Mapped[uuid.UUID]=mapped_column(ForeignKey('organisation_positions.id'),index=True)
    user_id: Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    start_date: Mapped[date]=mapped_column(Date)
    end_date: Mapped[date|None]=mapped_column(Date,nullable=True)
    notes: Mapped[str]=mapped_column(Text,default='')
    is_cancelled: Mapped[bool]=mapped_column(Boolean,default=False)
    cancellation_reason: Mapped[str]=mapped_column(Text,default='')
    version: Mapped[int]=mapped_column(Integer,default=1)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)


class OrgCommand(Base):
    __tablename__='organisation_commands'
    __table_args__=(UniqueConstraint('company_id','actor_id','command_id'),)
    id: Mapped[uuid.UUID]=mapped_column(UUID(as_uuid=True),primary_key=True,default=uuid.uuid4)
    company_id: Mapped[uuid.UUID]=mapped_column(ForeignKey('companies.id'),index=True)
    actor_id: Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    command_id: Mapped[uuid.UUID]=mapped_column(UUID(as_uuid=True))
    fingerprint: Mapped[str]=mapped_column(String(64))
    result: Mapped[dict]=mapped_column(JSONB)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)
