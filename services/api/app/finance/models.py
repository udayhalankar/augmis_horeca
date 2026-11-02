"""Company-scoped accounting facts; operational source records remain canonical."""
import uuid
from datetime import date,datetime
from decimal import Decimal
from sqlalchemy import Index,text,Boolean,CheckConstraint,Date,DateTime,ForeignKey,Numeric,String,Text,UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped,mapped_column
from app.db.models import Base,utcnow
from app.sales.models import Owned

class Control(Base):
    __tablename__='finance_controls'
    company_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('companies.id'),primary_key=True)
    started_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    currency:Mapped[str]=mapped_column(String(3))
    created_by:Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    reference:Mapped[str]=mapped_column(String(200))
    legacy_coverage:Mapped[dict]=mapped_column(JSONB,default=dict)

class BankAccount(Owned,Base):
    __tablename__='finance_bank_accounts'
    __table_args__=(UniqueConstraint('company_id','code'),CheckConstraint('overdraft_limit>=0',name='ck_bank_overdraft'))
    code:Mapped[str]=mapped_column(String(40))
    name:Mapped[str]=mapped_column(String(160))
    kind:Mapped[str]=mapped_column(String(10))
    currency:Mapped[str]=mapped_column(String(3))
    account_last4:Mapped[str]=mapped_column(String(4),default='')
    overdraft_limit:Mapped[Decimal]=mapped_column(Numeric(28,4),default=0)
    is_active:Mapped[bool]=mapped_column(Boolean,default=True)
    version:Mapped[int]=mapped_column(default=1)

class Document(Owned,Base):
    __tablename__='finance_documents'
    __table_args__=(UniqueConstraint('company_id','code'),UniqueConstraint('company_id','source_key'),UniqueConstraint('company_id','kind','external_key'),CheckConstraint('amount>=0 AND tax>=0 AND net>=0',name='ck_finance_document_amounts'))
    code:Mapped[str]=mapped_column(String(60))
    kind:Mapped[str]=mapped_column(String(30),index=True)
    status:Mapped[str]=mapped_column(String(24),index=True)
    version:Mapped[int]=mapped_column(default=1)
    posted_on:Mapped[date]=mapped_column(Date,index=True)
    due_on:Mapped[date|None]=mapped_column(Date)
    currency:Mapped[str]=mapped_column(String(3))
    customer_id:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('customers.id'),index=True)
    supplier_id:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('suppliers.id'),index=True)
    transporter_id:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('transporters.id'))
    bank_account_id:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('finance_bank_accounts.id'))
    parent_id:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('finance_documents.id'),index=True)
    source_key:Mapped[str|None]=mapped_column(String(160))
    source_kind:Mapped[str]=mapped_column(String(40),default='manual')
    source_id:Mapped[uuid.UUID|None]
    external_key:Mapped[str|None]=mapped_column(String(240))
    amount:Mapped[Decimal]=mapped_column(Numeric(28,4),default=0)
    net:Mapped[Decimal]=mapped_column(Numeric(28,4),default=0)
    tax:Mapped[Decimal]=mapped_column(Numeric(28,4),default=0)
    reference:Mapped[str]=mapped_column(String(200),default='')
    note:Mapped[str]=mapped_column(Text,default='')
    created_by:Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    reviewed_by:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('users.id'))
    data:Mapped[dict]=mapped_column(JSONB,default=dict)

class Journal(Owned,Base):
    __tablename__='finance_journals'
    __table_args__=(UniqueConstraint('company_id','source_key'),CheckConstraint('total>0',name='ck_journal_total'))
    source_key:Mapped[str]=mapped_column(String(180))
    document_id:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('finance_documents.id'),index=True)
    posted_on:Mapped[date]=mapped_column(Date,index=True)
    financial_year_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('financial_years.id'))
    currency:Mapped[str]=mapped_column(String(3))
    total:Mapped[Decimal]=mapped_column(Numeric(28,4))
    reference:Mapped[str]=mapped_column(String(200))
    actor_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    data:Mapped[dict]=mapped_column(JSONB,default=dict)

