import uuid
from datetime import date,timedelta
from decimal import Decimal as D
import pytest
from sqlalchemy import select,func,text
from sqlalchemy.exc import DBAPIError
from app.admin.models import CompanySettings,FinancialYear
from app.finance import models as m,posting as f
from test_sales import sales,cmd,position,create,action
from wms_support import setup,post,fulfil

def call(client,sales,path,actor='owner',**values):
    response=client.post('/api/v1/finance/'+path,headers=sales[actor],json=cmd(**values))
    assert response.status_code==200,response.text
    return response.json()

def activate(client,sales,db):
    settings=db.get(CompanySettings,sales['company']);settings.gstin='29ABCDE1234F1Z5';settings.state_code='29'
    sales['customer'].gstin='29ABCDE1234F1Z5';sales['product'].hsn_sac='3924'
    day=date.fromisoformat(sales['today'])
    year=FinancialYear(company_id=sales['company'],name='Finance test year',start_date=day-timedelta(days=100),end_date=day+timedelta(days=100))
    db.add(year);db.commit()
    return call(client,sales,'activate',reference='Verified opening books')

@pytest.fixture
def finance(client,sales,db):
    activate(client,sales,db)
    bank=call(client,sales,'banks',code='BANK1',name='Operating account',kind='bank',opening_balance='10000',reference='Opening evidence')
    opening=client.get('/api/v1/finance/documents?kind=bank_opening',headers=sales['owner']).json()['items'][0]
    call(client,sales,'documents/'+opening['id']+'/review',actor='finance',version=opening['version'],decision='approve',reference='Checked opening',note='Independent verified statement')
    return {'bank':bank}

def approve(client,sales,row,actor='finance'):
    return call(client,sales,'documents/'+row['id']+'/review',actor=actor,version=row['version'],decision='approve',reference='Verified evidence',note='Independent check')

def invoice(client,sales,db):
    bins=setup(client,sales,db)
    order=action(client,sales,create(client,sales),'confirm')
    order=action(client,sales,order,'release-credit')
    order=fulfil(client,sales,order,bins)
    order=action(client,sales,order,'handoff',actor='owner',to_status='delivered',physical_action_completed=True,lines=[{'order_line_id':l['id'],'quantity':l['quantity']} for l in order['lines']],note='Customer pickup verified',evidence_reference='PICKUP-1')
    rows=client.get('/api/v1/finance/documents?kind=customer_invoice',headers=sales['owner']).json()['items']
    assert len(rows)==1,rows
    return rows[0],order

def test_activation_verified_openings_no_double_count_or_manual_override(client,sales,db):
    position(client,sales,outstanding='500',overdue='200')
    activate(client,sales,db)
    report=client.get('/api/v1/finance/dashboard',headers=sales['owner']).json()
    assert D(report['ar'])==500 and D(report['overdue_ar'])==200 and D(report['trial_balance_difference'])==0
    assert client.post('/api/v1/finance/activate',headers=sales['owner'],json=cmd(reference='Again')).status_code==409
    assert client.post('/api/v1/sales/credit-positions',headers=sales['finance'],json=cmd(customer_id=str(sales['customer'].id),as_of_date=sales['today'],outstanding=0,overdue=0,source_reference='Manual override')).status_code==409
    assert client.get('/api/v1/finance/dashboard',headers=sales['field']).status_code==403

def test_receipt_checker_replay_allocation_scope_and_refund(client,sales,db,finance):
    data=cmd(customer_id=str(sales['customer'].id),bank_account_id=finance['bank']['id'],amount='100',posted_on=sales['today'],reference='BANK-CREDIT-1')
    url='/api/v1/finance/receipts';response=client.post(url,headers=sales['owner'],json=data);assert response.status_code==200,response.text
    receipt=response.json();assert client.post(url,headers=sales['owner'],json=data).json()==receipt
    assert client.post('/api/v1/finance/documents/'+receipt['id']+'/review',headers=sales['owner'],json=cmd(version=receipt['version'],decision='approve',reference='Own',note='Own')).status_code==403
    receipt=approve(client,sales,receipt)
    assert client.get('/api/v1/finance/documents/'+receipt['id'],headers=sales['other']).status_code==404
    refund=call(client,sales,'refunds',credit_id=receipt['id'],bank_account_id=finance['bank']['id'],amount='40',posted_on=sales['today'],reference='REFUND-1',note='Verified customer refund')
    refund=approve(client,sales,refund)
    receipt=client.get('/api/v1/finance/documents/'+receipt['id'],headers=sales['owner']).json()
    assert D(receipt['unallocated'])==60
    report=client.get('/api/v1/finance/dashboard',headers=sales['owner']).json()
    assert D(report['ar'])==-60 and D(report['cash_bank'])==10060 and D(report['trial_balance_difference'])==0
    assert client.post('/api/v1/finance/refunds',headers=sales['owner'],json=cmd(credit_id=receipt['id'],bank_account_id=finance['bank']['id'],amount='61',posted_on=sales['today'],reference='REFUND-2',note='Excess')).status_code==409

