"""Read-only reports over accounting facts, never a second transaction store."""
from datetime import date
from decimal import Decimal as D
from sqlalchemy import select,func
from app.core.security import fail
from app.masters import models as master
from app.sales import common as c,models as sales
from . import models as m,posting as f

def rows(db,user):return select(m.Document).where(m.Document.company_id==user.company_id)

def customer_position(db,user,customer_id):
    day=c.today(db,user);outstanding=f.balance(db,user,'AR',party_id=customer_id)
    allocations=select(func.coalesce(func.sum(m.Allocation.amount),0)).where(m.Allocation.debit_id==m.Document.id,m.Allocation.company_id==user.company_id).correlate(m.Document).scalar_subquery()
    overdue=db.scalar(select(func.coalesce(func.sum(func.greatest(m.Document.amount-allocations,0)),0)).where(m.Document.company_id==user.company_id,m.Document.customer_id==customer_id,m.Document.kind.in_(['customer_invoice','opening_ar']),m.Document.status=='posted',m.Document.due_on<day))
    return {'outstanding':outstanding,'overdue':overdue,'as_of_date':day,'source_reference':'Live Finance ledger'}

def aging(db,user,side='ar',as_of=None):
    f.control(db,user)
    as_of=as_of or c.today(db,user)
    if as_of>c.today(db,user):fail(422,'aging_date','Choose today or an earlier date.')
    kinds=f.AR_DEBITS if side=='ar' else f.AP_CREDITS
    result=[]
    for row in db.scalars(rows(db,user).where(m.Document.kind.in_(kinds),m.Document.status=='posted',m.Document.posted_on<=as_of)):
        alloc=select(func.coalesce(func.sum(m.Allocation.amount),0)).where(m.Allocation.company_id==user.company_id,m.Allocation.posted_on<=as_of)
        alloc=alloc.where(m.Allocation.debit_id==row.id) if side=='ar' else alloc.where(m.Allocation.credit_id==row.id)
        amount=row.amount-db.scalar(alloc)
        if amount<=0:continue
        age=max(0,(as_of-(row.due_on or row.posted_on)).days)
        bucket='current' if age==0 else '1–30' if age<=30 else '31–60' if age<=60 else '61–90' if age<=90 else '90+'
        party=f.own(db,master.Customer if side=='ar' else master.Supplier,row.customer_id if side=='ar' else row.supplier_id,user)
        result.append({'id':row.id,'code':row.code,'party_id':party.id,'party_name':party.name,'posted_on':row.posted_on,'due_on':row.due_on,'amount':row.amount,'outstanding':amount,'days_overdue':age,'bucket':bucket,'currency':row.currency})
    return c.encode({'as_of':as_of,'side':side,'items':result,'total':sum((r['outstanding'] for r in result),f.ZERO)})

def statement(db,user,party_id,side,starts_on,ends_on):
    f.control(db,user)
    if ends_on<starts_on or (ends_on-starts_on).days>366:fail(422,'statement_period','Choose an ordered period of at most 366 days.')
    f.own(db,master.Customer if side=='ar' else master.Supplier,party_id,user)
    code='AR' if side=='ar' else 'AP';sign=D(1) if side=='ar' else D(-1)
    query=select(m.Entry,m.Journal).join(m.Journal,m.Entry.journal_id==m.Journal.id).where(m.Entry.company_id==user.company_id,m.Entry.account_code==code,(m.Entry.customer_id==party_id if side=='ar' else m.Entry.supplier_id==party_id),m.Journal.posted_on<=ends_on).order_by(m.Journal.posted_on,m.Journal.created_at,m.Entry.id)
    opening=f.ZERO;items=[];running=f.ZERO
    for entry,journal in db.execute(query):
        change=(entry.debit-entry.credit)*sign
        if journal.posted_on<starts_on:opening+=change;running+=change;continue
        running+=change
        doc=f.own(db,m.Document,journal.document_id,user) if journal.document_id else None
        items.append({'id':entry.id,'posted_on':journal.posted_on,'code':doc.code if doc else journal.source_key,'kind':doc.kind if doc else 'journal','reference':journal.reference,'debit':entry.debit,'credit':entry.credit,'change':change,'balance':running})
    return c.encode({'party_id':party_id,'side':side,'starts_on':starts_on,'ends_on':ends_on,'opening_balance':opening,'closing_balance':running,'items':items})

