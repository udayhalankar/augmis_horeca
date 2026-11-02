import uuid,csv,io,html,re
from datetime import date
from fastapi import APIRouter,Depends,Query,Request
from fastapi.responses import Response
from sqlalchemy import select,func,or_
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.db.models import User
from app.db.session import get_db
from app.core.security import fail
from app.sales import common as c
from app.wms.routes import shape
from app.masters import models as master
from app.procurement import models as procurement,common as p
from . import models as m,schemas as s,posting as f,service as v,banking as b,reports as r,integration
router=APIRouter(prefix='/api/v1/finance',tags=['Finance'])
read=require_permission('finance.view')
@router.post('/opening-payments')
def opening_payment(data:s.OpeningPayment,request:Request,user:User=Depends(require_permission('finance.manage')),db:Session=Depends(get_db)):
    return c.command(db,user,request.state.request_id,'finance.opening-payment',data,lambda:v.opening_payment(db,data,user))
CATALOG=[('credit-controls','Update customer credit control',s.CreditControl,'finance.manage','credit-controls'),('activate','Activate Finance',s.Activate,'finance.setup','setup'),('banks','Create cash / bank account',s.FinanceBank,'finance.setup','banks'),('receipts','Record customer receipt',s.Receipt,'finance.manage','receipt'),('credit-notes','Create customer credit note',s.CreditNote,'finance.manage','credit_note'),('refunds','Record customer refund',s.Refund,'finance.manage','refund'),('debit-notes','Record supplier debit note',s.DebitNote,'finance.manage','debit_note'),('payments','Record supplier payment voucher',s.FinancePayment,'finance.manage','payments'),('transfers','Record cash / bank transfer',s.Transfer,'finance.manage','transfer'),('assign-bank','Assign verified settlement to cash / bank',s.AssignBank,'finance.manage','bank_assignment'),('bank-statements','Import bank statement',s.ImportStatement,'finance.reconcile','bank-statements'),('match','Match bank transaction',s.MatchBank,'finance.reconcile','reconciliation'),('bank-charge','Record bank charge / interest',s.BankCharge,'finance.manage','reconciliation'),('review','Approve / reject transaction',s.FinanceReview,'finance.approve','document'),('allocate','Allocate receipt / credit',s.Allocate,'finance.manage','document'),('tax-review','Verify invoice tax',s.TaxReview,'finance.tax','document'),('close','Close bank reconciliation',s.CloseStatement,'finance.approve','statement'),('unmatch','Undo bank match',s.CloseStatement,'finance.reconcile','bank-line')]

@router.get('/catalog')
def catalog(user:User=Depends(read)):
    return [{'key':k,'title':title,'schema':shape(schema),'scope':scope,'can_manage':c.permitted(user,permission)} for k,title,schema,permission,scope in [*CATALOG,('opening-payments','Pay imported opening payable',s.OpeningPayment,'finance.manage','payments')]]

@router.get('/status')
def status(user:User=Depends(read),db:Session=Depends(get_db)):
    row=f.control(db,user,False)
    return c.encode({'active':bool(row),'started_at':row.started_at if row else None,'currency':row.currency if row else None,'reference':row.reference if row else None})

