"""Balanced postings and immutable source-linked documents; callers hold the company lock."""
import re,uuid
from datetime import date
from decimal import Decimal as D,ROUND_HALF_UP
from sqlalchemy import select,func
from app.core.security import fail
from app.db.models import utcnow
from app.admin.models import CompanySettings,FinancialYear
from app.masters import models as master
from app.masters.service import company_record,allocate_number,check_version
from app.sales import common as c
from . import models as m
ZERO=D(0)
AR_DEBITS={'customer_invoice','opening_ar','refund'}
AR_CREDITS={'receipt','credit_note','legacy_coverage'}
AP_DEBITS={'payment','debit_note'}
AP_CREDITS={'supplier_invoice','opening_ap'}
NAMES={'AR':'Accounts receivable','AP':'Accounts payable','STOCK':'Warehouse inventory','TRANSIT':'Goods on delivery vehicles','GRNI':'Goods received not invoiced','COGS':'Cost of goods sold','SALES':'Sales revenue','GST_OUTPUT':'Output GST','GST_INPUT_PENDING':'Input GST awaiting verification','GST_INPUT':'Eligible input GST','TAX_EXPENSE':'Non-recoverable tax','VARIANCE':'Purchase / stock variance','FREIGHT':'Freight expense','BANK':'Cash and bank','SETTLEMENT_CLEARING':'Unassigned settlements','OPENING':'Opening balance equity','BANK_FEES':'Bank charges','INTEREST':'Interest income'}
NAMES['NONSTOCK_EXPENSE']='Non-stock goods and services expense'
NAMES['SUPPLIER_RETURN']='Returned goods awaiting supplier settlement'

def own(db,model,ident,user):return company_record(db,model,ident,user.company_id)
def control(db,user,required=True):
    row=db.get(m.Control,user.company_id)
    if required and not row:fail(409,'finance_setup_required','Activate Finance after verifying opening balances and the financial year.')
    if row and row.currency!=db.get(CompanySettings,user.company_id).currency:fail(409,'finance_currency_locked','Finance currency cannot change after activation.')
    return row

def money(db,user,value):
    places=db.get(CompanySettings,user.company_id).tax_rounding_places
    return D(str(value)).quantize(D(1).scaleb(-places),rounding=ROUND_HALF_UP)
def exact(db,user,value):
    if money(db,user,value)!=D(value):fail(422,'finance_precision','Use company currency precision for monetary amounts.')
    return D(value)
def period(db,user,day):
    active=control(db,user)
    from zoneinfo import ZoneInfo
    if day<active.started_at.astimezone(ZoneInfo(db.get(CompanySettings,user.company_id).timezone)).date():fail(409,'pre_activation_posting','Post corrections on or after Finance activation. Opening balances already cover prior activity.')
    if day>c.today(db,user):fail(422,'future_posting','A completed transaction cannot be posted in the future.')
    rows=list(db.scalars(select(FinancialYear).where(FinancialYear.company_id==user.company_id,FinancialYear.start_date<=day,FinancialYear.end_date>=day)))
    if len(rows)!=1 or rows[0].is_closed:fail(409,'financial_period_closed','Choose a date in one open, non-overlapping financial year.')
    return rows[0]
def event(db,user,kind,row=None,data=None):
    db.add(m.Event(company_id=user.company_id,kind=kind,document_id=row.id if row else None,actor_id=user.id,data=c.encode(data or {})));db.flush()
    if row and kind=='receipt.posted':
        from app.business_events.service import emit
        emit(db,user,'receipt.posted','customer_receipt',row.id,{'reference':row.code,'customer_id':row.customer_id},'receipt-posted:'+str(row.id))
def new(db,user,kind,day=None,**values):
    row=m.Document(company_id=user.company_id,code='PENDING-'+uuid.uuid4().hex[:16],kind=kind,status='pending_approval',version=1,
        posted_on=day or c.today(db,user),currency=control(db,user).currency,created_by=user.id,**values)
    db.add(row);db.flush();return row

def leg(code,amount,**values):
    amount=D(amount)
    return {'account_code':code,'debit':max(amount,ZERO),'credit':max(-amount,ZERO),**values}
