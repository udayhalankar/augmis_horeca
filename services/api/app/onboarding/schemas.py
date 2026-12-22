from datetime import date
from typing import Literal
from uuid import UUID
from pydantic import EmailStr, Field, model_validator
from app.masters.schemas import Input, Address
from app.wms.schemas import Command, Version

DocumentKind = Literal['pan','gst','registration','bank_proof','compliance','catalogue']
class Start(Input):
    receipt_key: str = Field(pattern=r'^[a-f0-9]{64}$')
    invite: str = Field(default='', max_length=64)   # the supplier invitation this registration came from, if any
class Details(Input):
    business_name: str = Field(min_length=2,max_length=200)
    legal_name: str = Field(min_length=2,max_length=200)
    registration_number: str = Field(min_length=1,max_length=100)
    pan: str = Field(pattern=r'^[A-Z]{5}[0-9]{4}[A-Z]$')
    gst_registered: bool = True
    gstin: str = Field(default='',pattern=r'^([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9])?$')
    tax_declaration: str = Field(default='',max_length=1000)
    address: Address
    contact_name: str = Field(min_length=2,max_length=150)
    email: EmailStr
    phone: str = Field(min_length=5,max_length=40)
    category_ids: list[UUID] = Field(min_length=1,max_length=50)
    lead_time_days: int = Field(default=0,ge=0,le=3650)
    bank_name: str = Field(min_length=2,max_length=150)
    account_holder: str = Field(min_length=2,max_length=150)
    ifsc: str = Field(pattern=r'^[A-Z]{4}0[A-Z0-9]{6}$')
    bank_account: str | None = Field(default=None,min_length=5,max_length=64,pattern=r'^[A-Za-z0-9 -]+$')
    @model_validator(mode='after')
    def coherent(self):
        if self.gst_registered and (not self.gstin or self.gstin[2:12] != self.pan):raise ValueError('Supply a GSTIN matching the PAN.')
        if not self.gst_registered and (self.gstin or not self.tax_declaration):raise ValueError('Explain GST non-registration and leave GSTIN blank.')
        if not self.address.line1 or not self.address.city or not self.address.country:raise ValueError('Supply the registered address, city and country.')
        if len(set(self.category_ids)) != len(self.category_ids):raise ValueError('Choose each category once.')
        return self
class Edit(Details):
    version: int = Field(ge=1)
class PublicVersion(Input):
    version: int = Field(ge=1)
class SettingsInput(Command):
    slug: str = Field(min_length=3,max_length=60,pattern=r'^[a-z0-9]+(?:-[a-z0-9]+)*$')
    is_enabled: bool = False
    title: str = Field(min_length=2,max_length=200)
    validity_days: int = Field(default=365,ge=1,le=1095)
    alert_days: int = Field(default=30,ge=1,le=180)
    version: int | None = Field(default=None,ge=1)
class Review(Version):
    decision: Literal['accept','changes_requested','reject'] = 'accept'
    evidence_reference: str = Field(min_length=3,max_length=300,description='Independent company/contact/bank verification evidence; omit account numbers.')
class Verification(Version):
    decision: Literal['verified','rejected']
class Approval(Version):
    valid_until: date
class Link(Version):
    supplier_id: UUID = Field(json_schema_extra={'reference':'suppliers'})
class Renewal(Version):
    receipt_key: str = Field(pattern=r'^[a-f0-9]{64}$')