def gst(db,user,starts_on,ends_on):
    f.control(db,user)
    if ends_on<starts_on or (ends_on-starts_on).days>366:fail(422,'gst_period','Choose an ordered period of at most 366 days.')
    result=[]
    for row in db.scalars(rows(db,user).where(m.Document.kind.in_(['customer_invoice','credit_note','supplier_invoice','debit_note','freight_expense']),m.Document.status=='posted',m.Document.posted_on>=starts_on,m.Document.posted_on<=ends_on).order_by(m.Document.posted_on,m.Document.code)):
        assessment=db.scalar(select(m.TaxAssessment).where(m.TaxAssessment.document_id==row.id))
        if row.kind=='debit_note' and not assessment and row.parent_id:assessment=db.scalar(select(m.TaxAssessment).where(m.TaxAssessment.document_id==row.parent_id))
        sign=D(-1) if row.kind in ('credit_note','debit_note') else D(1)
        side='sales' if row.kind in ('customer_invoice','credit_note') else 'purchase'
        from .integration import state_from
        source=row if row.kind!='debit_note' else f.own(db,m.Document,row.parent_id,user)
        issuer=state_from(source.data.get('supplier',{}).get('gstin'),source.data.get('supplier',{}).get('address')) if side=='purchase' else source.data.get('company',{}).get('state_code')
        split=f.tax_split(db,user,row.tax,assessment.place_of_supply if assessment else row.data.get('place_of_supply'),issuer)
        party_data=source.data.get('customer' if side=='sales' else 'supplier',{})
        result.append({'id':row.id,'code':row.code,'kind':row.kind,'side':side,'posted_on':row.posted_on,'reference':row.reference,'party_name':f.output(db,row,user)['party_name'],'gstin':party_data.get('gstin',''),'net':row.net*sign,'tax':row.tax*sign,**{k:D(v)*sign for k,v in split.items()},'verification':'eligible' if assessment and assessment.itc_eligible else 'ineligible' if assessment else 'pending' if side=='purchase' else 'issued'})
    return c.encode({'starts_on':starts_on,'ends_on':ends_on,'items':result,'output_tax':sum((r['tax'] for r in result if r['side']=='sales'),f.ZERO),'purchase_tax':sum((r['tax'] for r in result if r['side']=='purchase'),f.ZERO),'input_tax_balance':f.balance(db,user,'GST_INPUT',as_of=ends_on),'pending_input_tax_balance':f.balance(db,user,'GST_INPUT_PENDING',as_of=ends_on)})

def dashboard(db,user):
    accounts={code:f.balance(db,user,code) for code in f.NAMES}
    ar=aging(db,user);ap=aging(db,user,'ap')
    buckets={b:sum((D(r['outstanding']) for r in ar['items'] if r['bucket']==b),f.ZERO) for b in ('current','1–30','31–60','61–90','90+')}
    return c.encode({'currency':f.control(db,user).currency,'as_of':c.today(db,user),'ar':accounts['AR'],'ap':-accounts['AP'],'stock':accounts['STOCK'],'in_transit':accounts['TRANSIT'],'cash_bank':accounts['BANK'],'settlement_clearing':accounts['SETTLEMENT_CLEARING'],'supplier_returns_pending':accounts['SUPPLIER_RETURN'],'working_capital':accounts['SUPPLIER_RETURN']+accounts['AR']+accounts['AP']+accounts['STOCK']+accounts['TRANSIT']+accounts['BANK'],'ar_aging':buckets,'overdue_ar':sum((D(r['outstanding']) for r in ar['items'] if r['days_overdue']),f.ZERO),'due_ap':sum((D(r['outstanding']) for r in ap['items'] if r['due_on'] and date.fromisoformat(r['due_on'])<=c.today(db,user)),f.ZERO),'trial_balance':[{'account':code,'name':f.NAMES[code],'debit':max(amount,f.ZERO),'credit':max(-amount,f.ZERO)} for code,amount in accounts.items()],'trial_balance_difference':sum(accounts.values(),f.ZERO)})