@router.get('/credit-controls')
def credit_controls(q:str=Query(default='',max_length=100),page:int=Query(default=1,ge=1),user:User=Depends(read),db:Session=Depends(get_db)):
    f.control(db,user)
    from app.sales import models as sales
    from app.sales.credit import coverage
    stmt=select(master.Customer).where(master.Customer.company_id==user.company_id,or_(master.Customer.code.icontains(q,autoescape=True),master.Customer.name.icontains(q,autoescape=True)))
    result=[]
    for customer in db.scalars(stmt.order_by(master.Customer.code).offset((page-1)*25).limit(25)):
        position=r.customer_position(db,user,customer.id)
        orders=list(db.scalars(select(sales.SalesOrder).where(sales.SalesOrder.company_id==user.company_id,sales.SalesOrder.customer_id==customer.id,sales.SalesOrder.status.notin_(['draft','cancelled']))))
        exposure=sum((max(f.ZERO,o.total_amount-coverage(db,o.id,user)) for o in orders),f.ZERO);total=position['outstanding']+exposure
        result.append({'id':customer.id,'code':customer.code,'name':customer.name,'version':customer.version,'credit_limit':customer.credit_limit,'status':customer.status,**position,'order_exposure':exposure,'total_exposure':total,'available_credit':customer.credit_limit-total,'hold':customer.status=='blocked' or not customer.is_active or position['overdue']>0 or total>customer.credit_limit})
    return c.encode({'items':result,'total':db.scalar(select(func.count()).select_from(stmt.subquery())),'page':page,'page_size':25})

@router.get('/dashboard')
def dashboard(user:User=Depends(read),db:Session=Depends(get_db)):return r.dashboard(db,user)

@router.get('/aging')
def aging(side:str=Query(default='ar',pattern='^(ar|ap)$'),as_of:date|None=None,user:User=Depends(read),db:Session=Depends(get_db)):return r.aging(db,user,side,as_of)

@router.get('/statement')
def statement(party_id:uuid.UUID,side:str=Query(pattern='^(ar|ap)$'),starts_on:date=Query(),ends_on:date=Query(),user:User=Depends(read),db:Session=Depends(get_db)):return r.statement(db,user,party_id,side,starts_on,ends_on)

@router.get('/gst')
def gst(starts_on:date,ends_on:date,user:User=Depends(read),db:Session=Depends(get_db)):return r.gst(db,user,starts_on,ends_on)

@router.get('/documents')
def documents(kind:str=Query(default='',max_length=30),status:str=Query(default='',max_length=24),q:str=Query(default='',max_length=100),page:int=Query(default=1,ge=1),user:User=Depends(read),db:Session=Depends(get_db)):
    stmt=r.rows(db,user)
    if kind:stmt=stmt.where(m.Document.kind.in_([kind,'opening_ar' if kind=='customer_invoice' else 'opening_ap' if kind=='supplier_invoice' else kind]))
    if status:stmt=stmt.where(m.Document.status.in_(['pending_tax','needs_review']) if status=='exceptions' else m.Document.status==status)
    if q:stmt=stmt.where(or_(m.Document.code.icontains(q,autoescape=True),m.Document.reference.icontains(q,autoescape=True)))
    return {'items':[f.output(db,row,user) for row in db.scalars(stmt.order_by(m.Document.created_at.desc(),m.Document.id).offset((page-1)*25).limit(25))],'total':db.scalar(select(func.count()).select_from(stmt.subquery())),'page':page,'page_size':25}

@router.get('/documents/{ident}')
def document(ident:uuid.UUID,user:User=Depends(read),db:Session=Depends(get_db)):return f.output(db,f.own(db,m.Document,ident,user),user)

@router.get('/banks')
def banks(user:User=Depends(read),db:Session=Depends(get_db)):return [v.bank_output(db,row,user) for row in db.scalars(select(m.BankAccount).where(m.BankAccount.company_id==user.company_id).order_by(m.BankAccount.code))]

@router.get('/bank-statements')
def statements(user:User=Depends(read),db:Session=Depends(get_db)):return [b.output(db,row,user) for row in db.scalars(select(m.Statement).where(m.Statement.company_id==user.company_id).order_by(m.Statement.starts_on.desc()))]

