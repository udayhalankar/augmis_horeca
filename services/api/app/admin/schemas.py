from datetime import date
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import EmailStr, Field, model_validator
from app.masters.schemas import Address, Input


class RoleInput(Input):
    code: str = Field(min_length=1, max_length=60, pattern=r'^[a-z][a-z0-9_]*$')
    name: str = Field(min_length=1, max_length=100)
    permissions: list[str] = Field(min_length=1, max_length=200)
    version: int | None = Field(default=None, ge=1)


class UserInput(Input):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=150)
    is_active: bool = True
    role_ids: list[UUID] = Field(min_length=1, max_length=30)
    password: str | None = Field(default=None, min_length=12, max_length=128)
    version: int | None = Field(default=None, ge=1)


class SequenceInput(Input):
    prefix: str = Field(max_length=30, pattern=r'^[A-Za-z0-9_./-]*$')
    padding: int = Field(default=5, ge=1, le=12)
    next_value: int = Field(ge=1, le=2000000000)
    is_active: bool = True
    version: int = Field(ge=1)


class FinancialYearInput(Input):
    name: str = Field(min_length=1, max_length=60)
    start_date: date
    end_date: date
    is_closed: bool = False
    version: int | None = Field(default=None, ge=1)

    @model_validator(mode='after')
    def dates(self):
        if self.start_date >= self.end_date or (self.end_date - self.start_date).days > 550:
            raise ValueError('Choose an end date after the start date, within 550 days.')
        return self


class SettingsInput(Input):
    company_name: str = Field(min_length=1, max_length=200)
    legal_name: str = Field(default='', max_length=200)
    gstin: str = Field(default='', pattern=r'^([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9])?$')
    pan: str = Field(default='', pattern=r'^([A-Z]{5}[0-9]{4}[A-Z])?$')
    address: Address = Field(default_factory=Address)
    phone: str = Field(default='', max_length=40)
    email: EmailStr | Literal[''] = ''
    currency: str = Field(default='INR', pattern=r'^[A-Z]{3}$')
    timezone: str = Field(default='Asia/Kolkata', max_length=60)
    gst_enabled: bool = True
    state_code: str = Field(default='', max_length=10)
    tax_rounding_places: int = Field(default=2, ge=0, le=4)
    current_financial_year_id: UUID | None = None
    version: int = Field(ge=1)

    @model_validator(mode='after')
    def valid_timezone(self):
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError('Use an IANA timezone such as Asia/Kolkata.')
        return self
