from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, Field, PrivateAttr, model_validator
from app.masters.schemas import Address, Input, Money, ref
from app.pricing.schemas import BasketResult, LineInput, PriceResult

Source = Literal['manual', 'crm', 'ecommerce']
OrderStatus = Literal['draft', 'confirmed', 'credit_approved', 'allocated', 'picking', 'packed', 'dispatched', 'delivered', 'closed', 'cancelled']

class SalesCommand(Input):
    command_id: UUID

class DocumentData(Input):
    customer_id: UUID = ref('sales-customers', default=...)
    executive_id: UUID | None = ref('crm-executives', 'Executive')
    opportunity_id: UUID | None = ref('sales-opportunities')
    source: Source = 'manual'
    payment_term_id: UUID | None = ref('payment-terms')
    delivery_method: Literal['delivery', 'pickup'] = 'delivery'
    delivery_address_id: UUID | None = ref('sales-addresses', 'Delivery address (blank uses billing)')
    delivery_date: date | None = None
    delivery_charge: Money = Decimal(0)
    delivery_tax_code_id: UUID | None = ref('tax-codes')
    customer_reference: str = Field(default='', max_length=120)
    notes: str = Field(default='', max_length=5000)
    lines: list[LineInput] = Field(min_length=1, max_length=100)

class QuotationInput(DocumentData, SalesCommand):
    version: int | None = Field(default=None, ge=1)
    valid_until: date | None = Field(default=None, description='Blank uses the shared commercial validity limit.')
    revision_note: str = Field(default='', max_length=2000)

class OrderInput(DocumentData, SalesCommand):
    version: int | None = Field(default=None, ge=1)
    source_reference: str = Field(default='', max_length=120, description='External channel order ID. Unique per source and company when supplied.')

class VersionCommand(SalesCommand):
    version: int = Field(ge=1)
    note: str = Field(default='', max_length=2000)

class ApprovalCommand(VersionCommand):
    decision: Literal['approve', 'reject']

class FulfilmentLine(Input):
    order_line_id: UUID
    quantity: Annotated[Decimal, Field(gt=0, le=999999999, decimal_places=6)]

class FulfilmentCommand(VersionCommand):
    to_status: Literal['allocated', 'picking', 'packed', 'dispatched', 'delivered']
    evidence_reference: str = Field(min_length=1, max_length=200, description='Reference to the actual warehouse/delivery evidence. This records a manual handoff; it does not post inventory.')
    lines: list[FulfilmentLine] = Field(min_length=1, max_length=100)
    physical_action_completed: Literal[True] = Field(description='Explicitly attest that the evidenced physical action is complete.')

class CancelCommand(VersionCommand):
    release_reference: str = Field(default='', max_length=200)

class RepeatOrderCommand(SalesCommand):
    delivery_date: date | None = None

class CoverageInput(Input):
    order_id: UUID = ref('sales-orders', default=...)
    accounted_amount: Money = Field(description='Order amount already included in these verified receivables or settled. Prevents counting it twice as unbilled exposure.')

class CreditPositionInput(SalesCommand):
    customer_id: UUID = ref('sales-customers', default=...)
    version: int | None = Field(default=None, ge=1)
    as_of_date: date
    outstanding: Money
    overdue: Money
    source_reference: str = Field(min_length=1, max_length=200)
    notes: str = Field(default='', max_length=5000)
    covered_orders: list[CoverageInput] = Field(default_factory=list, max_length=100)

    @model_validator(mode='after')
    def amounts(self):
        if self.overdue > self.outstanding: raise ValueError('Overdue cannot exceed outstanding.')
        if len({row.order_id for row in self.covered_orders}) != len(self.covered_orders): raise ValueError('List each accounted order once.')
        return self

class RepeatProfileInput(SalesCommand):
    customer_id: UUID = ref('sales-customers', default=...)
    product_id: UUID = ref('products', default=...)
    cycle_days: int | None = Field(default=None, ge=1, le=365, description='Blank estimates the cycle from distinct historical order dates.')
    reminder_days_before: int = Field(default=2, ge=0, le=30)
    is_active: bool = True
    version: int | None = Field(default=None, ge=1)

    @model_validator(mode='after')
    def reminder(self):
        if self.cycle_days is not None and self.reminder_days_before > self.cycle_days:
            raise ValueError('Reminder lead time cannot exceed the consumption cycle.')
        return self

class ReminderCommand(SalesCommand):
    version: int = Field(ge=1)
    note: str = Field(min_length=1, max_length=2000)

class TermsSnapshot(BaseModel):
    id: UUID
    code: str
    name: str
    days: int
    version: int

class DeliverySnapshot(BaseModel):
    method: str
    address_id: UUID | None
    address: Address
    requested_date: date | None
    charge: Decimal
    tax_code_id: UUID | None
    tax_rate: Decimal
    tax_amount: Decimal
    total: Decimal

class DocumentSnapshot(BaseModel):
    customer: dict
    company: dict
    terms: TermsSnapshot
    delivery: DeliverySnapshot
    pricing: BasketResult
    total_amount: Decimal
    currency: str
    approval_required: bool
    approval_reasons: list[str]
    valid_until: date
    calculated_at: datetime

class CreditResult(BaseModel):
    # Stable routing identity; the public/legacy override fingerprint stays intact.
    _approval_fingerprint: str = PrivateAttr(default='')
    customer_id: UUID
    currency: str
    credit_limit: Decimal
    outstanding: Decimal | None
    overdue: Decimal | None
    other_order_exposure: Decimal
    proposed_order_amount: Decimal
    total_exposure: Decimal | None
    available_credit: Decimal | None
    position_as_of: date | None
    position_reference: str | None
    hold: bool
    reasons: list[str]
    fingerprint: str
    evaluated_at: datetime

class DocumentLine(BaseModel):
    id: UUID
    line_number: int
    product_id: UUID
    uom_id: UUID
    base_uom_id: UUID
    quantity: Decimal
    base_quantity: Decimal
    pricing: PriceResult

class EventOutput(BaseModel):
    id: UUID
    action: str
    actor: str
    note: str
    evidence_reference: str
    created_at: datetime
    details: dict

class QuotationOutput(BaseModel):
    id: UUID
    code: str
    status: str
    version: int
    customer_id: UUID
    executive_id: UUID
    customer_name: str
    executive_name: str
    created_by: UUID
    current_revision: int
    revision_id: UUID
    values: dict
    snapshot: DocumentSnapshot
    lines: list[DocumentLine]
    history: list[EventOutput]
    converted_order_id: UUID | None
    created_at: datetime
    updated_at: datetime

class OrderOutput(BaseModel):
    id: UUID
    code: str
    status: OrderStatus
    version: int
    customer_id: UUID
    executive_id: UUID
    customer_name: str
    executive_name: str
    created_by: UUID
    source: str
    source_reference: str
    quotation_id: UUID | None
    quote_revision_id: UUID | None
    repeat_of_id: UUID | None
    commercial_status: str
    credit_status: str
    current_credit: CreditResult | None
    credit_override_valid: bool
    values: dict
    snapshot: DocumentSnapshot
    lines: list[DocumentLine]
    history: list[EventOutput]
    allowed_next_status: str | None
    confirmed_at: datetime | None
    created_at: datetime
    updated_at: datetime

