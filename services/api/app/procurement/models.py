"""Canonical procurement demand, shared with the next procurement milestone."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base, utcnow
from app.sales.models import Owned


class Requirement(Owned, Base):
    __tablename__ = 'procurement_requirements'
    __table_args__ = (UniqueConstraint('company_id', 'source_key'), CheckConstraint('quantity >= 0', name='ck_requirement_quantity'))
    product_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('products.id'), index=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('warehouses.id'), index=True)
    uom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('uoms.id'))
    order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('sales_orders.id'), index=True)
    source_key: Mapped[str] = mapped_column(String(160))
    data: Mapped[dict] = mapped_column(JSONB,default=dict,server_default='{}')
    reason: Mapped[str] = mapped_column(String(30))
    quantity: Mapped[Decimal] = mapped_column(Numeric(30, 6))
    status: Mapped[str] = mapped_column(String(20), default='open')
    version: Mapped[int] = mapped_column(default=1)
    code: Mapped[str | None] = mapped_column(String(60))
    needed_on: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str] = mapped_column(Text, default='', server_default='')
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))


class Document(Owned, Base):
    __tablename__ = 'procurement_documents'
    __table_args__ = (UniqueConstraint('company_id','code'),
        CheckConstraint("kind IN ('requisition','rfq','quotation','award','po','asn','invoice','payment')",name='ck_procurement_kind'),
        CheckConstraint('total_amount >= 0',name='ck_procurement_document_total'),
        Index('uq_procurement_supplier_quote','company_id','parent_id','supplier_id',unique=True,postgresql_where=text("kind = 'quotation'")),
        Index('uq_procurement_supplier_invoice','company_id','supplier_id','external_key',unique=True,postgresql_where=text("kind = 'invoice'")),
        Index('uq_procurement_auction_po','company_id','external_key',unique=True,postgresql_where=text("kind = 'po' AND external_key LIKE 'auction-award:%'")),
        Index('uq_procurement_payment_evidence','company_id','external_key',unique=True,postgresql_where=text("kind = 'payment' AND status <> 'rejected'")))
    code: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(20),index=True)
    status: Mapped[str] = mapped_column(String(30),index=True)
    version: Mapped[int] = mapped_column(default=1)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('procurement_documents.id'),index=True)
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('suppliers.id'),index=True)
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('warehouses.id'),index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    external_key: Mapped[str | None] = mapped_column(String(200))
    reference: Mapped[str] = mapped_column(String(160),default='')
    note: Mapped[str] = mapped_column(Text,default='')
    currency: Mapped[str] = mapped_column(String(3))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(28,4),default=0)
    due_on: Mapped[date | None] = mapped_column(Date)
    data: Mapped[dict] = mapped_column(JSONB,default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=utcnow,onupdate=utcnow)


class Line(Owned, Base):
    __tablename__ = 'procurement_lines'
    __table_args__ = (UniqueConstraint('document_id','product_id'),CheckConstraint('quantity > 0 AND base_quantity > 0 AND factor > 0',name='ck_procurement_line_quantity'))
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('procurement_documents.id'),index=True)
    source_line_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('procurement_lines.id'),index=True)
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('procurement_requirements.id'),index=True)
    product_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('products.id'),index=True)
    uom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('uoms.id'))
    base_uom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('uoms.id'))
    quantity: Mapped[Decimal] = mapped_column(Numeric(30,6))
    base_quantity: Mapped[Decimal] = mapped_column(Numeric(30,6))
    factor: Mapped[Decimal] = mapped_column(Numeric(18,6))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(24,6),default=0)
    discount_percent: Mapped[Decimal] = mapped_column(Numeric(7,4),default=0)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(7,4),default=0)
    net_amount: Mapped[Decimal] = mapped_column(Numeric(28,4),default=0)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(28,4),default=0)
    data: Mapped[dict] = mapped_column(JSONB,default=dict)


class Invitation(Owned, Base):
    __tablename__ = 'procurement_invitations'
    __table_args__ = (UniqueConstraint('rfq_id','supplier_id'),)
    rfq_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('procurement_documents.id'),index=True)
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('suppliers.id'),index=True)
    published_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    viewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SupplierAccess(Owned, Base):
    __tablename__ = 'procurement_supplier_access'
    __table_args__ = (UniqueConstraint('user_id'),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('suppliers.id'),index=True)
    is_active: Mapped[bool] = mapped_column(Boolean,default=True)
    version: Mapped[int] = mapped_column(default=1)


class ReceiptLine(Owned, Base):
    __tablename__ = 'procurement_receipt_lines'
    __table_args__ = (UniqueConstraint('grn_id','po_line_id'),
        CheckConstraint('received >= 0 AND damaged >= 0 AND accepted >= 0 AND rejected >= 0 AND hold >= 0 AND putaway >= 0',name='ck_procurement_receipt_nonnegative'),
        CheckConstraint('damaged + accepted + rejected + hold <= received AND putaway <= accepted',name='ck_procurement_receipt_disposition'))
    grn_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('inventory_operations.id'),index=True)
    po_line_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('procurement_lines.id'),index=True)
    asn_line_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('procurement_lines.id'),index=True)
    bin_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('warehouse_bins.id'))
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('products.id'))
    expected: Mapped[Decimal] = mapped_column(Numeric(30,6))
    received: Mapped[Decimal] = mapped_column(Numeric(30,6))
    damaged: Mapped[Decimal] = mapped_column(Numeric(30,6),default=0)
    accepted: Mapped[Decimal] = mapped_column(Numeric(30,6),default=0)
    rejected: Mapped[Decimal] = mapped_column(Numeric(30,6),default=0)
    hold: Mapped[Decimal] = mapped_column(Numeric(30,6),default=0)
    putaway: Mapped[Decimal] = mapped_column(Numeric(30,6),default=0)
    version: Mapped[int] = mapped_column(default=1)


class Event(Owned, Base):
    __tablename__ = 'procurement_events'
    document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('procurement_documents.id'),index=True)
    receipt_line_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('procurement_receipt_lines.id'),index=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    action: Mapped[str] = mapped_column(String(60))
    note: Mapped[str] = mapped_column(Text,default='')
    data: Mapped[dict] = mapped_column(JSONB,default=dict)


class ReplenishmentEvaluation(Owned, Base):
    __tablename__ = 'replenishment_evaluations'
    __table_args__ = (UniqueConstraint('company_id','product_id','warehouse_id'),)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('products.id'))
    warehouse_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('warehouses.id'))
    state: Mapped[str] = mapped_column(String(30))
    reason: Mapped[str] = mapped_column(Text,default='')
    evidence: Mapped[dict] = mapped_column(JSONB,default=dict)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=utcnow)


class NonStockAcceptance(Owned, Base):
    __tablename__ = 'procurement_nonstock_acceptances'
    po_line_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('procurement_lines.id'))
    quantity: Mapped[Decimal] = mapped_column(Numeric(30,6))
    accepted_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    evidence: Mapped[str] = mapped_column(Text)
    accepted_on: Mapped[date] = mapped_column(Date)


class SourceAgreement(Owned,Base):
    __tablename__='procurement_source_agreements'
    name:Mapped[str]=mapped_column(String(200))
    supplier_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('suppliers.id'))
    product_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('products.id'))
    warehouse_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('warehouses.id'))
    created_by:Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    version:Mapped[int]=mapped_column(default=1)
    status:Mapped[str]=mapped_column(String(30),default='pending_approval')
    config:Mapped[dict]=mapped_column(JSONB)