def test_automatic_sales_inventory_invoice_and_receipt_allocation(client,sales,db,finance):
    doc,order=invoice(client,sales,db)
    assert doc['status']=='posted' and D(doc['amount'])==118 and doc['data']['order_id']==order['id']
    call(client,sales,'synchronize',reference='Source reconciliation')
    assert client.get('/api/v1/finance/documents?kind=customer_invoice',headers=sales['owner']).json()['total']==1
    receipt=approve(client,sales,call(client,sales,'receipts',customer_id=str(sales['customer'].id),bank_account_id=finance['bank']['id'],amount=118,posted_on=sales['today'],reference='PAID-SO'))
    call(client,sales,'documents/'+receipt['id']+'/allocate',version=receipt['version'],reference='Invoice settlement',lines=[{'invoice_id':doc['id'],'amount':118}])
    report=client.get('/api/v1/finance/dashboard',headers=sales['owner']).json()
    assert D(report['ar'])==0 and D(report['in_transit'])==0 and D(report['trial_balance_difference'])==0
    statement=client.get('/api/v1/finance/statement',headers=sales['owner'],params={'side':'ar','party_id':str(sales['customer'].id),'starts_on':sales['today'],'ends_on':sales['today']}).json()
    assert D(statement['closing_balance'])==0 and len(statement['items'])==2
    assert client.get('/api/v1/finance/documents/'+doc['id']+'/print',headers=sales['owner']).status_code==200

def test_bank_import_match_close_and_period_lock(client,sales,db,finance):
    receipt=approve(client,sales,call(client,sales,'receipts',customer_id=str(sales['customer'].id),bank_account_id=finance['bank']['id'],amount=100,posted_on=sales['today'],reference='BANK-R1'))
    statement=call(client,sales,'bank-statements',bank_account_id=finance['bank']['id'],starts_on=sales['today'],ends_on=sales['today'],opening_balance=10000,closing_balance=10100,reference='STATEMENT-1',lines=[{'booked_on':sales['today'],'transaction_reference':'TX1','amount':100}])
    entries=client.get('/api/v1/finance/book-lines',headers=sales['owner']).json()
    entry=next(e for e in entries if e['reference']=='BANK-R1')
    statement=call(client,sales,'match',bank_line_id=statement['lines'][0]['id'],entry_ids=[entry['id']],reference='Bank match')
    assert D(statement['difference'])==0
    call(client,sales,'bank-statements/'+statement['id']+'/close',actor='finance',version=statement['version'],reference='Independent bank review')
    response=client.post('/api/v1/finance/documents/'+receipt['id']+'/allocate',headers=sales['owner'],json=cmd(version=receipt['version'],reference='Invalid',lines=[{'invoice_id':receipt['id'],'amount':1}]))
    assert response.status_code==422
    extra=call(client,sales,'receipts',customer_id=str(sales['customer'].id),bank_account_id=finance['bank']['id'],amount=10,posted_on=sales['today'],reference='LATE')
    assert client.post('/api/v1/finance/documents/'+extra['id']+'/review',headers=sales['finance'],json=cmd(version=extra['version'],decision='approve',reference='Late',note='Late')).status_code==409

def test_immutable_postings_and_gst_export(client,sales,db,finance):
    entry=db.scalar(select(m.Entry).where(m.Entry.company_id==sales['company']))
    with pytest.raises(DBAPIError):
        with db.begin_nested():db.execute(text('UPDATE finance_entries SET debit=debit+1 WHERE id=:id'),{'id':entry.id})
    response=client.get('/api/v1/finance/export/gst',headers=sales['owner'],params={'starts_on':sales['today'],'ends_on':sales['today']})
    assert response.status_code==200 and 'text/csv' in response.headers['content-type']

from test_logistics import route,start,arrive,pod,call as logistics_call
from test_procurement import procurement,po_chain,receive,inspect,invoice as supplier_invoice,action as srm_action,approve as srm_approve
from test_wms import inventory