def balance(db,user,code,bank_id=None,party_id=None,as_of=None):
    stmt=select(func.coalesce(func.sum(m.Entry.debit-m.Entry.credit),0)).join(m.Journal,m.Journal.id==m.Entry.journal_id).where(m.Entry.company_id==user.company_id,m.Entry.account_code==code)
    if bank_id:stmt=stmt.where(m.Entry.bank_account_id==bank_id)
    if party_id:stmt=stmt.where((m.Entry.customer_id==party_id) if code=='AR' else (m.Entry.supplier_id==party_id))
    if as_of:stmt=stmt.where(m.Journal.posted_on<=as_of)
    return db.scalar(stmt)
def bank(db,ident,user):
    row=own(db,m.BankAccount,ident,user)
    if not row.is_active or row.currency!=control(db,user).currency:fail(409,'bank_unavailable','Use an active cash/bank account in company currency.')
    return row

def journal(db,user,key,day,legs,reference,document=None,data=None,check_bank=True):
    existing=db.scalar(select(m.Journal).where(m.Journal.company_id==user.company_id,m.Journal.source_key==key))
    if existing:return existing
    fy=period(db,user,day);legs=[r for r in legs if r['debit'] or r['credit']]
    debit=sum((r['debit'] for r in legs),ZERO);credit=sum((r['credit'] for r in legs),ZERO)
    if debit>D('999999999999999999999999.9999'):fail(422,'journal_amount_limit','This posting exceeds the supported accounting amount limit.')
    if debit!=credit:fail(500,'unbalanced_journal','The accounting source did not produce a balanced posting.')
    if not debit:return None
    changes={}
    for row in legs:
        if row['account_code']=='BANK':changes[row['bank_account_id']]=changes.get(row['bank_account_id'],ZERO)+row['debit']-row['credit']
        if row['account_code']=='AR' and not row.get('customer_id') or row['account_code']=='AP' and not row.get('supplier_id'):fail(500,'party_required','A control-account posting needs its canonical party.')
    for ident,change in changes.items():
        account=bank(db,ident,user)
        closed=db.scalar(select(func.max(m.Statement.ends_on)).where(m.Statement.company_id==user.company_id,m.Statement.bank_account_id==ident,m.Statement.status=='closed'))
        if closed and day<=closed:fail(409,'bank_period_reconciled','This bank period is closed. Record corrections in an open period.')
        if check_bank and change<0 and balance(db,user,'BANK',ident)+change < -account.overdraft_limit:fail(409,'insufficient_cash','The cash/bank balance and approved overdraft do not cover this payment.')
    row=m.Journal(company_id=user.company_id,source_key=key,document_id=document.id if document else None,posted_on=day,financial_year_id=fy.id,currency=control(db,user).currency,total=debit,reference=reference,actor_id=user.id,data=c.encode(data or {}))
    db.add(row);db.flush()
    for value in legs:db.add(m.Entry(company_id=user.company_id,journal_id=row.id,**value))
    db.flush();return row

def incoming(db,row):return db.scalar(select(func.coalesce(func.sum(m.Allocation.amount),0)).where(m.Allocation.company_id==row.company_id,m.Allocation.debit_id==row.id))
def used(db,row):return db.scalar(select(func.coalesce(func.sum(m.Allocation.amount),0)).where(m.Allocation.company_id==row.company_id,m.Allocation.credit_id==row.id))
def outstanding(db,row):return max(ZERO,row.amount-incoming(db,row)) if row.status=='posted' else row.amount
def available(db,row):return max(ZERO,row.amount-used(db,row)) if row.status=='posted' else ZERO

