"""CRM records reference canonical masters; all field records are company scoped."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base, utcnow

class CRMMixin:
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), index=True)
    executive_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'), index=True)
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

class Prospect(CRMMixin, Base):
    __tablename__ = 'crm_prospects'
    location_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('location_selections.id'))
    name: Mapped[str] = mapped_column(String(200))
    classification: Mapped[str] = mapped_column(String(30))
    contact_name: Mapped[str] = mapped_column(String(150), default='')
    phone: Mapped[str] = mapped_column(String(40), default='')
    email: Mapped[str] = mapped_column(String(254), default='')
    address: Mapped[str] = mapped_column(Text, default='')
    territory_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('territories.id'))
    latitude: Mapped[float | None]
    longitude: Mapped[float | None]
    monthly_potential: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=0)
    interest: Mapped[str] = mapped_column(String(20), default='unknown')
    status: Mapped[str] = mapped_column(String(20), default='new')
    notes: Mapped[str] = mapped_column(Text, default='')
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('customers.id'))
    converted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

class TerritoryAllocation(CRMMixin, Base):
    __tablename__ = 'crm_territory_allocations'
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default='true')
    __table_args__ = (UniqueConstraint('company_id', 'territory_id', 'executive_id'),)
    territory_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('territories.id'))
    notes: Mapped[str] = mapped_column(Text, default='')

class CustomerLocation(CRMMixin, Base):
    __tablename__ = 'crm_customer_locations'
    location_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('location_selections.id'))
    __table_args__ = (UniqueConstraint('company_id', 'customer_id'),)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('customers.id'))
    latitude: Mapped[float]
    longitude: Mapped[float]
    notes: Mapped[str] = mapped_column(Text, default='')

class TargetMixin:
    prospect_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('crm_prospects.id'), index=True)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('customers.id'), index=True)

class WorkPlan(TargetMixin, CRMMixin, Base):
    __tablename__ = 'crm_work_plans'
    __table_args__ = (Index('uq_crm_route_sequence', 'company_id', 'executive_id', 'work_date', 'route_sequence', unique=True, postgresql_where=text("status = 'planned'")),)
    title: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30))
    work_date: Mapped[date] = mapped_column(Date, index=True)
    route_sequence: Mapped[int]
    status: Mapped[str] = mapped_column(String(20), default='planned')
    notes: Mapped[str] = mapped_column(Text, default='')

class Attendance(CRMMixin, Base):
    __tablename__ = 'crm_attendance'
    __table_args__ = (UniqueConstraint('company_id', 'executive_id', 'work_date'), Index('uq_crm_open_day', 'company_id', 'executive_id', unique=True, postgresql_where=text('ended_at IS NULL')),)
    work_date: Mapped[date] = mapped_column(Date)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    start_position: Mapped[dict] = mapped_column(JSONB)
    end_position: Mapped[dict | None] = mapped_column(JSONB)

class Visit(TargetMixin, CRMMixin, Base):
    __tablename__ = 'crm_visits'
    planned_location_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('location_selections.id'))
    verification_status: Mapped[str] = mapped_column(String(30),default='gps_verified',server_default='gps_verified')
    __table_args__ = (Index('uq_crm_open_visit', 'company_id', 'executive_id', unique=True, postgresql_where=text('ended_at IS NULL')),)
    attendance_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('crm_attendance.id'))
    work_plan_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('crm_work_plans.id'))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    position: Mapped[dict] = mapped_column(JSONB)
    reference_latitude: Mapped[float | None]
    reference_longitude: Mapped[float | None]
    distance_metres: Mapped[float | None]
    radius_metres: Mapped[int]
    notes: Mapped[str] = mapped_column(Text, default='')
    outcome: Mapped[str] = mapped_column(String(30), default='in_progress')
    next_action: Mapped[str] = mapped_column(String(300), default='')
    follow_up_date: Mapped[date | None] = mapped_column(Date)

class Opportunity(TargetMixin, CRMMixin, Base):
    __tablename__ = 'crm_opportunities'
    title: Mapped[str] = mapped_column(String(200))
    visit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('crm_visits.id'))
    stage: Mapped[str] = mapped_column(String(30), default='qualified')
    expected_value: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=0)
    probability: Mapped[int] = mapped_column(default=50)
    expected_close_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str] = mapped_column(Text, default='')

class Sample(TargetMixin, CRMMixin, Base):
    __tablename__ = 'crm_samples'
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('products.id'))
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    sample_cost: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    visit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('crm_visits.id'))
    outcome: Mapped[str] = mapped_column(String(30), default='pending')
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('crm_opportunities.id'))
    notes: Mapped[str] = mapped_column(Text, default='')

class Expense(CRMMixin, Base):
    __tablename__ = 'crm_expenses'
    expense_date: Mapped[date] = mapped_column(Date)
    category: Mapped[str] = mapped_column(String(30))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    decision_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    decision_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str] = mapped_column(Text, default='')

class SalesTarget(CRMMixin, Base):
    __tablename__ = 'crm_targets'
    territory_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('territories.id'))
    scope: Mapped[str] = mapped_column(String(20))
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    sales_target: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=0)
    collection_target: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=0)
    new_account_target: Mapped[int] = mapped_column(default=0)
    visit_target: Mapped[int] = mapped_column(default=0)

class CRMPolicy(Base):
    __tablename__ = 'crm_policies'
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), primary_key=True)
    radius_metres: Mapped[int] = mapped_column(default=150)
    maximum_accuracy_metres: Mapped[int] = mapped_column(default=75)
    maximum_position_age_seconds: Mapped[int] = mapped_column(default=120)
    version: Mapped[int] = mapped_column(default=1)

class CommandReceipt(Base):
    __tablename__ = 'crm_command_receipts'
    __table_args__ = (UniqueConstraint('company_id', 'executive_id', 'command_id'),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'))
    executive_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    command_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    fingerprint: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict] = mapped_column(JSONB)

class ExpenseAttachment(Base):
    __tablename__ = 'crm_expense_attachments'
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'))
    expense_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('crm_expenses.id'), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(100))
    storage_key: Mapped[str] = mapped_column(String(100))
    size: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

