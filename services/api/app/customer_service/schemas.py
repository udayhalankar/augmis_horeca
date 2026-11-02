from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from pydantic import Field, EmailStr, model_validator
from app.masters.schemas import Input
from app.logistics.schemas import Command, Version

Category = Literal['wrong_item','short_delivery','damage','quality','billing','late_delivery']
Qty = Annotated[Decimal, Field(gt=0, le=999999999, decimal_places=6, allow_inf_nan=False)]
def ref(key): return Field(json_schema_extra={'reference':'service-'+key})
class CaseLine(Input):
    order_line_id: UUID
    quantity: Qty
    issue: str = Field(min_length=5,max_length=2000)
    received_description: str = Field(default='',max_length=500)
class CreateCase(Command):
    order_id: UUID = ref('orders')
    category: Category
    priority: Literal['normal','high','urgent'] = 'normal'
    subject: str = Field(min_length=5,max_length=200)
    description: str = Field(min_length=20,max_length=10000)
    complainant: str = Field(min_length=2,max_length=150)
    email: EmailStr
    phone: str = Field(min_length=7,max_length=40)
    requested_resolution: Literal['investigation','replacement','credit_note','refund'] = 'investigation'
    lines: list[CaseLine] = Field(min_length=1,max_length=100)
class UpdateCase(Version):
    status: Literal['open','in_progress','awaiting_customer','awaiting_return','resolution_pending']
    assigned_to: UUID | None = Field(default=None,json_schema_extra={'reference':'service-agents'})
    message: str = Field(min_length=5,max_length=5000)
    public: bool = True
class Comment(Version):
    message: str = Field(min_length=2,max_length=5000)
    public: bool = True
class RmaLine(Input):
    order_line_id: UUID
    quantity: Qty
    actual_product_id: UUID | None = Field(default=None,json_schema_extra={'reference':'wms-products'})
class AuthorizeReturn(Version):
    reference: str = Field(min_length=3,max_length=200)
    lines: list[RmaLine] = Field(min_length=1,max_length=100)
class Review(Version):
    decision: Literal['approve','reject']
    reference: str = Field(min_length=3,max_length=200)
class Receive(Version):
    order_line_id: UUID
    quantity: Qty
    bin_id: UUID = Field(json_schema_extra={'reference':'wms-bins'})
    reference: str = Field(min_length=3,max_length=200)
class Inspect(Version):
    receipt_id: UUID
    result: Literal['accepted','damaged','quality_failure','unidentified']
    findings: str = Field(min_length=10,max_length=5000)
    reference: str = Field(min_length=3,max_length=200)
class Disposition(Version):
    receipt_id: UUID
    disposition: Literal['restock','scrap','supplier_return','hold']
    quantity: Qty
    target_bin_id: UUID | None = Field(default=None,json_schema_extra={'reference':'wms-bins'})
    supplier_id: UUID | None = Field(default=None,json_schema_extra={'reference':'wms-suppliers'})
    reference: str = Field(min_length=3,max_length=200)
class Resolve(Version):
    kind: Literal['investigation','credit_note','refund','replacement']
    invoice_id: UUID | None = Field(default=None,json_schema_extra={'reference':'fin-customer-invoices'})
    reference: str = Field(min_length=3,max_length=200)
    root_cause: str = Field(min_length=10,max_length=5000)
    message: str = Field(min_length=10,max_length=5000)
class LinkRefund(Version):
    refund_id: UUID
class Close(Version):
    message: str = Field(min_length=10,max_length=5000)
class Sla(Input):
    response_hours: int = Field(ge=1,le=720)
    resolution_hours: int = Field(ge=1,le=8760)
    @model_validator(mode='after')
    def ordered(self):
        if self.resolution_hours < self.response_hours: raise ValueError('Resolution SLA must not precede response SLA.')
        return self
class PolicyInput(Version):
    categories: dict[Category,Sla]
    @model_validator(mode='after')
    def complete(self):
        if len(self.categories)!=6: raise ValueError('Configure all six complaint categories.')
        return self
