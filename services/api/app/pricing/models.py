"""Company pricing configuration referencing canonical Step 2 masters."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base, utcnow


class PricingMixin:
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class PriceListItem(PricingMixin, Base):
    __tablename__ = 'price_list_items'
    __table_args__ = (CheckConstraint('unit_price >= 0', name='ck_list_price_nonnegative'),)
    price_list_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('price_lists.id'), index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('products.id'), index=True)
    uom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('uoms.id'))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4))


class CustomerPrice(PricingMixin, Base):
    __tablename__ = 'customer_product_prices'
    __table_args__ = (CheckConstraint('unit_price >= 0', name='ck_customer_price_nonnegative'),)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('customers.id'), index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('products.id'), index=True)
    uom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('uoms.id'))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4))


class CategoryDiscount(PricingMixin, Base):
    __tablename__ = 'customer_category_discounts'
    __table_args__ = (CheckConstraint('discount_percent >= 0 AND discount_percent <= 100', name='ck_category_discount_range'),)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('customers.id'), index=True)
    category_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('product_categories.id'), index=True)
    discount_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4))


class QuantitySlab(PricingMixin, Base):
    __tablename__ = 'quantity_price_slabs'
    __table_args__ = (
        CheckConstraint('min_quantity > 0 AND (max_quantity IS NULL OR max_quantity >= min_quantity)', name='ck_slab_quantity_range'),
        CheckConstraint('discount_percent >= 0 AND discount_percent <= 100', name='ck_slab_discount_range'),
        CheckConstraint("(adjustment_type = 'discount' AND unit_price IS NULL) OR (adjustment_type = 'price' AND unit_price >= 0 AND discount_percent = 0)", name='ck_slab_adjustment'),
    )
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('products.id'), index=True)
    uom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('uoms.id'))
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('customers.id'), nullable=True, index=True)
    price_list_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('price_lists.id'), nullable=True, index=True)
    min_quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    max_quantity: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    adjustment_type: Mapped[str] = mapped_column(String(20), default='discount')
    discount_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=0)
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)


class Promotion(PricingMixin, Base):
    __tablename__ = 'price_promotions'
    __table_args__ = (
        CheckConstraint('(product_id IS NULL) <> (category_id IS NULL)', name='ck_promotion_target'),
        CheckConstraint('discount_percent >= 0 AND discount_percent <= 100', name='ck_promotion_discount_range'),
    )
    name: Mapped[str] = mapped_column(String(200))
    product_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('products.id'), nullable=True, index=True)
    category_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('product_categories.id'), nullable=True, index=True)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('customers.id'), nullable=True, index=True)
    discount_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4))
    priority: Mapped[int] = mapped_column(Integer, default=0)


class CommercialPolicy(Base):
    __tablename__ = 'commercial_policies'
    __table_args__ = (
        CheckConstraint('minimum_margin >= 0 AND minimum_margin <= 100', name='ck_policy_margin'),
        CheckConstraint('maximum_salesperson_discount >= 0 AND maximum_salesperson_discount <= 100', name='ck_policy_sales_discount'),
        CheckConstraint('approval_threshold >= 0 AND approval_threshold <= 100', name='ck_policy_approval_threshold'),
        CheckConstraint('quote_validity_days >= 1 AND quote_validity_days <= 365', name='ck_policy_quote_days'),
        CheckConstraint('minimum_order >= 0 AND (free_delivery_threshold IS NULL OR free_delivery_threshold >= 0)', name='ck_policy_order_thresholds'),
    )
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), primary_key=True)
    default_price_list_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('price_lists.id'), nullable=True)
    ecommerce_price_list_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('price_lists.id'), nullable=True)
    minimum_margin: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=0)
    maximum_salesperson_discount: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=0)
    approval_threshold: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=100)
    quote_validity_days: Mapped[int] = mapped_column(Integer, default=7)
    minimum_order: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=0)
    free_delivery_threshold: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