def allocate(db,user,credit,debit,amount,reference,key):
    period(db,user,c.today(db,user))
    amount=exact(db,user,amount)
    if amount<=0 or credit.status!='posted' or debit.status!='posted':fail(409,'allocation_state','Allocate positive amounts between posted documents.')
    ar=credit.kind in AR_CREDITS and debit.kind in {'customer_invoice','opening_ar','refund'} and credit.customer_id and credit.customer_id==debit.customer_id
    ap=credit.kind in AP_CREDITS and debit.kind in AP_DEBITS and credit.supplier_id and credit.supplier_id==debit.supplier_id
    # For AP the invoice is the credit; payment/debit note is the debit.
    if not ar and not ap or credit.currency!=debit.currency:fail(422,'allocation_party','Allocate within the same customer/supplier and currency.')
    if amount>available(db,credit) or amount>outstanding(db,debit):fail(409,'allocation_balance','The unapplied or outstanding balance changed. Refresh before allocating.')
    db.add(m.Allocation(company_id=user.company_id,source_key=key,credit_id=credit.id,debit_id=debit.id,amount=amount,posted_on=c.today(db,user),actor_id=user.id,reference=reference))
    credit.version+=1;debit.version+=1;db.flush();event(db,user,'allocation.posted',credit,{'invoice_or_debit_id':debit.id,'amount':amount,'reference':reference})

def output(db,row,user):
    result={key:getattr(row,key) for key in ('id','code','kind','status','version','posted_on','due_on','currency','customer_id','supplier_id','transporter_id','bank_account_id','parent_id','source_kind','source_id','amount','net','tax','reference','note','created_by','reviewed_by','data','created_at')}
    party=own(db,master.Customer,row.customer_id,user) if row.customer_id else own(db,master.Supplier,row.supplier_id,user) if row.supplier_id else None
    result['party_name']=party.name if party else ''
    result['outstanding']=outstanding(db,row) if row.kind in AR_DEBITS|AP_DEBITS else available(db,row)
    result['unallocated']=available(db,row) if row.kind in AR_CREDITS|AP_CREDITS else ZERO
    result['settlement_status']='paid' if not result['outstanding'] else 'part_paid' if result['outstanding']<row.amount else 'open'
    result['allocations']=[{key:getattr(a,key) for key in ('id','credit_id','debit_id','amount','posted_on','reference')} for a in db.scalars(select(m.Allocation).where(m.Allocation.company_id==user.company_id,(m.Allocation.credit_id==row.id)|(m.Allocation.debit_id==row.id)))]
    result['history']=[{'kind':e.kind,'data':e.data,'at':e.created_at} for e in db.scalars(select(m.Event).where(m.Event.company_id==user.company_id,m.Event.document_id==row.id).order_by(m.Event.created_at,m.Event.id))]
    assessment=db.scalar(select(m.TaxAssessment).where(m.TaxAssessment.company_id==user.company_id,m.TaxAssessment.document_id==row.id))
    result['tax_assessment']=c.encode({'place_of_supply':assessment.place_of_supply,'itc_eligible':assessment.itc_eligible,'reference':assessment.reference,'verified_at':assessment.created_at}) if assessment else None
    return c.encode(result)

def finish_number(db,row,user):
    types={'customer_invoice':'INVOICE','receipt':'RECEIPT','credit_note':'CREDIT_NOTE','debit_note':'DEBIT_NOTE','refund':'REFUND','supplier_invoice':'AP','payment':'PAYMENT'}
    row.code=allocate_number(db,user.company_id,types.get(row.kind,'FIN'))
    if row.kind in ('customer_invoice','credit_note') and (len(row.code)>16 or not re.fullmatch(r'[A-Za-z0-9/-]+',row.code)):fail(422,'gst_document_number','Configure an invoice/credit-note sequence using letters, digits, / or -, no more than 16 characters.')

def tax_split(db,user,tax,state,issuer_state=None):
    tax=D(tax);company=db.get(CompanySettings,user.company_id)
    if not tax:return {'cgst':'0','sgst':'0','igst':'0','unclassified':'0'}
    issuer_state=issuer_state if issuer_state is not None else company.state_code
    if not state or not issuer_state:return {'cgst':'0','sgst':'0','igst':'0','unclassified':str(tax)}
    if state==issuer_state:
        half=money(db,user,tax/2);return {'cgst':str(half),'sgst':str(tax-half),'igst':'0','unclassified':'0'}
    return {'cgst':'0','sgst':'0','igst':str(tax),'unclassified':'0'}