@router.get('/book-lines')
def book_lines(unmatched:bool=True,page:int=Query(default=1,ge=1),user:User=Depends(read),db:Session=Depends(get_db)):
    stmt=select(m.Entry,m.Journal).join(m.Journal,m.Entry.journal_id==m.Journal.id).where(m.Entry.company_id==user.company_id)
    if unmatched:stmt=stmt.where(m.Entry.account_code=='BANK',m.Entry.reconcilable,~select(m.Reconciliation.id).where(m.Reconciliation.entry_id==m.Entry.id,m.Reconciliation.is_active).exists())
    return c.encode([{'id':e.id,'journal_id':j.id,'posted_on':j.posted_on,'account':e.account_code,'bank_account_id':e.bank_account_id,'reference':j.reference,'debit':e.debit,'credit':e.credit,'amount':e.debit-e.credit,'source_key':j.source_key} for e,j in db.execute(stmt.order_by(m.Journal.posted_on.desc(),m.Entry.id).offset((page-1)*100).limit(100))])

@router.get('/payments')
def payments(user:User=Depends(read),db:Session=Depends(get_db)):
    return {'items':[p.output(db,row,user) for row in db.scalars(select(procurement.Document).where(procurement.Document.company_id==user.company_id,procurement.Document.kind=='payment').order_by(procurement.Document.created_at.desc()).limit(250))]+[{**f.output(db,row,user),'total_amount':str(row.amount),'review_path':'finance'} for row in db.scalars(select(m.Document).where(m.Document.company_id==user.company_id,m.Document.source_kind=='migration_opening_payment').order_by(m.Document.created_at.desc()).limit(250))]}

@router.get('/lookups/{resource}')
def lookups(resource:str,q:str=Query(default='',max_length=100),include:uuid.UUID|None=None,page:int=Query(default=1,ge=1),user:User=Depends(read),db:Session=Depends(get_db)):
    if resource in ('customers','suppliers','banks'):
        model={'customers':master.Customer,'suppliers':master.Supplier,'banks':m.BankAccount}[resource]
        stmt=select(model).where(model.company_id==user.company_id)
        if include:stmt=stmt.where(model.id==include)
        else:stmt=stmt.where(model.is_active,or_(model.code.icontains(q,autoescape=True),model.name.icontains(q,autoescape=True)))
        return [{'id':a.id,'code':a.code,'name':a.name,'is_active':a.is_active} for a in db.scalars(stmt.order_by(model.code,model.id).offset((page-1)*50).limit(50))]
    if resource=='unmatched-book-lines':
        stmt=select(m.Entry,m.Journal).join(m.Journal,m.Journal.id==m.Entry.journal_id).where(m.Entry.company_id==user.company_id,m.Entry.account_code=='BANK',m.Entry.reconcilable)
        if include:stmt=stmt.where(m.Entry.id==include)
        else:stmt=stmt.where(~select(m.Reconciliation.id).where(m.Reconciliation.entry_id==m.Entry.id,m.Reconciliation.is_active).exists(),m.Journal.reference.icontains(q,autoescape=True))
        return [{'id':e.id,'code':j.reference,'name':str(e.debit-e.credit)+' · '+str(j.posted_on),'is_active':True} for e,j in db.execute(stmt.order_by(m.Journal.posted_on,m.Entry.id).offset((page-1)*50).limit(50))]
    if resource=='unmatched-bank-lines':
        stmt=select(m.BankLine).join(m.Statement,m.Statement.id==m.BankLine.statement_id).where(m.BankLine.company_id==user.company_id)
        if include:stmt=stmt.where(m.BankLine.id==include)
        else:stmt=stmt.where(m.Statement.status=='open',~select(m.Reconciliation.id).where(m.Reconciliation.bank_line_id==m.BankLine.id,m.Reconciliation.is_active).exists(),m.BankLine.transaction_reference.icontains(q,autoescape=True))
        return [{'id':a.id,'code':a.transaction_reference,'name':str(a.amount)+' · '+str(a.booked_on),'is_active':True} for a in db.scalars(stmt.order_by(m.BankLine.booked_on,m.BankLine.id).offset((page-1)*50).limit(50))]
    stmt=r.rows(db,user)
    if include:stmt=stmt.where(m.Document.id==include)
    elif resource=='customer-invoices':stmt=stmt.where(m.Document.kind.in_(['customer_invoice','opening_ar']),m.Document.status=='posted')
    elif resource=='supplier-invoices':stmt=stmt.where(m.Document.kind.in_(['supplier_invoice','opening_ap']),m.Document.status=='posted')
    elif resource=='available-customer-credits':stmt=stmt.where(m.Document.kind.in_(['receipt','credit_note']),m.Document.status=='posted')
    elif resource=='unmapped-settlements':
        assigned=select(m.Document.parent_id).where(m.Document.company_id==user.company_id,m.Document.kind=='bank_assignment',m.Document.status.in_(['posted','pending_approval']),m.Document.parent_id.is_not(None))
        stmt=stmt.where(m.Document.kind.in_(['receipt','payment','freight_expense']),m.Document.status=='posted',m.Document.bank_account_id.is_(None),m.Document.id.notin_(assigned))
    else:fail(404,'finance_lookup','Unknown finance reference lookup.')
    if not include:stmt=stmt.where(or_(m.Document.code.icontains(q,autoescape=True),m.Document.reference.icontains(q,autoescape=True)))
    return [{'id':a.id,'code':a.code,'name':f.output(db,a,user)['party_name']+' · '+str(a.amount),'is_active':True} for a in db.scalars(stmt.order_by(m.Document.code,m.Document.id).offset((page-1)*50).limit(50))]

