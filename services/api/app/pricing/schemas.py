from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, Field, model_validator
from app.masters.schemas import Input, Money, Quantity, Rate, ref

PositiveQuantity = Annotated[Decimal, Field(gt=0, le=999999999, max_digits=18, decimal_places=4)]
Channel = Literal['crm', 'sales', 'ecommerce']


class DatedInput(Input):
    is_active: bool = True
    effective_from: date | None = Field(default=None, description='Inclusive; blank means no starting limit.')
    effective_to: date | None = Field(default=None, description='Inclusive; blank means no ending limit.')
    version: int | None = Field(default=None, ge=1)

    @model_validator(mode='after')
    def dates(self):
        if self.effective_from and self.effective_to and self.effective_from > self.effective_to:
            raise ValueError('Effective-to must be on or after effective-from.')
        return self


class PriceItemInput(DatedInput):
    price_list_id: UUID = ref('price-lists', default=...)
    product_id: UUID = ref('products', default=...)
    uom_id: UUID = ref('uoms', 'Price UOM', ...)
    unit_price: Money = Field(description='Tax-exclusive price per selected UOM.')


class CustomerPriceInput(DatedInput):
    customer_id: UUID = ref('customers', default=...)
    product_id: UUID = ref('products', default=...)
    uom_id: UUID = ref('uoms', 'Price UOM', ...)
    unit_price: Money = Field(description='Negotiated tax-exclusive price per selected UOM. Replaces category discount.')


class CategoryDiscountInput(DatedInput):
    customer_id: UUID = ref('customers', default=...)
    category_id: UUID = ref('product-categories', default=...)
    discount_percent: Rate


class SlabInput(DatedInput):
    product_id: UUID = ref('products', default=...)
    uom_id: UUID = ref('uoms', 'Slab UOM', ...)
    customer_id: UUID | None = ref('customers')
    price_list_id: UUID | None = ref('price-lists')
    min_quantity: PositiveQuantity
    max_quantity: PositiveQuantity | None = Field(default=None, description='Inclusive upper bound. Blank means no upper limit.')
    adjustment_type: Literal['discount', 'price'] = 'discount'
    discount_percent: Rate = Decimal(0)
    unit_price: Money | None = Field(default=None, description='Only for price adjustments; tax-exclusive per slab UOM.')

    @model_validator(mode='after')
    def range_and_adjustment(self):
        if self.max_quantity is not None and self.max_quantity < self.min_quantity:
            raise ValueError('Maximum quantity must be at least the minimum.')
        if self.adjustment_type == 'price' and (self.unit_price is None or self.discount_percent != 0):
            raise ValueError('Price slabs need a unit price and zero discount percentage.')
        if self.adjustment_type == 'discount' and self.unit_price is not None:
            raise ValueError('Discount slabs use a percentage; leave unit price blank.')
        return self


class PromotionInput(DatedInput):
    name: str = Field(min_length=1, max_length=200)
    product_id: UUID | None = ref('products')
    category_id: UUID | None = ref('product-categories')
    customer_id: UUID | None = ref('customers')
    discount_percent: Rate
    priority: int = Field(default=0, ge=0, le=1000, description='Highest priority wins; ties use the greatest discount. Promotions do not stack.')
    effective_from: date
    effective_to: date

    @model_validator(mode='after')
    def target(self):
        if bool(self.product_id) == bool(self.category_id):
            raise ValueError('Select exactly one product or category for a promotion.')
        return self


class PolicyInput(Input):
    default_price_list_id: UUID | None = ref('price-lists', 'Default HORECA price list')
    ecommerce_price_list_id: UUID | None = ref('price-lists', 'Default e-commerce price list')
    minimum_margin: Rate = Decimal(0)
    maximum_salesperson_discount: Rate = Decimal(0)
    approval_threshold: Rate = Field(default=Decimal(100), description='Total cumulative discount % above this value requires approval.')
    quote_validity_days: int = Field(default=7, ge=1, le=365)
    minimum_order: Money = Field(default=Decimal(0), description='Minimum basket subtotal before tax and delivery.')
    free_delivery_threshold: Money | None = Field(default=None, description='Basket subtotal before tax. Blank leaves delivery eligibility unconfigured.')
    version: int = Field(ge=1)


class LineInput(Input):
    product_id: UUID = ref('products', default=...)
    quantity: PositiveQuantity = Decimal(1)
    uom_id: UUID | None = ref('uoms', 'Order UOM')
    salesperson_discount: Rate = Decimal(0)


class PricingContextInput(Input):
    customer_id: UUID = ref('customers', default=...)
    channel: Channel = 'sales'
    price_list_id: UUID | None = ref('price-lists', 'Price list override')
    pricing_date: date | None = Field(default=None, description='Simulation date. Leave blank for the company’s current date.')


class PricingInput(PricingContextInput, LineInput):
    pass


class BasketInput(PricingContextInput):
    lines: list[LineInput] = Field(min_length=1, max_length=100)


class PricingStep(BaseModel):
    kind: str
    label: str
    rule_id: UUID | None = None
    version: int | None = None
    unit_price_before: Decimal
    unit_price_after: Decimal
    discount_percent: Decimal | None = None


class PriceResult(BaseModel):
    customer_id: UUID
    product_id: UUID
    product_code: str
    product_name: str
    channel: Channel
    quantity: Decimal
    uom_id: UUID
    uom_code: str
    base_quantity: Decimal
    currency: str
    price_list_id: UUID | None
    price_list_name: str | None
    price_source: str
    base_unit_price: Decimal
    final_unit_price: Decimal
    gross_amount: Decimal
    discount_amount: Decimal
    discount_percent: Decimal
    net_amount: Decimal
    tax_code_id: UUID | None
    tax_rate: Decimal
    tax_amount: Decimal
    tax_treatment: str
    line_total: Decimal
    cost_amount: Decimal
    margin_amount: Decimal
    margin_percent: Decimal | None
    minimum_margin: Decimal
    approval_required: bool
    approval_reasons: list[str]
    pricing_date: date
    quote_valid_until: date
    calculated_at: datetime
    is_simulation: bool
    product_version: int
    customer_version: int
    policy_version: int
    price_list_version: int | None
    company_settings_version: int
    tax_code_version: int | None
    steps: list[PricingStep]
    order_checks_evaluated: bool = False


class BasketResult(BaseModel):
    customer_id: UUID
    channel: Channel
    currency: str
    lines: list[PriceResult]
    gross_amount: Decimal
    discount_amount: Decimal
    net_amount: Decimal
    tax_amount: Decimal
    total_before_delivery: Decimal
    minimum_order: Decimal
    minimum_order_met: bool
    free_delivery_threshold: Decimal | None
    free_delivery_eligible: bool | None
    approval_required: bool
    approval_reasons: list[str]
    blocking_reasons: list[str]
    can_proceed: bool
    quote_valid_until: date
    is_simulation: bool
    order_checks_evaluated: bool = True


T = TypeVar('T', bound=DatedInput)


class PricingRecord(BaseModel, Generic[T]):
    id: UUID
    values: T
    labels: dict[str, str]
    created_at: datetime
    updated_at: datetime


class PricingPage(BaseModel, Generic[T]):
    items: list[PricingRecord[T]]
    total: int
    page: int
    page_size: int
