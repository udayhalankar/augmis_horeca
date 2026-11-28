"""Canonical quotation revisions, demand orders, credit positions and repeat cycles."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, Boolean, Date, DateTime, ForeignKey, Index, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base, utcnow

class Owned:
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class Document(Owned):
    code: Mapped[str] = mapped_column(String(60))
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('customers.id'), index=True)
    executive_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'), index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('crm_opportunities.id'))
    version: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(30), default='draft', index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

class Quotation(Document, Base):
    __tablename__ = 'sales_quotations'
    __table_args__ = (UniqueConstraint('company_id', 'code'), CheckConstraint("status IN ('draft','pending_approval','approved','rejected','converted','cancelled')", name='ck_quotation_status'))
    current_revision: Mapped[int] = mapped_column(default=1)

class QuotationRevision(Owned, Base):
    __tablename__ = 'sales_quotation_revisions'
    __table_args__ = (UniqueConstraint('quotation_id', 'revision_number'),)
    quotation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sales_quotations.id'), index=True)
    revision_number: Mapped[int]
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    input_data: Mapped[dict] = mapped_column(JSONB)
    snapshot: Mapped[dict] = mapped_column(JSONB)
    fingerprint: Mapped[str] = mapped_column(String(64))
    valid_until: Mapped[date] = mapped_column(Date)
    revision_note: Mapped[str] = mapped_column(Text, default='')

class DemandLine:
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('products.id'), index=True)
    uom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('uoms.id'))
    base_uom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('uoms.id'))
    line_number: Mapped[int]
    quantity: Mapped[Decimal] = mapped_column(Numeric(30, 6))
    base_quantity: Mapped[Decimal] = mapped_column(Numeric(30, 6))
    snapshot: Mapped[dict] = mapped_column(JSONB)

class QuotationLine(DemandLine, Owned, Base):
    __tablename__ = 'sales_quotation_lines'
    __table_args__ = (UniqueConstraint('revision_id', 'line_number'), CheckConstraint('quantity > 0 AND base_quantity > 0', name='ck_quotation_line_quantity'))
    revision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sales_quotation_revisions.id'), index=True)

class SalesOrder(Document, Base):
    __tablename__ = 'sales_orders'
    fulfilment: Mapped[dict] = mapped_column(JSONB,default=dict,server_default='{}')
    __table_args__ = (UniqueConstraint('company_id', 'code'), UniqueConstraint('quotation_id'),
        CheckConstraint("status IN ('draft','confirmed','credit_approved','allocated','picking','packed','dispatched','delivered','closed','cancelled')", name='ck_order_status'),
        CheckConstraint('total_amount >= 0', name='ck_order_amount'),
        Index('uq_sales_external_reference', 'company_id', 'source', 'source_reference', unique=True,
              postgresql_where=text("source_reference <> ''")),)
    quotation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('sales_quotations.id'))
    quote_revision_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('sales_quotation_revisions.id'))
    repeat_of_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('sales_orders.id'))
    source: Mapped[str] = mapped_column(String(20))
    source_reference: Mapped[str] = mapped_column(String(120), default='')
    input_data: Mapped[dict] = mapped_column(JSONB)
    snapshot: Mapped[dict] = mapped_column(JSONB)
    fingerprint: Mapped[str] = mapped_column(String(64))
    currency: Mapped[str] = mapped_column(String(3))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(28, 4))
    commercial_status: Mapped[str] = mapped_column(String(30), default='not_submitted')
    credit_status: Mapped[str] = mapped_column(String(30), default='not_checked')
    credit_snapshot: Mapped[dict | None] = mapped_column(JSONB)
    credit_override_hash: Mapped[str | None] = mapped_column(String(64))
    credit_override_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

class OrderLine(DemandLine, Owned, Base):
    __tablename__ = 'sales_order_lines'
    __table_args__ = (UniqueConstraint('order_id', 'line_number'), CheckConstraint('quantity > 0 AND base_quantity > 0', name='ck_order_line_quantity'))
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sales_orders.id'), index=True)

class SalesEvent(Owned, Base):
    __tablename__ = 'sales_document_events'
    __table_args__ = (CheckConstraint('(quotation_id IS NULL) <> (order_id IS NULL)', name='ck_sales_event_document'),)
    quotation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('sales_quotations.id'), index=True)
    order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('sales_orders.id'), index=True)
    revision_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('sales_quotation_revisions.id'))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    action: Mapped[str] = mapped_column(String(50))
    note: Mapped[str] = mapped_column(Text, default='')
    evidence_reference: Mapped[str] = mapped_column(String(200), default='')
    details: Mapped[dict] = mapped_column(JSONB, default=dict)

class CreditPosition(Owned, Base):
    __tablename__ = 'sales_credit_positions'
    __table_args__ = (UniqueConstraint('company_id', 'customer_id'), CheckConstraint('outstanding >= 0 AND overdue >= 0 AND overdue <= outstanding', name='ck_credit_position_amounts'))
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('customers.id'), index=True)
    as_of_date: Mapped[date] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(3))
    outstanding: Mapped[Decimal] = mapped_column(Numeric(28, 4))
    overdue: Mapped[Decimal] = mapped_column(Numeric(28, 4))
    source_reference: Mapped[str] = mapped_column(String(200))
    notes: Mapped[str] = mapped_column(Text, default='')
    verified_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    version: Mapped[int] = mapped_column(default=1)

class CreditCoverage(Owned, Base):
    __tablename__ = 'sales_credit_coverage'
    __table_args__ = (UniqueConstraint('order_id'), CheckConstraint('accounted_amount >= 0', name='ck_credit_coverage_amount'))
    position_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sales_credit_positions.id'), index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sales_orders.id'))
    accounted_amount: Mapped[Decimal] = mapped_column(Numeric(28, 4))
    source_reference: Mapped[str] = mapped_column(String(200))

class RepeatProfile(Owned, Base):
    __tablename__ = 'sales_repeat_profiles'
    __table_args__ = (UniqueConstraint('company_id', 'customer_id', 'product_id'),)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('customers.id'), index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('products.id'), index=True)
    cycle_days: Mapped[int | None]
    reminder_days_before: Mapped[int] = mapped_column(default=2)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(default=1)

    last_delivery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_delivery_order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('sales_orders.id'))

class RepeatReminder(Owned, Base):
    __tablename__ = 'sales_repeat_reminders'
    __table_args__ = (UniqueConstraint('profile_id', 'source_order_id'),)
    profile_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sales_repeat_profiles.id'), index=True)
    source_order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sales_orders.id'))
    fulfilled_order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('sales_orders.id'))
    executive_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'), index=True)
    work_plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('crm_work_plans.id'))
    expected_reorder_date: Mapped[date] = mapped_column(Date)
    reminder_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default='pending')
    note: Mapped[str] = mapped_column(Text, default='')
    version: Mapped[int] = mapped_column(default=1)

class SalesCommandReceipt(Owned, Base):
    __tablename__ = 'sales_command_receipts'
    __table_args__ = (UniqueConstraint('company_id', 'actor_id', 'command_id'),)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    command_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    fingerprint: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict] = mapped_column(JSONB)

