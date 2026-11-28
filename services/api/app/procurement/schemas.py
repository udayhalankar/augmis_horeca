from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from pydantic import Field, model_validator
from app.wms.schemas import Command, Version, Decision, Qty, Nonnegative
from app.masters.schemas import Input

Money = Annotated[Decimal,Field(ge=0,le=999999999999,max_digits=18,decimal_places=6)]
Percent = Annotated[Decimal,Field(ge=0,le=100,max_digits=7,decimal_places=4)]
def ref(resource,default=...):return Field(default=default,json_schema_extra={'reference':'srm-'+resource})

class ManualRequirement(Command):
    purpose_reference: str = Field(default='',max_length=160,description='Project, emergency or other independent demand reference; required to distinguish overlapping catalogue exceptions.')
    note: str = Field(min_length=5,max_length=3000)
    product_id: UUID = ref('products')
    warehouse_id: UUID = ref('warehouses')
    quantity: Qty
    needed_on: date

class AdHocRequirement(Command):
    description: str = Field(min_length=5,max_length=2000)
    item_type: Literal['stock_goods','non_stock_goods','service']
    category_id: UUID = Field(json_schema_extra={'reference':'product-categories'})
    warehouse_id: UUID = ref('warehouses')
    uom_id: UUID = Field(json_schema_extra={'reference':'uoms','label':'Request UOM'})
    quantity: Qty
    estimated_unit_cost: Money
    gst_rate: Percent
    hsn_sac: str = Field(min_length=1,max_length=20)
    purpose: str = Field(min_length=5,max_length=1000)
    department: str = Field(min_length=1,max_length=150)
    budget_reference: str = Field(min_length=1,max_length=150)
    service_scope: str = Field(default='',max_length=3000)
    needed_on: date
    duplicate_override_reason: str = Field(default='',max_length=1000)


class MapRequirement(Command):
    requirement_id: UUID = ref('requirements')
    product_id: UUID = ref('products')
    note: str = Field(min_length=5,max_length=3000)


class NonStockAcceptance(Version):
    po_line_id: UUID = ref('po-lines')
    quantity: Qty
    accepted_on: date
    note: str = Field(min_length=5,max_length=3000)


class RequisitionLine(Input):
    requirement_id: UUID = ref('requirements')
    quantity: Qty

class Requisition(Command):
    needed_on: date
    lines: list[RequisitionLine] = Field(min_length=1,max_length=100)

class RFQ(Command):
    use_purchase_uom: bool = True
    requisition_id: UUID = ref('requisitions')
    closes_on: date
    supplier_ids: list[UUID] = Field(min_length=1,max_length=100,json_schema_extra={'reference':'srm-suppliers','multiple':True})
    terms: str = Field(default='',max_length=3000)

class QuoteLine(Input):
    rfq_line_id: UUID = ref('rfq-lines')
    unit_price: Annotated[Decimal,Field(gt=0,le=999999999999,max_digits=18,decimal_places=6)]
    discount_percent: Percent = Decimal(0)
    tax_rate: Percent

class Quote(Command):
    rfq_id: UUID = ref('rfqs')
    supplier_id: UUID = ref('suppliers')
    supplier_reference: str = Field(min_length=1,max_length=160)
    valid_until: date
    delivery_on: date
    lead_time_days: int = Field(ge=0,le=3650)
    minimum_order_quantity: Qty = Decimal(1)
    payment_term_id: UUID = ref('payment-terms')
    freight: Money = Decimal(0)
    other_charges: Money = Decimal(0)
    charges_tax_rate: Percent = Decimal(0)
    version: int | None = Field(default=None,ge=1)
    lines: list[QuoteLine] = Field(min_length=1,max_length=100)

class PortalQuote(Quote):
    supplier_id: UUID | None = Field(default=None,json_schema_extra={'readOnly':True})

class Award(Command):
    quotation_id: UUID = ref('quotations')

class PurchaseOrder(Command):
    award_id: UUID = ref('awards')

class Acknowledge(Version):
    decision: Literal['accept','reject']
    promised_delivery_on: date | None = None

class ASNLine(Input):
    po_line_id: UUID = ref('po-lines')
    quantity: Qty

class ASN(Command):
    purchase_order_id: UUID = ref('purchase-orders')
    dispatch_on: date
    estimated_arrival: date
    carrier: str = Field(min_length=1,max_length=150)
    tracking_reference: str = Field(min_length=1,max_length=160)
    lines: list[ASNLine] = Field(min_length=1,max_length=100)

class Track(Version):
    location: str = Field(min_length=1,max_length=200)
    estimated_arrival: date

class InvoiceLine(Input):
    po_line_id: UUID = ref('po-lines')
    quantity: Qty
    unit_price: Money
    discount_percent: Percent = Decimal(0)
    tax_rate: Percent

class Invoice(Command):
    version: int | None = Field(default=None,ge=1)
    purchase_order_id: UUID = ref('purchase-orders')
    supplier_invoice_number: str = Field(min_length=1,max_length=160)
    invoice_date: date
    declared_total: Money
    freight: Money = Decimal(0)
    other_charges: Money = Decimal(0)
    charges_tax_rate: Percent = Decimal(0)
    lines: list[InvoiceLine] = Field(min_length=1,max_length=100)

class Payment(Command):
    invoice_id: UUID = ref('invoices')
    amount: Annotated[Decimal,Field(gt=0,le=999999999999,max_digits=18,decimal_places=4)]
    paid_on: date
    method: Literal['bank_transfer','cash','cheque'] = 'bank_transfer'
    evidence_reference: str = Field(min_length=1,max_length=160)

class Access(Command):
    user_id: UUID = ref('supplier-users')
    supplier_id: UUID = ref('suppliers')
    is_active: bool = True
    version: int | None = Field(default=None,ge=1)
