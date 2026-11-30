"""Customer-created reverse auctions (marketplace). The customer buys directly from the winning supplier;
the platform only earns fees, so nothing here creates requisitions or purchase orders."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base
from app.sales.models import Owned

REQUEST_STATUSES = ('awaiting_fee', 'published', 'cancelled')
PAYMENT_STATUSES = ('created', 'paid', 'failed', 'cancelled', 'held', 'refunded', 'released', 'forfeited')


class Request(Owned, Base):
    __tablename__ = 'marketplace_requests'
    __table_args__ = (UniqueConstraint('company_id', 'code'),
        CheckConstraint("status IN ('awaiting_fee','published','cancelled')", name='ck_marketplace_request_status'),
        CheckConstraint('quantity > 0', name='ck_marketplace_request_quantity'), CheckConstraint('budget > 0', name='ck_marketplace_request_budget'),
        CheckConstraint('closes_at > opens_at', name='ck_marketplace_request_window'))
    code: Mapped[str] = mapped_column(String(60))
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('customers.id'), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'), index=True)
    status: Mapped[str] = mapped_column(String(20), default='awaiting_fee', index=True)
    category_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('product_categories.id'), index=True)
    category_path: Mapped[list] = mapped_column(JSONB, default=list)
    product_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('products.id'))
    item: Mapped[dict] = mapped_column(JSONB, default=dict)          # name, dimensions, material, colour, finish, specifications
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    uom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('uoms.id'))
    delivery_address: Mapped[dict] = mapped_column(JSONB, default=dict)
    delivery_area: Mapped[str] = mapped_column(String(200), default='')
    required_on: Mapped[date] = mapped_column(Date)
    budget: Mapped[Decimal] = mapped_column(Numeric(18, 2))          # auction starting price: the most a supplier may bid
    step_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4))
    floor_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4))
    opens_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closes_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=1)


class Payment(Owned, Base):
    __tablename__ = 'marketplace_payments'
    __table_args__ = (CheckConstraint("kind IN ('customer_fee','supplier_deposit')", name='ck_marketplace_payment_kind'),
        CheckConstraint("status IN ('created','paid','failed','cancelled','held','refunded','released','forfeited')", name='ck_marketplace_payment_status'),
        CheckConstraint("provider IN ('simulator','razorpay')", name='ck_marketplace_payment_provider'),
        CheckConstraint('amount > 0', name='ck_marketplace_payment_amount'))
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('marketplace_requests.id'), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    payer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'), index=True)
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('suppliers.id'))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    gst_included: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=0)
    status: Mapped[str] = mapped_column(String(20), default='created', index=True)
    provider: Mapped[str] = mapped_column(String(20), default='simulator')
    provider_order_id: Mapped[str] = mapped_column(String(80), default='')
    provider_payment_id: Mapped[str] = mapped_column(String(80), default='')
    refunded_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=0)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=1)


class File(Owned, Base):
    __tablename__ = 'marketplace_files'
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('marketplace_requests.id'), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(80))
    size_bytes: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(80))
    sha256: Mapped[str] = mapped_column(String(64))
