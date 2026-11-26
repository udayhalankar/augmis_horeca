from datetime import datetime, date
from decimal import Decimal
from typing import Literal
from uuid import UUID
from pydantic import Field, model_validator
from app.masters.schemas import Input
from app.logistics.schemas import Command, Version

class Step(Input):
    role: str = Field(default='', max_length=60)
    hours: int = Field(default=24, ge=1, le=720)
    escalation_role: str = Field(default='', max_length=60)

class MatrixInput(Command):
    version: int | None = Field(default=None, ge=1)
    name: str = Field(min_length=3, max_length=150)
    is_active: bool = True
    priority: int = Field(default=100, ge=0, le=9999)
    module: str = Field(default='*', max_length=30)
    approval_type: str = Field(default='*', max_length=40)
    minimum_amount: Decimal = Field(default=Decimal(0), ge=0, le=999999999999, decimal_places=4)
    maximum_amount: Decimal | None = Field(default=None, ge=0, le=999999999999, decimal_places=4)
    minimum_percentage: Decimal = Field(default=Decimal(0), ge=0, le=1000000, decimal_places=4)
    maximum_percentage: Decimal = Field(default=Decimal(1000000), ge=0, le=1000000, decimal_places=4)
    territory_id: UUID | None = None
    steps: list[Step] = Field(min_length=1, max_length=10)

    @model_validator(mode='after')
    def ranges(self):
        if self.maximum_amount is not None and self.maximum_amount < self.minimum_amount:raise ValueError('Maximum amount must cover the minimum.')
        if self.maximum_percentage < self.minimum_percentage:raise ValueError('Maximum percentage must cover the minimum.')
        return self

class Decision(Version):
    action: Literal['approve','reject','clarify','respond','escalate']
    note: str = Field(min_length=3, max_length=4000)
    reference: str = Field(default='', max_length=200)
    valid_until: date | None = None

class DelegationInput(Command):
    delegate_id: UUID
    approval_type: str = Field(default='*', max_length=40)
    starts_at: datetime
    ends_at: datetime
    note: str = Field(min_length=3, max_length=2000)

    @model_validator(mode='after')
    def dates(self):
        if not self.starts_at.tzinfo or not self.ends_at.tzinfo:raise ValueError('Use timezone-aware dates.')
        if self.ends_at <= self.starts_at or (self.ends_at-self.starts_at).total_seconds()>90*86400:raise ValueError('Delegation must last no more than 90 days.')
        return self

class ProposalInput(Command):
    kind: Literal['price','price_list_price','customer_price','credit_limit']
    target_id: UUID
    target_version: int = Field(ge=1)
    value: Decimal = Field(ge=0, le=999999999999, decimal_places=4, allow_inf_nan=False)
    reason: str = Field(min_length=5, max_length=2000)
