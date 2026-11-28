from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator

Money = Annotated[Decimal, Field(ge=0, le=999999999999, max_digits=28, decimal_places=4, allow_inf_nan=False)]
Qty = Annotated[Decimal, Field(ge=0, le=999999999999, decimal_places=6, allow_inf_nan=False)]
def ref(resource): return Field(json_schema_extra={'reference':'logistics-'+resource})

class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
class Command(Input):
    command_id: UUID
    note: str = Field(default='', max_length=2000)
class Version(Command):
    version: int = Field(ge=1)
class DeliveryPosition(Input):
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    accuracy_m: float = Field(ge=0, le=100, allow_inf_nan=False)
    captured_at: datetime
class CreateDelivery(Command):
    location_id: UUID | None = Field(default=None,json_schema_extra={'location_picker':True})
    order_id: UUID = ref('packed-orders')
    planned_date: date
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    radius_m: int = Field(default=200, ge=20, le=1000)
    cod_due: Money = Decimal(0)
    @model_validator(mode='after')
    def coordinates(self):
        if (self.latitude is None) != (self.longitude is None): raise ValueError('Provide both delivery coordinates.')
        return self
class PlanRun(Command):
    name: str = Field(min_length=1, max_length=160)
    run_date: date
    warehouse_id: UUID = ref('warehouses')
    driver_id: UUID = ref('drivers')
    vehicle_id: UUID = ref('vehicles')
    transporter_id: UUID | None = Field(default=None, json_schema_extra={'reference':'logistics-transporters'})
    delivery_ids: list[UUID] = Field(min_length=1, max_length=100, json_schema_extra={'reference':'logistics-unassigned-deliveries','multiple':True})
class EditRun(PlanRun):
    version: int = Field(ge=1)
class Stops(Version):
    delivery_ids: list[UUID] = Field(min_length=1, max_length=100)
class StartRun(Version):
    position: DeliveryPosition
class CheckIn(Version):
    position: DeliveryPosition
class PodLine(Input):
    order_line_id: UUID
    quantity: Qty
class POD(CheckIn):
    outcome: Literal['delivered','partial','failed']
    receiver: str = Field(default='', max_length=150)
    reason: str = Field(default='', max_length=2000)
    lines: list[PodLine] = Field(min_length=1, max_length=200)
    evidence_ids: list[UUID] = Field(default_factory=list, max_length=5)
    cod_received: Money = Decimal(0)
    collection_method: Literal['cash','upi','bank'] = 'cash'
    collection_reference: str = Field(default='', max_length=160)
class Reschedule(Version):
    planned_date: date
class ReturnLine(Input):
    order_line_id: UUID
    quantity: Qty
class ReturnStock(Version):
    bin_id: UUID = ref('return-bins')
    lines: list[ReturnLine] = Field(min_length=1, max_length=200)
    reference: str = Field(min_length=1, max_length=160)
class FreightInput(Command):
    run_id: UUID = ref('completed-runs')
    invoice_number: str = Field(min_length=1, max_length=100)
    amount: Money
    tax: Money = Decimal(0)
    reference: str = Field(min_length=1, max_length=200)
class Review(Version):
    decision: Literal['approve','reject']
    reference: str = Field(min_length=1, max_length=200)

class Coordinates(Version):
    location_id: UUID | None = Field(default=None,json_schema_extra={'location_picker':True})
    latitude: float | None = Field(default=None,ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None,ge=-180, le=180, allow_inf_nan=False)
    radius_m: int = Field(default=200, ge=20, le=1000)

class CollectionTerms(Version):
    cod_due: Money
    reference: str = Field(min_length=3,max_length=200)