def register(path,key,schema,permission,execute,identified=False):
    if identified:
        def endpoint(ident:uuid.UUID,data,request:Request,user:User=Depends(require_permission(permission)),db:Session=Depends(get_db)):
            return c.command(db,user,request.state.request_id,'finance.'+key+'.'+str(ident),data,lambda:execute(db,ident,data,user))
    else:
        def endpoint(data,request:Request,user:User=Depends(require_permission(permission)),db:Session=Depends(get_db)):
            return c.command(db,user,request.state.request_id,'finance.'+key,data,lambda:execute(db,data,user))
    endpoint.__annotations__['data']=schema;endpoint.__name__='finance_'+key
    router.add_api_route(path,endpoint,methods=['POST'])

for key,method in [('credit-controls',v.credit_control),('activate',v.activate),('banks',v.bank_create),('receipts',v.receipt),('credit-notes',v.credit_note),('refunds',v.refund),('debit-notes',v.debit_note),('payments',v.payment),('transfers',b.transfer),('assign-bank',b.assign),('bank-statements',b.import_statement),('match',b.match),('bank-charge',b.charge)]:
    item=next(a for a in CATALOG if a[0]==key);register('/'+key,key,item[2],item[3],method)
for key,method in [('review',v.review),('allocate',v.allocate_receipt),('tax-review',v.tax_review)]:
    item=next(a for a in CATALOG if a[0]==key);register('/documents/{ident}/'+key,key,item[2],item[3],lambda db,i,d,u,method=method:method(db,f.own(db,m.Document,i,u),d,u),True)
register('/payments/{ident}/review','payment_review',s.FinanceReview,'finance.approve',v.payment_review,True)
register('/bank-statements/{ident}/close','close',s.CloseStatement,'finance.approve',b.close,True)
register('/bank-lines/{ident}/unmatch','unmatch',s.CloseStatement,'finance.reconcile',b.unmatch,True)
register('/synchronize','synchronize',s.Activate,'finance.manage',lambda db,d,u:(integration.sync(db,u) or {'synchronized':True}))