def test_partial_pod_cod_and_cost_post_once(client,sales,route,db):
    activate(client,sales,db)
    run=start(client,sales,route);delivery=arrive(client,sales,run['stops'][0])
    delivery=pod(client,sales,delivery,quantity=2,outcome='partial',reason='Only two accepted',cod_received=100,collection_method='cash',collection_reference='COD-1')
    docs=client.get('/api/v1/finance/documents?kind=customer_invoice',headers=sales['owner']).json()['items']
    assert len(docs)==1 and D(docs[0]['amount'])==236
    assert docs[0]['status']=='pending_tax'
    call(client,sales,'documents/'+docs[0]['id']+'/tax-review',version=docs[0]['version'],place_of_supply='29',reference='Verified customer destination')
    collections=client.get('/api/v1/logistics/collections',headers=sales['owner']).json()['items'];collection=collections[0]
    logistics_call(client,sales,'collections/'+collection['id']+'/review',collection,actor='finance',decision='approve',reference='Driver handover checked',note='Checked actual cash')
    report=client.get('/api/v1/finance/dashboard',headers=sales['owner']).json()
    assert D(report['ar'])==136 and D(report['in_transit'])==120 and D(report['settlement_clearing'])==100
    receipts=client.get('/api/v1/finance/documents?kind=receipt',headers=sales['owner']).json()['items']
    assert D(receipts[0]['unallocated'])==0
    call(client,sales,'synchronize',reference='Repeated source sweep')
    assert client.get('/api/v1/finance/documents?kind=receipt',headers=sales['owner']).json()['total']==1

def test_procurement_invoice_debit_payment_and_tax(client,sales,procurement,db,finance):
    data=procurement;_,_,_,_,_,po=po_chain(client,data)
    _,receipt,_=receive(client,data,po);inspect(client,data,receipt)
    invoice=supplier_invoice(client,data,po)
    invoice=srm_action(client,data,invoice,'match','finance')
    invoice=srm_action(client,data,invoice,'submit-invoice','finance')
    invoice=srm_approve(client,data,invoice,'finance')
    docs=client.get('/api/v1/finance/documents?kind=supplier_invoice',headers=sales['owner']).json()['items']
    assert len(docs)==1 and D(docs[0]['amount'])==D(invoice['total_amount'])
    doc=docs[0]
    call(client,sales,'documents/'+doc['id']+'/tax-review',version=doc['version'],place_of_supply='29',reference='Verified supplier tax invoice and ITC',itc_eligible=True)
    debit=call(client,sales,'debit-notes',invoice_id=doc['id'],amount=10,tax='1.80',reference='SUP-CN-1',note='Supplier agreed price correction')
    debit=approve(client,sales,debit)
    voucher=call(client,sales,'payments',invoice_id=invoice['id'],bank_account_id=finance['bank']['id'],amount='849.80',paid_on=sales['today'],method='bank_transfer',evidence_reference='BANK-PAY-1',note='Verified external bank settlement')
    call(client,sales,'payments/'+voucher['id']+'/review',actor='finance',version=voucher['version'],decision='approve',reference='Checked bank payment',note='Independent verification')
    report=client.get('/api/v1/finance/dashboard',headers=sales['owner']).json()
    assert D(report['ap'])==0 and D(report['cash_bank'])==D('9150.20') and D(report['trial_balance_difference'])==0

def test_credit_note_limits_refund_and_tax_reversal(client,sales,db,finance):
    doc,_=invoice(client,sales,db);line=doc['data']['lines'][0]
    note=call(client,sales,'credit-notes',invoice_id=doc['id'],lines=[{'line_key':line['key'],'quantity':1}],reference='RETURN-CN',note='Commercial credit; stock handled by WMS')
    response=client.post('/api/v1/finance/credit-notes',headers=sales['owner'],json=cmd(invoice_id=doc['id'],lines=[{'line_key':line['key'],'quantity':1}],reference='DOUBLE-CN',note='Double claim'))
    assert response.status_code==409
    approve(client,sales,note)
    report=client.get('/api/v1/finance/dashboard',headers=sales['owner']).json();assert D(report['ar'])==0
    gst=client.get('/api/v1/finance/gst',headers=sales['owner'],params={'starts_on':sales['today'],'ends_on':sales['today']}).json()
    assert D(gst['output_tax'])==0 and len(gst['items'])==2

