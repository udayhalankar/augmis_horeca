from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from pydantic import Field, model_validator
from app.masters.schemas import Input
from app.sales.schemas import SalesCommand, VersionCommand

class FulfilmentSchedule(VersionCommand):
    expected_dispatch_date: date | None = Field(description='An estimate, not a guaranteed delivery date. Blank clears the estimate.')

class StoreFulfilment(Input):
    out_of_stock: Literal['hide','show_unavailable','allow_backorder'] = 'show_unavailable'
    warehouse_ids: list[UUID] = Field(default_factory=list,max_length=100,json_schema_extra={'reference':'warehouses','multiple':True})
    disclose_quantity: bool = False
    fulfilment_policy: Literal['wait_complete'] = 'wait_complete'
    @model_validator(mode='after')
    def unique_sites(self):
        if len(set(self.warehouse_ids))!=len(self.warehouse_ids):raise ValueError('Select each fulfilment warehouse once.')
        return self

class StoreInput(SalesCommand):
    fulfilment: StoreFulfilment = Field(default_factory=StoreFulfilment)
    slug: str = Field(min_length=3,max_length=60,pattern=r'^[a-z0-9]+(?:-[a-z0-9]+)*$')
    title: str = Field(min_length=1,max_length=200)
    introduction: str = Field(default='',max_length=2000)
    is_enabled: bool = False
    version: int | None = Field(default=None,ge=1)
class AccessInput(SalesCommand):
    user_id: UUID
    customer_id: UUID
    is_active: bool = True
    version: int | None = Field(default=None,ge=1)
class MediaInput(SalesCommand):
    attachment_id: UUID
    is_published: bool = True
    sort_order: int = Field(default=0,ge=0,le=1000)
    version: int | None = Field(default=None,ge=1)
class CartLine(Input):
    product_id: UUID
    quantity: Annotated[Decimal,Field(gt=0,le=999999999,decimal_places=4)]
    uom_id: UUID | None = None
class CartInput(SalesCommand):
    version: int | None = Field(default=None,ge=1)
    lines: list[CartLine] = Field(default_factory=list,max_length=100)
class CheckoutInput(VersionCommand):
    accept_backorder: bool = False
    quote_token: str = Field(min_length=64,max_length=64)
    delivery_method: Literal['delivery','pickup'] = 'delivery'
    delivery_address_id: UUID | None = None
    delivery_date: date | None = None
    customer_reference: str = Field(min_length=1,max_length=120)
    notes: str = Field(default='',max_length=5000)
class EnquiryInput(SalesCommand):
    product_id: UUID | None = None
    title: str = Field(min_length=1,max_length=200)
    branding_requirements: str = Field(min_length=1,max_length=5000)
    quantity: Annotated[Decimal,Field(gt=0,le=999999999,decimal_places=4)]
    unit: str = Field(min_length=1,max_length=40)
    needed_by: date | None = None
class EnquiryDecision(VersionCommand):
    status: Literal['in_review','quoted','closed']
    quotation_id: UUID | None = None
    response: str = Field(min_length=1,max_length=2000)