def csv_response(items,filename):
    output=io.StringIO();fields=list(items[0]) if items else ['message'];writer=csv.DictWriter(output,fieldnames=fields);writer.writeheader()
    for row in items:
        numeric={'amount','debit','credit','change','balance','net','tax','cgst','sgst','igst','unclassified','outstanding','days_overdue'}
        writer.writerow({k:("'"+str(v) if str(v).startswith(('=','+','-','@','\t','\r')) and not (k in numeric and re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?',str(v))) else v) for k,v in row.items()})
    return Response(output.getvalue(),media_type='text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename='+filename})

@router.get('/export/{report}')
def export(report:str,starts_on:date,ends_on:date,party_id:uuid.UUID|None=None,side:str=Query(default='ar',pattern='^(ar|ap)$'),user:User=Depends(read),db:Session=Depends(get_db)):
    if report=='gst':items=r.gst(db,user,starts_on,ends_on)['items']
    elif report=='statement' and party_id:items=r.statement(db,user,party_id,side,starts_on,ends_on)['items']
    elif report=='aging':items=r.aging(db,user,side,ends_on)['items']
    else:fail(404,'finance_export','Unknown finance export.')
    return csv_response(items,report+'.csv')

def invoice_html(db,row,user):
    if row.kind not in ('customer_invoice','credit_note') or row.status!='posted':fail(409,'invoice_not_issued','Only issued customer invoices/credit notes can be printed.')
    esc=lambda v:html.escape(str(v))
    data=row.data;company=data.get('company',{});customer=data.get('customer',{})
    content='<html><head><meta charset="utf-8"><title>'+esc(row.code)+'</title><style>body{font:14px Arial;margin:40px;color:#152f46}table{border-collapse:collapse;width:100%}td,th{padding:10px;border:1px solid #ccd6df;text-align:left}@media print{button{display:none}}</style></head><body>'
    content+='<h1>'+('Credit note' if row.kind=='credit_note' else 'Tax invoice' if row.tax else 'Invoice')+' '+esc(row.code)+'</h1><p>Date: '+str(row.posted_on)+' · Due: '+esc(row.due_on or '')+'</p>'
    content+='<h2>'+esc(company.get('name',''))+'</h2><p>GSTIN: '+esc(company.get('gstin',''))+'<br>'+esc(', '.join(str(v) for v in company.get('address',{}).values() if v))+'</p><h3>Bill to: '+esc(customer.get('legal_name') or customer.get('name',''))+'</h3><p>GSTIN: '+esc(customer.get('gstin',''))+'<br>'+esc(', '.join(str(v) for v in customer.get('billing_address',{}).values() if v))+'</p><p>Place of supply: '+esc(data.get('place_of_supply',''))+' · Sales order: '+esc(data.get('order_code',''))+'</p>'
    if row.kind=='credit_note':content+='<p>Original invoice: '+esc(data.get('original_invoice_code',''))+' dated '+esc(data.get('original_invoice_date',''))+'</p>'
    content+='<p>Ship to: '+esc(', '.join(str(v) for v in data.get('delivery',{}).get('address',{}).values() if v))+'</p>'
    content+='<table><thead><tr><th>Description</th><th>HSN/SAC</th><th>Qty / UOM</th><th>Taxable value</th><th>GST %</th><th>Tax</th></tr></thead><tbody>'
    for line in data.get('lines',[]):content+='<tr>'+''.join('<td>'+esc(v)+'</td>' for v in [line.get('description',''),line.get('hsn_sac',''),str(line['quantity'])+' '+line.get('uom',''),line['net'],line.get('tax_rate',''),line['tax']])+'</tr>'
    content+='</tbody></table><p>Taxable: '+str(row.net)+' · GST: '+str(row.tax)+' · Total: '+str(row.amount)+' '+esc(row.currency)+'</p><p>'+esc(' · '.join(k.upper()+': '+str(v) for k,v in data.get('tax_split',{}).items()))+'</p><p>Payment terms: '+esc(data.get('payment_terms',{}).get('name',''))+'</p><p>Authorized signatory: ____________________</p></body></html>'
    return Response(content,media_type='text/html',headers={'Content-Disposition':'attachment; filename='+row.code.replace('/','-')+'.html','Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'"})

@router.get('/documents/{ident}/print')
def print_document(ident:uuid.UUID,user:User=Depends(read),db:Session=Depends(get_db)):return invoice_html(db,f.own(db,m.Document,ident,user),user)