class Entry(Owned,Base):
    __tablename__='finance_entries'
    __table_args__=(CheckConstraint('debit>=0 AND credit>=0 AND ((debit>0 AND credit=0) OR (credit>0 AND debit=0))',name='ck_finance_entry_leg'),)
    journal_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('finance_journals.id'),index=True)
    account_code:Mapped[str]=mapped_column(String(40),index=True)
    bank_account_id:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('finance_bank_accounts.id'),index=True)
    customer_id:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('customers.id'),index=True)
    supplier_id:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('suppliers.id'),index=True)
    debit:Mapped[Decimal]=mapped_column(Numeric(28,4),default=0)
    credit:Mapped[Decimal]=mapped_column(Numeric(28,4),default=0)
    reconcilable:Mapped[bool]=mapped_column(Boolean,default=False)

class Allocation(Owned,Base):
    __tablename__='finance_allocations'
    __table_args__=(CheckConstraint('amount>0',name='ck_allocation_amount'),UniqueConstraint('company_id','source_key'))
    source_key:Mapped[str]
    credit_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('finance_documents.id'),index=True)
    debit_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('finance_documents.id'),index=True)
    amount:Mapped[Decimal]=mapped_column(Numeric(28,4))
    posted_on:Mapped[date]=mapped_column(Date)
    actor_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    reference:Mapped[str]=mapped_column(String(200))

class PaymentFunding(Owned,Base):
    __tablename__='finance_payment_funding'
    __table_args__=(UniqueConstraint('payment_id'),)
    payment_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('procurement_documents.id'))
    bank_account_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('finance_bank_accounts.id'))

class Statement(Owned,Base):
    __tablename__='finance_bank_statements'
    __table_args__=(UniqueConstraint('company_id','bank_account_id','reference'),CheckConstraint('ends_on>=starts_on',name='ck_statement_period'))
    bank_account_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('finance_bank_accounts.id'),index=True)
    starts_on:Mapped[date]=mapped_column(Date)
    ends_on:Mapped[date]=mapped_column(Date)
    opening_balance:Mapped[Decimal]=mapped_column(Numeric(28,4))
    closing_balance:Mapped[Decimal]=mapped_column(Numeric(28,4))
    reference:Mapped[str]=mapped_column(String(160))
    status:Mapped[str]=mapped_column(String(20),default='open')
    version:Mapped[int]=mapped_column(default=1)
    created_by:Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    reviewed_by:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('users.id'))

class BankLine(Owned,Base):
    __tablename__='finance_bank_lines'
    __table_args__=(UniqueConstraint('company_id','bank_account_id','transaction_reference'),CheckConstraint('amount<>0',name='ck_bank_line_amount'))
    statement_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('finance_bank_statements.id'),index=True)
    bank_account_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('finance_bank_accounts.id'))
    booked_on:Mapped[date]=mapped_column(Date)
    transaction_reference:Mapped[str]=mapped_column(String(160))
    amount:Mapped[Decimal]=mapped_column(Numeric(28,4))

class Reconciliation(Owned,Base):
    __tablename__='finance_bank_matches'
    __table_args__=(Index('uq_active_bank_entry','entry_id',unique=True,postgresql_where=text('is_active')),)
    is_active:Mapped[bool]=mapped_column(Boolean,default=True)
    bank_line_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('finance_bank_lines.id'),index=True)
    entry_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('finance_entries.id'))
    actor_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    reference:Mapped[str]=mapped_column(String(200))

class Event(Owned,Base):
    __tablename__='finance_events'
    kind:Mapped[str]=mapped_column(String(60))
    document_id:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('finance_documents.id'),index=True)
    actor_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    data:Mapped[dict]=mapped_column(JSONB,default=dict)


class TaxAssessment(Owned,Base):
    __tablename__='finance_tax_assessments'
    __table_args__=(UniqueConstraint('document_id'),)
    document_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('finance_documents.id'))
    place_of_supply:Mapped[str]=mapped_column(String(2))
    itc_eligible:Mapped[bool]=mapped_column(Boolean)
    actor_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    reference:Mapped[str]=mapped_column(String(200))
