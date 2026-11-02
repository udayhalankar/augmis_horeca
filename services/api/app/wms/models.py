"""Stock is changed only through ledger-backed WMS commands, in base UOM."""
import uuid
from datetime import datetime
from decimal import Decimal
from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Identity, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base, utcnow
from app.sales.models import Owned


class Balance(Owned, Base):
    __tablename__ = 'inventory_balances'
    __table_args__ = (UniqueConstraint('company_id', 'product_id', 'bin_id', 'bucket'),
        CheckConstraint('quantity >= 0 AND reserved >= 0 AND reserved <= quantity', name='ck_inventory_balance_nonnegative'),
        CheckConstraint("bucket IN ('available','receiving','accepted','hold','damage','rejected','picked','transit')", name='ck_inventory_bucket'),
        CheckConstraint("bucket = 'available' OR reserved = 0", name='ck_inventory_reserve_bucket'))
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('products.id'), index=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('warehouses.id'), index=True)
    bin_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('warehouse_bins.id'), index=True)
    uom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('uoms.id'))
    bucket: Mapped[str] = mapped_column(String(20))
    quantity: Mapped[Decimal] = mapped_column(Numeric(30, 6), default=0)
    reserved: Mapped[Decimal] = mapped_column(Numeric(30, 6), default=0)
    version: Mapped[int] = mapped_column(default=1)


class Operation(Owned, Base):
    __tablename__ = 'inventory_operations'
    __table_args__ = (UniqueConstraint('company_id', 'code'), UniqueConstraint('company_id', 'business_key'))
    code: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(30), index=True)
    status: Mapped[str] = mapped_column(String(30), index=True)
    version: Mapped[int] = mapped_column(default=1)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    business_key: Mapped[str | None] = mapped_column(String(64))
    reference: Mapped[str] = mapped_column(String(160), default='')
    note: Mapped[str] = mapped_column(Text, default='')
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Ledger(Owned, Base):
    __tablename__ = 'inventory_ledger'
    __table_args__ = (CheckConstraint('quantity_in >= 0 AND quantity_out >= 0 AND NOT (quantity_in > 0 AND quantity_out > 0)', name='ck_inventory_ledger_legs'),)
    entry_number: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    operation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('inventory_operations.id'), index=True)
    document_reference: Mapped[str] = mapped_column(String(160))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('products.id'), index=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('warehouses.id'), index=True)
    bin_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('warehouse_bins.id'), index=True)
    uom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('uoms.id'))
    bucket: Mapped[str] = mapped_column(String(20))
    quantity_in: Mapped[Decimal] = mapped_column(Numeric(30, 6))
    quantity_out: Mapped[Decimal] = mapped_column(Numeric(30, 6))
    reserved_delta: Mapped[Decimal] = mapped_column(Numeric(30, 6), default=0)
    balance_after: Mapped[Decimal] = mapped_column(Numeric(30, 6))
    reserved_after: Mapped[Decimal] = mapped_column(Numeric(30, 6))


class Reservation(Owned, Base):
    __tablename__ = 'inventory_reservations'
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sales_orders.id'), index=True)
    order_line_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sales_order_lines.id'), index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('products.id'))
    bin_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('warehouse_bins.id'))
    quantity: Mapped[Decimal] = mapped_column(Numeric(30, 6))
    status: Mapped[str] = mapped_column(String(20), default='reserved')
    picker_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    staging_bin_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('warehouse_bins.id'))
    picked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint('quantity > 0', name='ck_inventory_reservation_positive'),
        CheckConstraint("status IN ('reserved','picked','dispatched','released')", name='ck_inventory_reservation_status'))