def test_invalid_bank_statement_and_cash_controls(client,sales,db,finance):
    response=client.post('/api/v1/finance/bank-statements',headers=sales['owner'],json=cmd(bank_account_id=finance['bank']['id'],starts_on=sales['today'],ends_on=sales['today'],opening_balance=100,closing_balance=999,reference='BAD',lines=[{'booked_on':sales['today'],'transaction_reference':'BAD-TX','amount':1}]))
    assert response.status_code==422
    cash=call(client,sales,'banks',code='CASH1',name='Petty cash',kind='cash',reference='Verified empty cashbox')
    transfer=call(client,sales,'transfers',source_account_id=cash['id'],target_account_id=finance['bank']['id'],amount=1,posted_on=sales['today'],reference='No cash')
    response=client.post('/api/v1/finance/documents/'+transfer['id']+'/review',headers=sales['finance'],json=cmd(version=transfer['version'],decision='approve',reference='Checked',note='Cash exhausted'))
    assert response.status_code==409

def test_bank_charge_approval_and_undo_match(client,sales,db,finance):
    statement=call(client,sales,'bank-statements',bank_account_id=finance['bank']['id'],starts_on=sales['today'],ends_on=sales['today'],opening_balance=10000,closing_balance=9990,reference='FEES-STATEMENT',lines=[{'booked_on':sales['today'],'transaction_reference':'FEE-1','amount':-10}])
    charge=call(client,sales,'bank-charge',bank_line_id=statement['lines'][0]['id'],reference='Statement fee evidence')
    approve(client,sales,charge)
    statement=client.get('/api/v1/finance/bank-statements',headers=sales['owner']).json()[0]
    assert statement['lines'][0]['matches'] and D(statement['difference'])==0
    statement=call(client,sales,'bank-lines/'+statement['lines'][0]['id']+'/unmatch',version=statement['version'],reference='Review correction')
    assert not statement['lines'][0]['matches']
    assert client.post('/api/v1/finance/bank-statements/'+statement['id']+'/close',headers=sales['finance'],json=cmd(version=statement['version'],reference='Cannot close unmatched')).status_code==409


def test_live_credit_controls_and_optimistic_limits(client,sales,db,finance):
    order=action(client,sales,create(client,sales),'confirm')
    controls=client.get('/api/v1/finance/credit-controls',headers=sales['owner']).json()['items']
    customer=next(r for r in controls if r['id']==str(sales['customer'].id))
    assert D(customer['order_exposure'])==118 and not customer['hold']
    payload=cmd(version=customer['version'],customer_id=customer['id'],credit_limit=100,status='active',reference='Revised credit policy')
    assert client.post('/api/v1/finance/credit-controls',headers=sales['finance'],json=payload).status_code==200
    assert client.post('/api/v1/finance/credit-controls',headers=sales['finance'],json={**payload,'command_id':str(uuid.uuid4())}).status_code==409
    held=client.post('/api/v1/sales/orders/'+order['id']+'/release-credit',headers=sales['field'],json=cmd(order))
    assert held.status_code==200 and held.json()['credit_status']=='hold'
    assert 'credit_limit_exceeded' in held.json()['current_credit']['reasons']

def test_foreign_bank_lookup_and_cross_customer_allocation_blocked(client,sales,db,finance):
    doc,_=invoice(client,sales,db)
    from app.masters import models as master
    another=master.Customer(company_id=sales['company'],code='FIN-OTHER-CUSTOMER',name='Other same-company cafe')
    db.add(another);db.commit()
    receipt=approve(client,sales,call(client,sales,'receipts',customer_id=str(another.id),bank_account_id=finance['bank']['id'],amount=118,posted_on=sales['today'],reference='OTHER-RECEIPT'))
    assert client.post('/api/v1/finance/documents/'+receipt['id']+'/allocate',headers=sales['owner'],json=cmd(version=receipt['version'],reference='Wrong customer',lines=[{'invoice_id':doc['id'],'amount':118}])).status_code==422
    assert client.get('/api/v1/finance/lookups/banks',headers=sales['other'],params={'include':finance['bank']['id']}).json()==[]
    assert client.post('/api/v1/finance/receipts',headers=sales['other'],json=cmd(customer_id=str(sales['customer'].id),bank_account_id=finance['bank']['id'],amount=1,posted_on=sales['today'],reference='Foreign')).status_code in (404,409)

