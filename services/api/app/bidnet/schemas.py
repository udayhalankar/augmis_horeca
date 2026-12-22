import uuid
from decimal import Decimal
from datetime import date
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


class SettingsInput(Versioned):
    checks: list[str] = Field(max_length=20)
    mode: Literal['penalty', 'exclude'] = 'penalty'
    penalty: int = 30
    quantity_tolerance: int | None = None   # % each awarded quantity may move at the bid price
    extras_cap: int | None = None           # % of the awarded items' value that agreed extras may add


class DocumentReview(Versioned):
    decision: Literal['verify', 'reject']
    note: str = Field(default='', max_length=500)


class ContractTerms(BaseModel):
    doc_type: str = Field(default='contract', max_length=20)
    delivery_terms: str = Field(default='FOR destination', max_length=40)
    discount: Decimal = Decimal(0)
    scope: str = Field(default='', max_length=4000)
    conditions: str = Field(default='', max_length=8000)
    effective_on: str = Field(default='', max_length=20)
    deliver_to: str = Field(default='', max_length=300)
    delivery: str = Field(default='', max_length=500)
    payment: str = Field(default='', max_length=200)
    warranty: str = Field(default='', max_length=500)
    freight: Decimal = Decimal(0)
    other_charges: Decimal = Decimal(0)


class ContractLine(BaseModel):
    source_line_id: uuid.UUID | None = None   # awarded line; empty for an extra item from the item master
    line_id: str = Field(default='', max_length=40)
    product_id: uuid.UUID | None = None
    description: str = Field(default='', max_length=500)
    quantity: Decimal
    unit_price: Decimal | None = None          # awarded lines: must equal the bid price (prices are locked)
    target_price: Decimal | None = None        # extras: optional price the buyer hopes for; the supplier quotes


class ContractEdit(Versioned):
    lines: list[ContractLine] = Field(max_length=500)
    label: str = Field(default='', max_length=200)
    change_reason: str = Field(default='', max_length=2000)


class StepDecision(Versioned):
    step_id: uuid.UUID
    action: Literal['approve', 'reject', 'changes']
    comment: str = Field(default='', max_length=2000)


class SendContract(Versioned):
    respond_in_days: int | None = None   # empty: the auction rules' default


class NextBidder(Versioned):
    supplier_id: uuid.UUID
    justification: str = Field(default='', max_length=2000)


class NewEvent(Versioned):
    justification: str = Field(default='', max_length=2000)


class Withdraw(Versioned):
    reason: str = Field(default='', max_length=2000)


class DeviationInput(BaseModel):
    kind: Literal['withdrawn_after_award', 'other']
    note: str = Field(default='', max_length=2000)


class DeviationWithdraw(Versioned):
    reason: str = Field(default='', max_length=2000)


class DepositInput(BaseModel):
    supplier_id: uuid.UUID
    amount: Decimal = Field(max_digits=18, decimal_places=2)
    reference: str = Field(default='', max_length=200)
    received_on: date
    note: str = Field(default='', max_length=1000)


class DepositUpdate(Versioned):
    status: Literal['received', 'refunded', 'forfeit_recorded']
    note: str = Field(default='', max_length=1000)


class CompanyRules(Versioned):
    rules: dict[str, dict] = Field(default_factory=dict)   # {key: {value, min, max, locked}}


class BuyerRulesInput(Versioned):
    values: dict[str, object] = Field(default_factory=dict)


class QuoteAnswer(BaseModel):
    line_id: str = Field(max_length=40)
    decision: Literal['quote', 'decline']
    unit_price: Decimal | None = None
    note: str = Field(default='', max_length=500)


class QuoteInput(Versioned):
    lines: list[QuoteAnswer] = Field(max_length=100)


class QuoteChoice(BaseModel):
    line_id: str = Field(max_length=40)
    action: Literal['accept', 'drop']


class QuoteDecision(Versioned):
    lines: list[QuoteChoice] = Field(max_length=100)


class SignCodeRequest(BaseModel):
    channel: Literal['email', 'sms'] = 'email'


class CaseCreate(BaseModel):
    kind: Literal['clarification', 'technical', 'dispute']
    subject: str = Field(max_length=300)
    tag: str = Field(default='', max_length=30)
    body: str = Field(max_length=8000)
    auction_id: uuid.UUID | None = None
    contract_id: uuid.UUID | None = None
    supplier_id: uuid.UUID | None = None


class Message(Versioned):
    body: str = Field(max_length=8000)
    internal: bool = False


class Reopen(Versioned):
    reason: str = Field(max_length=2000)


class Escalate(Versioned):
    user_id: uuid.UUID
    note: str = Field(max_length=2000)


class CaseTag(Versioned):
    tag: str = Field(default='', max_length=30)
    priority: Literal['normal', 'high'] = 'normal'


class ChangeRequest(Versioned):
    change: str = Field(max_length=2000)


class ChainStep(BaseModel):
    name: str = Field(max_length=120)
    lane: str = Field(max_length=40)
    kind: Literal['review', 'approval'] = 'review'
    parallel: bool = False
    assignee_id: uuid.UUID | None = None   # only this person may decide the step
    mandatory: bool = False                # the stage cannot finish without this step's approval
    rule: Literal['all', 'min'] = 'all'    # for the stage this step starts: all must approve, or at least min_approvals
    min_approvals: int = Field(default=0, ge=0, le=20)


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
