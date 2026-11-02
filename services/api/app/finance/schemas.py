from datetime import date
from decimal import Decimal
from uuid import UUID
from typing import Annotated,Literal
from pydantic import Field,model_validator
from app.masters.schemas import Input
from app.logistics.schemas import Command,Version
from app.procurement.schemas import Payment
Money=Annotated[Decimal,Field(ge=0,le=999999999999,max_digits=18,decimal_places=4,allow_inf_nan=False)]
Positive=Annotated[Decimal,Field(gt=0,le=999999999999,max_digits=18,decimal_places=4,allow_inf_nan=False)]
Signed=Annotated[Decimal,Field(ge=-999999999999,le=999999999999,max_digits=18,decimal_places=4,allow_inf_nan=False)]
def ref(name,default=...):return Field(default=default,json_schema_extra={'reference':'fin-'+name})
class Activate(Command):
    reference:str=Field(min_length=1,max_length=200)
class OpeningPayment(Command):
    invoice_id:UUID=ref('supplier-invoices')
    bank_account_id:UUID=ref('banks')
    amount:Positive
    paid_on:date
    reference:str=Field(min_length=1,max_length=160)
class FinanceBank(Command):
    code:str=Field(min_length=1,max_length=40,pattern=r'^[A-Za-z0-9-]+$')
    name:str=Field(min_length=1,max_length=160)
    kind:Literal['bank','cash']='bank'
    account_last4:str=Field(default='',max_length=4,pattern=r'^([0-9]{4})?$')
    opening_balance:Signed=Decimal(0)
    overdraft_limit:Money=Decimal(0)
    reference:str=Field(min_length=1,max_length=200)
class Receipt(Command):
    customer_id:UUID=ref('customers')
    bank_account_id:UUID=ref('banks')
    amount:Positive
    posted_on:date
    reference:str=Field(min_length=1,max_length=160)
class AllocationLine(Input):
    invoice_id:UUID=ref('customer-invoices')
    amount:Positive
class Allocate(Version):
    lines:list[AllocationLine]=Field(min_length=1,max_length=100)
    reference:str=Field(min_length=1,max_length=200)
class NoteLine(Input):
    line_key:str=Field(min_length=1,max_length=100)
    quantity:Annotated[Decimal,Field(gt=0,le=999999999999,decimal_places=6,allow_inf_nan=False)]|None=None
    base_quantity:Annotated[Decimal,Field(gt=0,le=999999999999,decimal_places=6,allow_inf_nan=False)]|None=None
    @model_validator(mode='after')
    def one_quantity(self):
        if (self.quantity is None)==(self.base_quantity is None):raise ValueError('Enter exactly one invoice or base UOM quantity.')
        return self
class CreditNote(Command):
    invoice_id:UUID=ref('customer-invoices')
    lines:list[NoteLine]=Field(min_length=1,max_length=200)
    reference:str=Field(min_length=1,max_length=200)
class DebitNote(Command):
    invoice_id:UUID=ref('supplier-invoices')
    amount:Positive
    tax:Money=Decimal(0)
    reference:str=Field(min_length=1,max_length=200,description='Supplier credit-note/dispute evidence reference')
class Refund(Command):
    credit_id:UUID=ref('available-customer-credits')
    bank_account_id:UUID=ref('banks')
    amount:Positive
    posted_on:date
    reference:str=Field(min_length=1,max_length=160)
class FinancePayment(Payment):
    bank_account_id:UUID=ref('banks')
class FinanceReview(Version):
    decision:Literal['approve','reject']
    reference:str=Field(min_length=1,max_length=200)
class TaxReview(Version):
    place_of_supply:str=Field(pattern=r'^[0-9]{2}$')
    reference:str=Field(min_length=1,max_length=200)
    itc_eligible:bool=False
class Transfer(Command):
    source_account_id:UUID=ref('banks')
    target_account_id:UUID=ref('banks')
    amount:Positive
    posted_on:date
    reference:str=Field(min_length=1,max_length=200)
class AssignBank(Command):
    document_id:UUID=ref('unmapped-settlements')
    bank_account_id:UUID=ref('banks')
    reference:str=Field(min_length=1,max_length=200)
class StatementLine(Input):
    booked_on:date
    transaction_reference:str=Field(min_length=1,max_length=160)
    amount:Signed=Field(description='Positive for bank credits/inflows; negative for bank debits/outflows')
class ImportStatement(Command):
    bank_account_id:UUID=ref('banks')
    starts_on:date
    ends_on:date
    opening_balance:Signed
    closing_balance:Signed
    reference:str=Field(min_length=1,max_length=160)
    lines:list[StatementLine]=Field(default_factory=list,max_length=1000)
class MatchBank(Command):
    bank_line_id:UUID=ref('unmatched-bank-lines')
    entry_ids:list[UUID]=Field(min_length=1,max_length=100,json_schema_extra={'reference':'fin-unmatched-book-lines','multiple':True})
    reference:str=Field(min_length=1,max_length=200)
class BankCharge(Command):
    bank_line_id:UUID=ref('unmatched-bank-lines')
    reference:str=Field(min_length=1,max_length=200)
class CloseStatement(Version):
    reference:str=Field(min_length=1,max_length=200)

class CreditControl(Version):
    customer_id:UUID=ref('customers')
    credit_limit:Money
    status:Literal['active','blocked']
    reference:str=Field(min_length=1,max_length=200)
