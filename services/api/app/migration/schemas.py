from datetime import date
from uuid import UUID
from decimal import Decimal
from typing import Annotated,Literal
from pydantic import Field
from app.logistics.schemas import Command,Version
from app.masters.schemas import Input
Money=Annotated[Decimal,Field(ge=0,max_digits=24,decimal_places=4,allow_inf_nan=False)]
class Expected(Input):
    stock_quantity:Money=Decimal(0)
    stock_value:Money=Decimal(0)
    ar:Money=Decimal(0)
    ap:Money=Decimal(0)
class CreateProject(Command):
    name:str=Field(min_length=1,max_length=160)
    reference:str=Field(min_length=1,max_length=160)
    cutover_on:date
    expected:Expected
class UpdateProject(CreateProject):
    version:int=Field(ge=1)
class Decision(Version):
    reference:str=Field(min_length=1,max_length=160)
class Commit(Version):pass
class Demo(Command):
    company_name:Literal['NexaHORECA India Demo']='NexaHORECA India Demo'
class OpeningPayment(Command):
    invoice_id:UUID=Field(json_schema_extra={'reference':'fin-supplier-invoices'})
    bank_account_id:UUID=Field(json_schema_extra={'reference':'fin-banks'})
    amount:Annotated[Decimal,Field(gt=0,max_digits=18,decimal_places=4,allow_inf_nan=False)]
    paid_on:date
    reference:str=Field(min_length=1,max_length=160)
