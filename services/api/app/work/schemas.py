import uuid
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field, field_validator

class Command(BaseModel):
    command_id: uuid.UUID

class TaskInput(Command):
    title: str = Field(min_length=3, max_length=240)
    description: str = Field(min_length=3, max_length=4000)
    assigned_to: uuid.UUID
    due_at: datetime
    priority: Literal['normal', 'high', 'urgent'] = 'normal'
    @field_validator('due_at')
    @classmethod
    def zoned(cls, value):
        if value.tzinfo is None: raise ValueError('Include the time zone.')
        return value

class Action(Command):
    version: int = Field(ge=1)
    action: Literal['start', 'complete', 'cancel', 'reopen', 'assign', 'reschedule', 'comment', 'escalate']
    note: str = Field(min_length=3, max_length=4000)
    assigned_to: uuid.UUID | None = None
    due_at: datetime | None = None
    @field_validator('due_at')
    @classmethod
    def zoned(cls, value):
        if value is not None and value.tzinfo is None: raise ValueError('Include the time zone.')
        return value

class RuleInput(Command):
    version: int = Field(ge=1)
    enabled: bool
    role: str = Field(min_length=1, max_length=60)
    escalation_role: str = Field(min_length=1, max_length=60)
    due_hours: int = Field(ge=1, le=720)
    escalation_hours: int = Field(ge=1, le=720)
    lead_days: int = Field(ge=0, le=365)
    email_enabled: bool
