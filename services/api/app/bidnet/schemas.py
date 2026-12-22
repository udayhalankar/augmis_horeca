import uuid
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, Field


class Versioned(BaseModel):
    version: int | None = None


class ScorecardInput(Versioned):
    weights: dict[str, int]
    scores: dict[str, dict[str, str | int | float | None]] = Field(default_factory=dict)
    selected_bid_id: uuid.UUID | None = None
    comment: str = Field(default='', max_length=4000)


class ScorecardSubmit(ScorecardInput):
    command_id: uuid.UUID  # the award goes through the common command path (approval request, replay safety)


class ContractCreate(BaseModel):
    award_id: uuid.UUID


class ContractTerms(BaseModel):
    effective_on: str = Field(default='', max_length=20)
    deliver_to: str = Field(default='', max_length=300)
    delivery: str = Field(default='', max_length=500)
    payment: str = Field(default='', max_length=200)
    warranty: str = Field(default='', max_length=500)
    freight: Decimal = Decimal(0)
    other_charges: Decimal = Decimal(0)


class ContractLine(BaseModel):
    source_line_id: uuid.UUID
    quantity: Decimal
    unit_price: Decimal


class ContractEdit(Versioned):
    terms: ContractTerms
    lines: list[ContractLine]
    label: str = Field(default='', max_length=200)
    change_reason: str = Field(default='', max_length=2000)


class StepDecision(Versioned):
    step_id: uuid.UUID
    action: Literal['approve', 'reject', 'changes']
    comment: str = Field(default='', max_length=2000)


class SendContract(Versioned):
    respond_in_days: int = 2


class CaseCreate(BaseModel):
    kind: Literal['clarification', 'technical', 'dispute']
    subject: str = Field(max_length=300)
    body: str = Field(max_length=8000)
    auction_id: uuid.UUID | None = None
    contract_id: uuid.UUID | None = None
    supplier_id: uuid.UUID | None = None


class Message(Versioned):
    body: str = Field(max_length=8000)
    internal: bool = False


class ChangeRequest(Versioned):
    change: str = Field(max_length=2000)


class ChainStep(BaseModel):
    name: str = Field(max_length=120)
    lane: str = Field(max_length=40)
    kind: Literal['review', 'approval'] = 'review'
    parallel: bool = False


class ChainCondition(BaseModel):
    field: Literal['amount', 'category', 'region', 'payment_terms_changed']
    op: str = Field(max_length=10)
    value: str = Field(default='', max_length=500)


class ChainInput(Versioned):
    name: str = Field(max_length=160)
    match: Literal['all', 'any'] = 'all'
    steps: list[ChainStep] = Field(max_length=20)
    conditions: list[ChainCondition] = Field(default_factory=list, max_length=20)
    priority: int = Field(default=100, ge=0, le=10000)
    is_active: bool = True


class ChainTest(BaseModel):
    amount: Decimal = Decimal(0)
    category: str = Field(default='', max_length=200)
    region: str = Field(default='', max_length=40)
    payment_terms_changed: bool = False


class MemberInput(Versioned):
    user_id: uuid.UUID | None = None
    role: str = Field(max_length=60)
    lane: str = Field(max_length=40)
    duty: str = Field(default='', max_length=120)
    approval_limit: Decimal = Decimal(0)
    is_active: bool = True


class RolesInput(BaseModel):
    roles: dict[str, list[str]]
