from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from pydantic import Field, EmailStr, AwareDatetime, model_validator
from app.masters.schemas import Input, Money, ref

Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
Notes = Annotated[str, Field(max_length=5000)]

class RecordInput(Input):
    executive_id: UUID | None = Field(default=None, json_schema_extra={'reference': 'crm-executives', 'label': 'Executive'})
    version: int | None = Field(default=None, ge=1)

class ProspectInput(RecordInput):
    location_id: UUID | None = Field(default=None,json_schema_extra={'location_picker':True})
    name: str = Field(min_length=1, max_length=200)
    classification: Literal['restaurant', 'cafe', 'hotel', 'caterer', 'other'] = 'restaurant'
    contact_name: str = Field(default='', max_length=150)
    phone: str = Field(default='', max_length=40)
    email: EmailStr | Literal[''] = ''
    address: str = Field(default='', max_length=2000)
    territory_id: UUID | None = ref('territories')
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    monthly_potential: Money = Decimal(0)
    interest: Literal['unknown', 'low', 'medium', 'high'] = 'unknown'
    status: Literal['new', 'contacted', 'qualified', 'disqualified'] = 'new'
    notes: Notes = ''

    @model_validator(mode='after')
    def coordinates(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError('Provide both latitude and longitude.')
        return self

class AllocationInput(RecordInput):
    is_active: bool = True
    territory_id: UUID = ref('territories', default=...)
    notes: Notes = ''

class LocationInput(RecordInput):
    location_id: UUID | None = Field(default=None,json_schema_extra={'location_picker':True})
    customer_id: UUID = ref('crm-customers', default=...)
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    notes: Notes = ''

class TargetInput(RecordInput):
    prospect_id: UUID | None = ref('crm-prospects')
    customer_id: UUID | None = ref('crm-customers')

    @model_validator(mode='after')
    def target(self):
        if bool(self.prospect_id) == bool(self.customer_id):
            raise ValueError('Choose either a prospect or a customer.')
        return self

class WorkPlanInput(TargetInput):
    title: str = Field(min_length=1, max_length=200)
    kind: Literal['visit', 'follow_up', 'repeat_order_call'] = 'visit'
    work_date: date
    route_sequence: int = Field(ge=1, le=10000)
    status: Literal['planned', 'completed', 'cancelled'] = 'planned'
    notes: Notes = ''

class OpportunityInput(TargetInput):
    title: str = Field(min_length=1, max_length=200)
    visit_id: UUID | None = ref('crm-visits')
    stage: Literal['qualified', 'proposal', 'negotiation', 'won', 'lost'] = 'qualified'
    expected_value: Money = Decimal(0)
    probability: int = Field(default=50, ge=0, le=100)
    expected_close_date: date | None = None
    notes: Notes = ''

class SampleInput(TargetInput):
    product_id: UUID = ref('products', default=...)
    quantity: Annotated[Decimal, Field(gt=0, le=999999999, max_digits=18, decimal_places=4)]
    visit_id: UUID | None = ref('crm-visits')
    outcome: Literal['pending', 'accepted', 'declined', 'converted'] = 'pending'
    opportunity_id: UUID | None = ref('crm-opportunities')
    notes: Notes = ''

class ExpenseInput(RecordInput):
    expense_date: date
    category: Literal['travel', 'sampling', 'meals', 'other'] = 'travel'
    amount: Annotated[Decimal, Field(gt=0, le=999999999999, max_digits=18, decimal_places=4)]
    description: str = Field(min_length=1, max_length=5000)

class SalesTargetInput(RecordInput):
    scope: Literal['executive', 'territory'] = 'executive'
    territory_id: UUID | None = ref('territories')
    starts_on: date
    ends_on: date
    sales_target: Money = Decimal(0)
    collection_target: Money = Decimal(0)
    new_account_target: int = Field(default=0, ge=0, le=1000000)
    visit_target: int = Field(default=0, ge=0, le=1000000)

    @model_validator(mode='after')
    def period(self):
        if self.ends_on < self.starts_on or (self.ends_on - self.starts_on).days > 366:
            raise ValueError('Target period must be ordered and at most 367 days.')
        if (self.scope == 'territory') != bool(self.territory_id):
            raise ValueError('Territory is required only for a territory target.')
        return self

class CRMPolicyInput(Input):
    radius_metres: int = Field(default=150, ge=20, le=2000)
    maximum_accuracy_metres: int = Field(default=75, ge=5, le=500)
    maximum_position_age_seconds: int = Field(default=120, ge=15, le=300)
    version: int | None = Field(default=None, ge=1)

class Position(Input):
    latitude: Latitude
    longitude: Longitude
    accuracy_metres: float = Field(ge=0, le=100000, allow_inf_nan=False)
    captured_at: AwareDatetime

class Command(Input):
    command_id: UUID

class DayCommand(Command):
    position: Position | None = None
    exception_reason: str = Field(default='',max_length=2000)
    @model_validator(mode='after')
    def evidence(self):
        if self.position is None and len(self.exception_reason)<5:raise ValueError('GPS unavailable: provide a reason for manual review.')
        return self

class VisitStart(Command):
    prospect_id: UUID | None = None
    customer_id: UUID | None = None
    work_plan_id: UUID | None = None
    planned_location_id: UUID | None = Field(default=None,json_schema_extra={'location_picker':True})
    position: Position | None = None
    exception_reason: str = Field(default='',max_length=2000)

    @model_validator(mode='after')
    def target(self):
        if bool(self.prospect_id) == bool(self.customer_id):
            raise ValueError('Choose either a prospect or customer.')
        if self.position is None and len(self.exception_reason)<5:raise ValueError('GPS unavailable: provide a reason for manual review.')
        return self

class VisitFinish(Command):
    version: int = Field(ge=1)
    notes: Notes
    outcome: Literal['interested', 'order_expected', 'follow_up', 'not_interested', 'unavailable']
    next_action: str = Field(default='', max_length=300)
    follow_up_date: date | None = None

    @model_validator(mode='after')
    def followup(self):
        if self.follow_up_date and not self.next_action:
            raise ValueError('A next action is required with a follow-up date.')
        return self

class VisitNote(Command):
    version: int = Field(ge=1)
    notes: Notes

class ExpenseDecision(Command):
    version: int = Field(ge=1)
    action: Literal['submit', 'approve', 'reject']
    note: str = Field(default='', max_length=2000)

class ConvertProspect(Command):
    version: int = Field(ge=1)
    customer_id: UUID = Field(description='Link an existing canonical customer; create it in Master Data first.')

class Reassign(Input):
    version: int = Field(ge=1)
    executive_id: UUID
    territory_id: UUID | None = None
    reason: str = Field(min_length=1, max_length=1000)

class CRMRecord(Input):
    id: UUID
    values: dict
    labels: dict[str, str]
    facts: dict
    created_at: datetime
    updated_at: datetime

class CRMPage(Input):
    items: list[CRMRecord]
    total: int
    page: int
    page_size: int

