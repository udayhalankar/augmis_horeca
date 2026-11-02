from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator

Qty = Annotated[Decimal, Field(gt=0, le=999999999999, max_digits=18, decimal_places=6)]
Nonnegative = Annotated[Decimal, Field(ge=0, le=999999999999, max_digits=18, decimal_places=6)]
Bucket = Literal['available', 'hold', 'damage', 'rejected']
def ref(resource): return Field(json_schema_extra={'reference': 'wms-'+resource})

class Command(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    command_id: UUID
    note: str = Field(default='', max_length=2000)

class Version(Command):
    version: int = Field(ge=1)

class ReceiptLine(BaseModel):
    model_config = ConfigDict(extra='forbid')
    product_id: UUID = ref('products')
    purchase_order_line_id: UUID | None = Field(default=None,json_schema_extra={'reference':'wms-po-lines'})
    expected_quantity: Qty
    received_quantity: Nonnegative
    damaged_quantity: Nonnegative = Decimal(0)
    @model_validator(mode='after')
    def quantities(self):
        if self.received_quantity > self.expected_quantity or self.damaged_quantity > self.received_quantity:
            raise ValueError('Received must not exceed expected; damage must not exceed received. Quantities use base UOM.')
        return self

class Receive(Command):
    purchase_order_id: UUID | None = Field(default=None,json_schema_extra={'reference':'wms-purchase-orders'})
    asn_id: UUID | None = Field(default=None,json_schema_extra={'reference':'wms-asns'})
    supplier_id: UUID = ref('suppliers')
    supplier_po_reference: str = Field(min_length=1, max_length=120)
    delivery_reference: str = Field(min_length=1, max_length=120)
    bin_id: UUID = ref('bins')
    lines: list[ReceiptLine] = Field(min_length=1, max_length=100)

class QC(Command):
    receipt_line_id: UUID | None = Field(default=None,json_schema_extra={'reference':'wms-receipt-lines'})
    product_id: UUID = ref('products')
    bin_id: UUID = ref('bins')
    source_bucket: Literal['receiving', 'hold'] = 'receiving'
    accepted_quantity: Nonnegative = Decimal(0)
    rejected_quantity: Nonnegative = Decimal(0)
    hold_quantity: Nonnegative = Decimal(0)
    @model_validator(mode='after')
    def quantities(self):
        if self.accepted_quantity+self.rejected_quantity+self.hold_quantity <= 0: raise ValueError('Inspect a positive quantity.')
        if self.source_bucket == 'hold' and self.hold_quantity: raise ValueError('Resolve held stock to accepted or rejected.')
        return self

class Move(Command):
    receipt_line_id: UUID | None = Field(default=None,json_schema_extra={'reference':'wms-receipt-lines'})
    product_id: UUID = ref('products')
    source_bin_id: UUID = ref('bins')
    target_bin_id: UUID = ref('bins')
    quantity: Qty

class Disposition(Command):
    receipt_line_id: UUID | None = Field(default=None,json_schema_extra={'reference':'wms-receipt-lines'})
    product_id: UUID = ref('products')
    bin_id: UUID = ref('bins')
    source_bucket: Bucket = 'available'
    target_bucket: Literal['hold', 'damage'] = 'hold'
    quantity: Qty

class Adjustment(Command):
    receipt_line_id: UUID | None = Field(default=None,json_schema_extra={'reference':'wms-receipt-lines'})
    product_id: UUID = ref('products')
    bin_id: UUID = ref('bins')
    bucket: Bucket = 'available'
    quantity_change: Annotated[Decimal, Field(ge=-999999999999, le=999999999999, max_digits=18, decimal_places=6)]

class CountStart(Command):
    receipt_line_id: UUID | None = Field(default=None,json_schema_extra={'reference':'wms-receipt-lines'})
    product_id: UUID = ref('products')
    bin_id: UUID = ref('bins')
    bucket: Bucket = 'available'

class CountSubmit(Version):
    counted_quantity: Nonnegative

class Decision(Version):
    decision: Literal['approve', 'reject']

class Reserve(Version):
    warehouse_id: UUID = ref('warehouses')

class Pick(Version):
    staging_bin_id: UUID = ref('bins')
    reservation_ids: list[UUID] = Field(min_length=1, max_length=500)

class Pack(Version):
    cartons: int = Field(ge=1, le=100000)
    weight_kg: Qty
    packing_reference: str = Field(min_length=1, max_length=160)

class Dispatch(Version):
    dispatch_reference: str = Field(min_length=1, max_length=160)
