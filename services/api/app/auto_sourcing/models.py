"""Auto-sourcing: storefront shortfalls sourced through policy-approved reverse auctions."""
import uuid
from datetime import datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base
from app.sales.models import Owned


class Policy(Owned, Base):
    """One standing policy per company. A manager approves it once; auctions created
    under an approved, enabled policy are recorded as approved by that manager."""
    __tablename__ = 'auto_sourcing_policies'
    __table_args__ = (UniqueConstraint('company_id'), CheckConstraint(
        "status IN ('draft','pending_approval','approved','rejected','suspended')", name='ck_auto_sourcing_policy_status'))
    status: Mapped[str] = mapped_column(String(20), default='draft')
    enabled: Mapped[bool] = mapped_column(default=False)
    version: Mapped[int] = mapped_column(default=1)
    settings: Mapped[dict] = mapped_column(JSONB, default=dict)
    buyer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    edited_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approval_note: Mapped[str] = mapped_column(Text, default='', server_default='')

    @property
    def code(self):
        """Reference shown in the approval inbox."""
        return f'AUTO-SOURCING-POLICY v{self.version}'


class Batch(Owned, Base):
    """Short lines of one category for one receiving warehouse, sourced by one auction."""
    __tablename__ = 'auto_sourcing_batches'
    __table_args__ = (CheckConstraint(
        "status IN ('sourcing','scheduled','rescheduled','escalated','closed','failed')", name='ck_auto_sourcing_batch_status'),)
    policy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('auto_sourcing_policies.id'), index=True)
    policy_version: Mapped[int]
    warehouse_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('warehouses.id'), index=True)
    category_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('product_categories.id'), index=True)
    requisition_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('procurement_documents.id'))
    auction_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('sourcing_auctions.id'), index=True)
    status: Mapped[str] = mapped_column(String(20), default='sourcing', index=True)
    reschedules: Mapped[int] = mapped_column(default=0)
    slot_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    total_start: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=0)
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    version: Mapped[int] = mapped_column(default=1)


class Line(Owned, Base):
    """One storefront order line's unmet quantity. Unique per order line: never sourced twice."""
    __tablename__ = 'auto_sourcing_lines'
    __table_args__ = (UniqueConstraint('order_line_id'), CheckConstraint('base_quantity > 0', name='ck_auto_sourcing_line_quantity'))
    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('auto_sourcing_batches.id'), index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sales_orders.id'), index=True)
    order_line_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sales_order_lines.id'))
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('products.id'), index=True)
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('procurement_requirements.id'))
    base_quantity: Mapped[Decimal] = mapped_column(Numeric(30, 6))
    customer_unit_price: Mapped[Decimal] = mapped_column(Numeric(30, 6))
    start_unit_price: Mapped[Decimal] = mapped_column(Numeric(30, 6))
