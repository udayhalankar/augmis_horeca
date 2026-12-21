from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator, field_validator

Money = Annotated[Decimal, Field(ge=0, le=999999999999, max_digits=18, decimal_places=4)]
Quantity = Money
Rate = Annotated[Decimal, Field(ge=0, le=100, max_digits=7, decimal_places=4)]
Factor = Annotated[Decimal, Field(gt=0, le=999999999999, max_digits=18, decimal_places=6)]


def ref(resource, title=None, default=None):
    return Field(default=default, title=title, json_schema_extra={'reference': resource, **({'label': title} if title else {})})


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

    @field_validator('*', mode='before')
    @classmethod
    def uppercase_identifiers(cls, value, info):
        if info.field_name in ('gstin', 'pan', 'ifsc', 'currency', 'registration_number', 'prefix') and isinstance(value, str):
            return value.upper()
        return value


class Address(Input):
    location_id: UUID | None = Field(default=None, json_schema_extra={'location_picker': True}, description='Confirmed planning pin; manual fallback remains unverified.')
    line1: str = Field(default='', max_length=200)
    line2: str = Field(default='', max_length=200)
    city: str = Field(default='', max_length=100)
    state: str = Field(default='', max_length=100)
    postal_code: str = Field(default='', max_length=20)
    country: str = Field(default='India', max_length=100)


class MasterInput(Input):
    code: str = Field(default='', max_length=60, pattern=r'^[A-Za-z0-9_.\-/]*$', description='Leave blank to allocate a code.')
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default='', max_length=5000)
    is_active: bool = True
    version: int | None = Field(default=None, ge=1, description='Required when updating; stale edits return 409.')


class UomInput(MasterInput):
    decimal_places: int = Field(default=0, ge=0, le=6)


class TaxCodeInput(MasterInput):
    gst_rate: Rate = Decimal(0)
    hsn_sac: str = Field(default='', max_length=20)


class PaymentTermInput(MasterInput):
    days: int = Field(default=0, ge=0, le=3650)


class TerritoryInput(MasterInput):
    region: str = Field(default='', max_length=100)


class CategoryInput(MasterInput):
    parent_id: UUID | None = ref('product-categories', 'Parent category')


class PriceListInput(MasterInput):
    currency: str = Field(default='INR', pattern=r'^[A-Z]{3}$')
    price_type: Literal['standard', 'wholesale', 'key_account', 'ecommerce'] = 'standard'


