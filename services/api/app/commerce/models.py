import uuid
from datetime import datetime
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base, utcnow
from app.sales.models import Owned

class Store(Base):
    __tablename__ = 'commerce_stores'
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), primary_key=True)
    fulfilment: Mapped[dict] = mapped_column(JSONB,default=dict,server_default='{}')
    config: Mapped[dict] = mapped_column(JSONB,default=dict,server_default='{}')
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    introduction: Mapped[str] = mapped_column(Text, default='Foodservice supplies for your business.')
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)

class CustomerAccess(Owned, Base):
    __tablename__ = 'commerce_customer_access'
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'), unique=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('customers.id'), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)

class ProductMedia(Owned, Base):
    __tablename__ = 'commerce_product_media'
    attachment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('product_attachments.id'), unique=True)
    is_published: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    version: Mapped[int] = mapped_column(Integer, default=1)

class Cart(Owned, Base):
    __tablename__ = 'commerce_carts'
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'), unique=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('customers.id'), index=True)
    lines: Mapped[list] = mapped_column(JSONB, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

class PackagingEnquiry(Owned, Base):
    __tablename__ = 'commerce_packaging_enquiries'
    __table_args__ = (CheckConstraint('quantity > 0',name='ck_packaging_quantity'),CheckConstraint("status IN ('draft','submitted','in_review','quoted','closed')",name='ck_packaging_status'))
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('customers.id'), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'), index=True)
    product_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('products.id'))
    title: Mapped[str] = mapped_column(String(200))
    branding_requirements: Mapped[str] = mapped_column(Text)
    quantity: Mapped[object] = mapped_column(Numeric(18,4))
    unit: Mapped[str] = mapped_column(String(40))
    needed_by: Mapped[str | None] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default='draft')
    quotation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('sales_quotations.id'))
    response: Mapped[str] = mapped_column(Text, default='')
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

class EnquiryAttachment(Owned, Base):
    __tablename__ = 'commerce_enquiry_attachments'
    enquiry_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('commerce_packaging_enquiries.id'), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(80))
    sha256: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint('enquiry_id','sha256'),)
