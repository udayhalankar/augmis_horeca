"""Canonical company-owned master records. Other modules reference these IDs."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from app.db.models import Base, utcnow


class MasterMixin:
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), index=True)
    code: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default='')
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    @declared_attr.directive
    def __table_args__(cls):
        return (UniqueConstraint('company_id', 'code', name=f'uq_{cls.__tablename__}_company_code'),)


class Uom(MasterMixin, Base):
    __tablename__ = 'uoms'
    decimal_places: Mapped[int] = mapped_column(Integer, default=0)


class TaxCode(MasterMixin, Base):
    __tablename__ = 'tax_codes'
    gst_rate: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=0)
    hsn_sac: Mapped[str] = mapped_column(String(20), default='')


class PaymentTerm(MasterMixin, Base):
    __tablename__ = 'payment_terms'
    days: Mapped[int] = mapped_column(Integer, default=0)


class Territory(MasterMixin, Base):
    __tablename__ = 'territories'
    region: Mapped[str] = mapped_column(String(100), default='')


class CustomerType(MasterMixin, Base):
    __tablename__ = 'customer_types'


class SupplierCategory(MasterMixin, Base):
    __tablename__ = 'supplier_categories'


class ProductCategory(MasterMixin, Base):
    __tablename__ = 'product_categories'
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('product_categories.id'), nullable=True)


class PriceList(MasterMixin, Base):
    __tablename__ = 'price_lists'
    currency: Mapped[str] = mapped_column(String(3), default='INR')
    price_type: Mapped[str] = mapped_column(String(20), default='standard')


class Warehouse(MasterMixin, Base):
    __tablename__ = 'warehouses'
    address: Mapped[dict] = mapped_column(JSONB, default=dict)
    contact_name: Mapped[str] = mapped_column(String(150), default='')
    phone: Mapped[str] = mapped_column(String(40), default='')


class Zone(MasterMixin, Base):
    __tablename__ = 'warehouse_zones'
    warehouse_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('warehouses.id'))
    area_type: Mapped[str] = mapped_column(String(20), default='storage')


class Rack(MasterMixin, Base):
    __tablename__ = 'warehouse_racks'
    zone_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('warehouse_zones.id'))


class Bin(MasterMixin, Base):
    __tablename__ = 'warehouse_bins'
    warehouse_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('warehouses.id'))
    zone_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('warehouse_zones.id'), nullable=True)
    rack_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('warehouse_racks.id'), nullable=True)
    area_type: Mapped[str] = mapped_column(String(20), default='storage')


class Transporter(MasterMixin, Base):
    __tablename__ = 'transporters'
    gstin: Mapped[str] = mapped_column(String(15), default='')
    contact_name: Mapped[str] = mapped_column(String(150), default='')
    phone: Mapped[str] = mapped_column(String(40), default='')
    email: Mapped[str] = mapped_column(String(254), default='')
    address: Mapped[dict] = mapped_column(JSONB, default=dict)


class Driver(MasterMixin, Base):
    __tablename__ = 'drivers'
    phone: Mapped[str] = mapped_column(String(40), default='')
    license_number: Mapped[str] = mapped_column(String(80), default='')
    license_expiry: Mapped[date | None] = mapped_column(Date, nullable=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'), nullable=True)
    transporter_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('transporters.id'), nullable=True)


class Vehicle(MasterMixin, Base):
    __tablename__ = 'vehicles'
    registration_number: Mapped[str] = mapped_column(String(40))
    vehicle_type: Mapped[str] = mapped_column(String(60), default='')
    capacity_kg: Mapped[Decimal] = mapped_column(Numeric(16, 4), default=0)
    driver_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('drivers.id'), nullable=True)
    transporter_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('transporters.id'), nullable=True)


class Product(MasterMixin, Base):
    __tablename__ = 'products'
    category_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('product_categories.id'), nullable=True)
    subcategory_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('product_categories.id'), nullable=True)
    uom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('uoms.id'))
    purchase_uom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('uoms.id'))
    sales_uom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('uoms.id'))
    conversion_factor: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=1)
    sales_conversion_factor: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=1)
    hsn_sac: Mapped[str] = mapped_column(String(20), default='')
    tax_code_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('tax_codes.id'), nullable=True)
    gst_rate: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=0)
    standard_cost: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=0)
    standard_selling_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=0)
    minimum_margin: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=0)
    reorder_level: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=0)
    safety_stock: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=0)
    publish_to_ecommerce: Mapped[bool] = mapped_column(Boolean, default=False)


class Customer(MasterMixin, Base):
    __tablename__ = 'customers'
    legal_name: Mapped[str] = mapped_column(String(200), default='')
    customer_type_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('customer_types.id'), nullable=True)
    gstin: Mapped[str] = mapped_column(String(15), default='')
    billing_address: Mapped[dict] = mapped_column(JSONB, default=dict)
    territory_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('territories.id'), nullable=True)
    sales_executive_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'), nullable=True)
    customer_class: Mapped[str] = mapped_column(String(1), default='C')
    credit_limit: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=0)
    payment_term_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('payment_terms.id'), nullable=True)
    price_list_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('price_lists.id'), nullable=True)
    tax_status: Mapped[str] = mapped_column(String(20), default='unregistered')
    status: Mapped[str] = mapped_column(String(20), default='active')
    delivery_addresses: Mapped[list['CustomerAddress']] = relationship(lazy='selectin')
    contacts: Mapped[list['CustomerContact']] = relationship(lazy='selectin')


class CustomerAddress(Base):
    __tablename__ = 'customer_addresses'
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('customers.id'), index=True)
    label: Mapped[str] = mapped_column(String(100))
    address: Mapped[dict] = mapped_column(JSONB)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class CustomerContact(Base):
    __tablename__ = 'customer_contacts'
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('customers.id'), index=True)
    name: Mapped[str] = mapped_column(String(150))
    designation: Mapped[str] = mapped_column(String(100), default='')
    phone: Mapped[str] = mapped_column(String(40), default='')
    email: Mapped[str] = mapped_column(String(254), default='')
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Supplier(MasterMixin, Base):
    __tablename__ = 'suppliers'
    legal_name: Mapped[str] = mapped_column(String(200), default='')
    gstin: Mapped[str] = mapped_column(String(15), default='')
    pan: Mapped[str] = mapped_column(String(10), default='')
    address: Mapped[dict] = mapped_column(JSONB, default=dict)
    contact_name: Mapped[str] = mapped_column(String(150), default='')
    phone: Mapped[str] = mapped_column(String(40), default='')
    email: Mapped[str] = mapped_column(String(254), default='')
    payment_term_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('payment_terms.id'), nullable=True)
    lead_time_days: Mapped[int] = mapped_column(Integer, default=0)
    bank_name: Mapped[str] = mapped_column(String(150), default='')
    account_holder: Mapped[str] = mapped_column(String(150), default='')
    bank_account_encrypted: Mapped[str] = mapped_column(Text, default='')
    bank_account_last4: Mapped[str] = mapped_column(String(4), default='')
    ifsc: Mapped[str] = mapped_column(String(20), default='')
    onboarding_status: Mapped[str] = mapped_column(String(30), default='draft')
    status: Mapped[str] = mapped_column(String(20), default='pending')
    supplied_categories: Mapped[list[SupplierCategory]] = relationship(secondary='supplier_category_links', lazy='selectin')


class SupplierCategoryLink(Base):
    __tablename__ = 'supplier_category_links'
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('suppliers.id'), primary_key=True)
    category_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('supplier_categories.id'), primary_key=True)


class ProductAttachment(Base):
    __tablename__ = 'product_attachments'
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('companies.id'), index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('products.id'), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(80))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