class OperatingWindow(Input):
    timezone: str = Field(default='',max_length=80,description='Blank uses company timezone.')
    shift_start: str = Field(default='00:00',pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$')
    shift_end: str = Field(default='00:00',pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$',description='Equal start/end means 24 hours; an end before start crosses midnight.')
    cutoff: str = Field(default='00:00',pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$')
    @model_validator(mode='after')
    def zone(self):
        from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
        if self.timezone:
            try:ZoneInfo(self.timezone)
            except ZoneInfoNotFoundError:raise ValueError('Choose an IANA timezone such as Asia/Kolkata.')
        return self

StorageMeasure = Annotated[Decimal,Field(gt=0,le=999999999999,max_digits=24,decimal_places=9)]

class StorageProfile(Input):
    weight_kg: StorageMeasure | None = Field(default=None,description='Weight per canonical base unit.')
    volume_m3: StorageMeasure | None = Field(default=None,description='Occupied volume per canonical base unit.')
    carton_positions: StorageMeasure | None = None
    pallet_positions: StorageMeasure | None = None
    segregation: str = Field(default='',max_length=80)

class StorageConfiguration(Input):
    layout_configured: bool = Field(default=False,description='Enable explicitly measured 2D grid placement; otherwise the map is an automatic schematic.')
    x: int = Field(default=0,ge=0,le=10000)
    y: int = Field(default=0,ge=0,le=10000)
    width: int = Field(default=1,ge=1,le=100)
    height: int = Field(default=1,ge=1,le=100)
    capacity_basis: Literal['unknown','weight_kg','volume_m3','carton_positions','pallet_positions'] = 'unknown'
    capacity: Factor | None = None
    mixed_sku: bool = True
    segregation: str = Field(default='',max_length=80)
    blocked: bool = False
    overflow_bin_id: UUID | None = ref('bins')
    @model_validator(mode='after')
    def configured(self):
        if self.capacity_basis!='unknown' and self.capacity is None:raise ValueError('Configure a positive capacity for the selected measure.')
        return self

class WarehouseInput(MasterInput):
    operating_window: OperatingWindow = Field(default_factory=OperatingWindow)
    replenishment_enabled: bool = Field(default=False,description="Apply explicitly enabled product replenishment defaults at this site. Item/warehouse overrides are configured separately.")
    address: Address = Field(default_factory=Address)
    contact_name: str = Field(default='', max_length=150)
    phone: str = Field(default='', max_length=40)


Area = Literal['storage', 'receiving', 'dispatch', 'returns', 'hold', 'damage']


class ZoneInput(MasterInput):
    warehouse_id: UUID = ref('warehouses', default=...)
    area_type: Area = 'storage'


class RackInput(MasterInput):
    zone_id: UUID = ref('zones', default=...)


class BinInput(MasterInput):
    storage: StorageConfiguration = Field(default_factory=StorageConfiguration)
    warehouse_id: UUID = ref('warehouses', default=...)
    zone_id: UUID | None = ref('zones')
    rack_id: UUID | None = ref('racks')
    area_type: Area = 'storage'


class TransporterInput(MasterInput):
    address: Address = Field(default_factory=Address)
    contact_name: str = Field(default='',max_length=150)
    phone: str = Field(default='',max_length=40)
    gstin: str = Field(default='', max_length=15, pattern=r'^([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9])?$')
    email: EmailStr | Literal[''] = ''


class DriverInput(MasterInput):
    phone: str = Field(default='', max_length=40)
    license_number: str = Field(default='', max_length=80)
    license_expiry: date | None = None
    user_id: UUID | None = ref('users')
    transporter_id: UUID | None = ref('transporters')


class VehicleInput(MasterInput):
    registration_number: str = Field(min_length=1, max_length=40)
    vehicle_type: str = Field(default='', max_length=60)
    capacity_kg: Quantity = Decimal(0)
    driver_id: UUID | None = ref('drivers')
    transporter_id: UUID | None = ref('transporters')


class ReplenishmentInput(MasterInput):
    auto_replenish: bool = False
    target_stock: Quantity = Field(default=Decimal(0),description='Order-up-to target in base UOM; must exceed reorder level and safety stock when enabled.')
    purchase_pack: Factor = Field(default=Decimal(1),description='Round purchases upward to this multiple of the purchase UOM.')
    minimum_purchase: Factor = Field(default=Decimal(1),description='Minimum order quantity in purchase UOM.')
    lead_time_days: int = Field(default=0,ge=0,le=3650)
    buyer_id: UUID | None = ref('users')
    preferred_supplier_id: UUID | None = ref('suppliers')
    supplier_required: bool = False


class WarehouseReplenishmentInput(ReplenishmentInput):
    product_id: UUID = ref('products',default=...)
    warehouse_id: UUID = ref('warehouses',default=...)
    reorder_level: Quantity = Decimal(0)
    safety_stock: Quantity = Decimal(0)


class CommercePolicy(Input):
    out_of_stock: Literal['inherit','hide','show_unavailable','allow_backorder'] = 'inherit'
    backorder_lead_days: int | None = Field(default=None,ge=1,le=730,description='Estimate only; does not guarantee inbound or dispatch.')

class ProductInput(ReplenishmentInput):
    commerce_policy: CommercePolicy = Field(default_factory=CommercePolicy)
    storage_profile: StorageProfile = Field(default_factory=StorageProfile)
    item_type: Literal['stock_goods','non_stock_goods','service'] = 'stock_goods'
    in_catalogue: bool = True
    catalogue_status: Literal['draft','approved','blocked'] = 'approved'
    procurement_eligible: bool = True
    sales_eligible: bool = True
    family_id: UUID | None = ref('product-families')
    variant_description: str = Field(default='',max_length=500)
    category_id: UUID | None = ref('product-categories')
    subcategory_id: UUID | None = ref('product-categories')
    uom_id: UUID = ref('uoms', 'Base UOM', ...)
    purchase_uom_id: UUID = ref('uoms', 'Purchase UOM', ...)
    sales_uom_id: UUID = ref('uoms', 'Sales UOM', ...)
    conversion_factor: Factor = Field(default=Decimal(1), description='Base units per purchase unit')
    sales_conversion_factor: Factor = Field(default=Decimal(1), description='Base units per sales unit')
    brand: str = Field(default='', max_length=100, description='Brand or make, for example the manufacturer name.')
    hsn_sac: str = Field(default='', max_length=20)
    tax_code_id: UUID | None = ref('tax-codes')
    gst_rate: Rate = Decimal(0)
    standard_cost: Money = Field(default=Decimal(0), description='Tax-exclusive standard cost per base UOM.')
    standard_selling_price: Money = Field(default=Decimal(0), description='Tax-exclusive standard selling price per base UOM. Price list items use their explicitly selected UOM.')
    minimum_margin: Rate = Decimal(0)
    reorder_level: Quantity = Decimal(0)
    safety_stock: Quantity = Decimal(0)
    publish_to_ecommerce: bool = False

    @model_validator(mode='after')
    def conversions(self):
        if self.publish_to_ecommerce and (not self.in_catalogue or self.catalogue_status!='approved' or not self.sales_eligible or self.item_type!='stock_goods'):
            raise ValueError('Publish only approved, sellable stock catalogue items. Service selling requires a separate availability workflow.')
        if self.auto_replenish and self.item_type!='stock_goods':
            raise ValueError('Only stock goods use physical replenishment. Services use acceptance and contract coverage.')
        if self.purchase_uom_id == self.uom_id and self.conversion_factor != 1:
            raise ValueError('Purchase conversion must be 1 when purchase UOM equals base UOM.')
        if self.sales_uom_id == self.uom_id and self.sales_conversion_factor != 1:
            raise ValueError('Sales conversion must be 1 when sales UOM equals base UOM.')
        if self.purchase_uom_id == self.sales_uom_id and self.conversion_factor != self.sales_conversion_factor:
            raise ValueError('Use the same conversion for the same purchase and sales UOM.')
        if self.subcategory_id and not self.category_id:
            raise ValueError('Select a category before selecting a subcategory.')
        return self


class DeliveryAddress(Input):
    id: UUID | None = None
    label: str = Field(min_length=1, max_length=100)
    address: Address = Field(default_factory=Address)
    is_primary: bool = False
    is_active: bool = True


class Contact(Input):
    id: UUID | None = None
    name: str = Field(min_length=1, max_length=150)
    designation: str = Field(default='', max_length=100)
    phone: str = Field(default='', max_length=40)
    email: EmailStr | Literal[''] = ''
    is_primary: bool = False
    is_active: bool = True


class CustomerInput(MasterInput):
    legal_name: str = Field(min_length=1, max_length=200)
    customer_type_id: UUID | None = ref('customer-types')
    gstin: str = Field(default='', max_length=15, pattern=r'^([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9])?$')
    billing_address: Address = Field(default_factory=Address)
    delivery_addresses: list[DeliveryAddress] = Field(default_factory=list, max_length=50)
    contacts: list[Contact] = Field(default_factory=list, max_length=50)
    territory_id: UUID | None = ref('territories')
    sales_executive_id: UUID | None = ref('users')
    customer_class: Literal['A', 'B', 'C', 'D'] = 'C'
    credit_limit: Money = Decimal(0)
    payment_term_id: UUID | None = ref('payment-terms')
    price_list_id: UUID | None = ref('price-lists')
    tax_status: Literal['registered', 'unregistered', 'composition', 'exempt', 'export'] = 'unregistered'
    status: Literal['active', 'blocked'] = 'active'

    @model_validator(mode='after')
    def details(self):
        if self.tax_status in ('registered', 'composition') and not self.gstin:
            raise ValueError('GSTIN is required for a registered or composition customer.')
        for items in (self.delivery_addresses, self.contacts):
            ids = [i.id for i in items if i.id]
            if len(ids) != len(set(ids)) or sum(i.is_primary and i.is_active for i in items) > 1:
                raise ValueError('Use unique child IDs and at most one active primary address/contact.')
        return self


class SupplierInput(MasterInput):
    legal_name: str = Field(min_length=1, max_length=200)
    gstin: str = Field(default='', max_length=15, pattern=r'^([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9])?$')
    pan: str = Field(default='', pattern=r'^([A-Z]{5}[0-9]{4}[A-Z])?$')
    address: Address = Field(default_factory=Address)
    contact_name: str = Field(default='', max_length=150)
    phone: str = Field(default='', max_length=40)
    email: EmailStr | Literal[''] = ''
    supplied_category_ids: list[UUID] = Field(default_factory=list, max_length=100, json_schema_extra={'reference': 'supplier-categories', 'multiple': True})
    payment_term_id: UUID | None = ref('payment-terms')
    lead_time_days: int = Field(default=0, ge=0, le=3650)
    bank_name: str = Field(default='', max_length=150, json_schema_extra={'bank': True})
    account_holder: str = Field(default='', max_length=150, json_schema_extra={'bank': True})
    bank_account: str | None = Field(default=None, max_length=64, pattern=r'^[A-Za-z0-9 -]*$', description='Blank on edit preserves the account. Use Clear account to remove it.', json_schema_extra={'bank': True})
    clear_bank_account: bool = Field(default=False, json_schema_extra={'bank': True})
    ifsc: str = Field(default='', max_length=20, json_schema_extra={'bank': True})
    onboarding_status: Literal['draft', 'documents_pending', 'under_review', 'completed'] = 'draft'
    status: Literal['pending', 'approved', 'blocked'] = 'pending'


T = TypeVar('T', bound=MasterInput)


class Record(BaseModel, Generic[T]):
    id: UUID
    values: T
    created_at: datetime
    updated_at: datetime
    bank_account_masked: str | None = None


class Page(BaseModel, Generic[T]):
    items: list[Record[T]]
    total: int
    page: int
    page_size: int


class ServiceCoverageInput(MasterInput):
    product_id: UUID = ref('products',default=...)
    warehouse_id: UUID = ref('warehouses',default=...)
    quantity: Factor = Field(default=Decimal(1),description='Service/contract units in the canonical base UOM; never physical stock.')
    trigger_basis: Literal['expiry','entitlement','calendar'] = 'expiry'
    covered_until: date | None = None
    first_due_on: date | None = None
    cycle_days: int = Field(default=30,ge=1,le=3650)
    remaining_entitlement: Quantity | None = None
    minimum_entitlement: Quantity = Decimal(0)
    lead_time_days: int = Field(default=0,ge=0,le=3650)
    auto_renew: bool = False
    buyer_id: UUID | None = ref('users')
    preferred_supplier_id: UUID | None = ref('suppliers')
    contract_reference: str = Field(min_length=3,max_length=160)
    budget_reference: str = Field(min_length=1,max_length=160)
    purpose: str = Field(min_length=5,max_length=3000)
    service_scope: str = Field(min_length=5,max_length=3000)

    @model_validator(mode='after')
    def required_trigger(self):
        if self.auto_renew:
            field={'expiry':'covered_until','calendar':'first_due_on','entitlement':'remaining_entitlement'}[self.trigger_basis]
            if getattr(self,field) is None:raise ValueError('Configure '+field.replace('_',' ')+' for this service coverage trigger.')
        return self