def test_closed_financial_year_blocks_posting_and_db_enforces_balance(client,sales,db,finance):
    owner=sales['accounts']['owner'];year=db.scalar(select(FinancialYear).where(FinancialYear.company_id==sales['company']))
    with pytest.raises(DBAPIError):
        with db.begin_nested():
            bad=m.Journal(company_id=sales['company'],source_key='unbalanced-direct-sql',posted_on=date.fromisoformat(sales['today']),financial_year_id=year.id,currency='INR',total=1,reference='Bad journal',actor_id=owner.id,data={})
            db.add(bad);db.flush();db.execute(text('SET CONSTRAINTS ALL IMMEDIATE'))
    receipt=call(client,sales,'receipts',customer_id=str(sales['customer'].id),bank_account_id=finance['bank']['id'],amount=1,posted_on=sales['today'],reference='CLOSED-YEAR')
    year.is_closed=True;db.commit()
    response=client.post('/api/v1/finance/documents/'+receipt['id']+'/review',headers=sales['finance'],json=cmd(version=receipt['version'],decision='approve',reference='Closed',note='Closed period'))
    assert response.status_code==409
    assert client.get('/api/v1/finance/documents/'+receipt['id'],headers=sales['owner']).json()['status']=='pending_approval'

def test_allocations_respect_remaining_balance_and_posted_documents_immutable(client,sales,db,finance):
    doc,_=invoice(client,sales,db)
    receipt=approve(client,sales,call(client,sales,'receipts',customer_id=str(sales['customer'].id),bank_account_id=finance['bank']['id'],amount=200,posted_on=sales['today'],reference='ALLOCATION-LIMIT'))
    response=client.post('/api/v1/finance/documents/'+receipt['id']+'/allocate',headers=sales['owner'],json=cmd(version=receipt['version'],reference='Too much',lines=[{'invoice_id':doc['id'],'amount':119}]))
    assert response.status_code==409
    assert D(client.get('/api/v1/finance/documents/'+receipt['id'],headers=sales['owner']).json()['unallocated'])==200
    with pytest.raises(DBAPIError):
        with db.begin_nested():db.execute(text('UPDATE finance_documents SET amount=1 WHERE id=:id'),{'id':doc['id']})


from test_commerce import shop

def test_customer_finance_account_statement_and_invoice_scope(client,sales,db,finance,shop):
    doc,_=invoice(client,sales,db)
    account=client.get('/api/v1/portal/account',headers=shop['buyer'])
    assert account.status_code==200,account.text
    assert account.json()['invoices_available'] and D(account.json()['outstanding'])==118
    assert account.json()['invoices'][0]['id']==doc['id']
    assert not {'data','standard_cost','margin','created_by'} & account.json()['invoices'][0].keys()
    params={'starts_on':sales['today'],'ends_on':sales['today'],'format':'json'}
    statement=client.get('/api/v1/portal/finance/statement',headers=shop['buyer'],params=params)
    assert statement.status_code==200 and D(statement.json()['closing_balance'])==118
    assert client.get('/api/v1/portal/finance/invoices/'+doc['id']+'/print',headers=shop['buyer']).status_code==200
    assert client.get('/api/v1/portal/finance/statement',headers=shop['unlinked'],params=params).status_code==403
    assert client.get('/api/v1/finance/documents',headers=shop['buyer']).status_code==403
    from app.masters.models import Customer
    from app.finance import service as v
    other=Customer(company_id=sales['company'],code='FOREIGN-PORTAL-CUSTOMER',name='Another account');db.add(other);db.flush()
    row=f.new(db,sales['accounts']['owner'],'customer_invoice',customer_id=other.id,amount=1,net=1,reference='Other party invoice',data={})
    v.post(db,row,sales['accounts']['owner']);db.commit()
    assert client.get('/api/v1/portal/finance/invoices/'+str(row.id)+'/print',headers=shop['buyer']).status_code==404

def test_supplier_statement_binds_identity_and_csv_keeps_negative_numbers(client,sales,db,finance,procurement):
    params={'starts_on':sales['today'],'ends_on':sales['today'],'format':'json','supplier_id':procurement['supplier2_id']}
    report=client.get('/api/v1/supplier/finance/statement',headers=procurement['vendor'],params=params)
    assert report.status_code==200 and report.json()['party_id']==procurement['supplier_id']
    from app.finance.routes import csv_response
    csv=csv_response([{'reference':'=malicious()','tax':'-18.00'}],'test.csv').body.decode()
    assert "'=malicious()" in csv and '-18.00' in csv and "'-18.00" not in csv
