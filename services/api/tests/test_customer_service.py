import uuid
from datetime import timedelta
from decimal import Decimal as D
import pytest
from sqlalchemy import select,func
from app.db.models import utcnow,User,Role
from app.customer_service import models as m,notifications,service as v
from app.masters import models as master
from app.wms import models as stock
from app.finance import models as fm
from app.commerce.models import CustomerAccess
from test_sales import sales,cmd,accepted
from test_finance import finance,invoice,approve,call as finance_call
from test_foundation import sign_in,header

def call(client,sales,path,row=None,actor='owner',expected=200,**values):
    response=client.post('/api/v1/service/'+path,headers=sales[actor],json=cmd(row,**values))
    assert response.status_code==expected,response.text
    return response.json()
def complaint(client,sales,order,**changes):
    context=client.get('/api/v1/service/orders/'+order['id'],headers=sales['owner']).json()
    values=dict(order_id=order['id'],category='damage',priority='normal',subject='Damaged packaging on delivery',description='The cups arrived with crushed edges and cannot be used safely.',
        complainant='Priya Sharma',email='priya@example.com',phone='+919800001234',lines=[{'order_line_id':context['lines'][0]['id'],'quantity':'1','issue':'Cups crushed in transit'}])
    return call(client,sales,'cases',**{**values,**changes})
def case_action(client,sales,row,key,**values):return call(client,sales,'cases/'+row['id']+'/'+key,row,**values)
def receive_return(client,sales,db,row,order,inspection='accepted',disposition='restock'):
    row=case_action(client,sales,row,'authorize-return',reference='Return evidence',lines=[{'order_line_id':row['lines'][0]['id'],'quantity':1}])
    row=call(client,sales,'cases/'+row['id']+'/review-return',version=row['rma']['version'],actor='finance',decision='approve',reference='Independent return review')
    warehouse=db.scalar(select(master.Warehouse).where(master.Warehouse.company_id==sales['company']))
    b=master.Bin(company_id=sales['company'],warehouse_id=warehouse.id,code='RETURN-'+uuid.uuid4().hex[:8],name='Return hold',area_type='returns');db.add(b);db.commit()
    row=call(client,sales,'cases/'+row['id']+'/receive',version=row['rma']['version'],order_line_id=row['lines'][0]['id'],quantity=1,bin_id=str(b.id),reference='Physical return receipt')
    receipt=row['rma']['lines'][0]['receipts'][0]
    row=call(client,sales,'cases/'+row['id']+'/inspect',version=row['rma']['version'],receipt_id=receipt['id'],result=inspection,findings='Inspected the returned packaging and confirmed its condition.',reference='QC inspection evidence')
    target=db.scalar(select(master.Bin).where(master.Bin.company_id==sales['company'],master.Bin.area_type=='storage'))
    row=call(client,sales,'cases/'+row['id']+'/disposition',version=row['rma']['version'],receipt_id=receipt['id'],disposition=disposition,quantity=1,target_bin_id=str(target.id),reference='Verified disposition evidence')
    return row,b

def test_case_order_validation_replay_privacy_notifications_and_closure(client,sales,db,finance):
    inv,order=invoice(client,sales,db);row=complaint(client,sales,order)
    assert row['status']=='open' and len(row['notifications'])>=2
    assert client.get('/api/v1/service/cases/'+row['id'],headers=sales['other']).status_code==404
    assert client.get('/api/v1/service/orders/'+order['id'],headers=sales['field']).status_code==403
    ident,key=row['tracking_url'].split('#')[1].split(':')
    public=client.get('/api/v1/service/tracking/'+ident,headers={'X-Service-Key':key}).json()
    assert 'email' not in public and 'lines' not in public
    assert client.get('/api/v1/service/tracking/'+ident,headers={'X-Service-Key':'x'*43}).status_code==404
    row=case_action(client,sales,row,'comment',message='Internal supplier investigation only',public=False)
    public=client.get('/api/v1/service/tracking/'+ident,headers={'X-Service-Key':key}).json()
    assert all('Internal supplier' not in e['message'] for e in public['history'])
    assert not db.scalar(select(m.Notification.id).join(m.Event,m.Event.id==m.Notification.event_id).where(m.Event.message=='Internal supplier investigation only',m.Notification.recipient=='priya@example.com'))
    row=case_action(client,sales,row,'update',status='in_progress',message='We are investigating the damaged packaging.',public=True)
    assert row['responded_at']
    row,b=receive_return(client,sales,db,row,order,inspection='damaged',disposition='scrap')
    row=case_action(client,sales,row,'resolve',actor='finance',kind='credit_note',invoice_id=inv['id'],reference='Case credit evidence',root_cause='Transit handling damaged the carton.',message='We have approved a credit for the damaged cups.')
    assert row['resolution']['credit_note_status']=='pending_approval'
    call(client,sales,'cases/'+row['id']+'/close',row,expected=409,message='The customer resolution has been completed.')
    credit=client.get('/api/v1/finance/documents/'+row['resolution']['credit_note_id'],headers=sales['owner']).json()
    approve(client,sales,credit,actor='owner')
    row=case_action(client,sales,row,'close',message='The credit has been issued and the customer informed.')
    assert row['status']=='closed'
    assert db.scalar(select(func.count(m.Notification.id)).join(m.Event,m.Event.id==m.Notification.event_id).where(m.Event.case_id==uuid.UUID(row['id']),m.Event.kind=='closed',m.Notification.recipient=='priya@example.com'))==1
    assert db.scalar(select(func.sum(stock.Ledger.quantity_in-stock.Ledger.quantity_out)).where(stock.Ledger.company_id==sales['company'],stock.Ledger.bin_id==b.id))==0
    dashboard=client.get('/api/v1/service/dashboard',headers=sales['owner']).json();assert dashboard['closed']==1 and D(dashboard['dispositions']['scrap'])==1
    sent=[];notifications.deliver(db,limit=1000,company_id=sales['company'],transport=lambda msg:sent.append(msg));assert sent and all(msg['To'] for msg in sent)
    customer_mail=[msg for msg in sent if msg['To']=='priya@example.com']
    assert customer_mail and all('/support/track#'+ident+':'+key in msg.get_content() for msg in customer_mail)
    assert all(n.status=='submitted' for n in db.scalars(select(m.Notification).where(m.Notification.case_id==uuid.UUID(row['id']))))

def test_return_caps_inspection_hold_and_restock(client,sales,db,finance):
    inv,order=invoice(client,sales,db);row=complaint(client,sales,order)
    payload=cmd(row,reference='Return evidence',lines=[{'order_line_id':row['lines'][0]['id'],'quantity':1}])
    url='/api/v1/service/cases/'+row['id']+'/authorize-return'
    first=client.post(url,headers=sales['owner'],json=payload);assert first.status_code==200,first.text
    assert client.post(url,headers=sales['owner'],json=payload).json()==first.json()
    row=first.json()
    call(client,sales,'cases/'+row['id']+'/review-return',version=row['rma']['version'],decision='approve',reference='Own return review',expected=403)
    row=call(client,sales,'cases/'+row['id']+'/review-return',version=row['rma']['version'],decision='approve',reference='Independent review',actor='finance')
    second=complaint(client,sales,order)
    case_action(client,sales,second,'authorize-return',reference='Duplicate returned item',lines=[{'order_line_id':second['lines'][0]['id'],'quantity':1}],expected=409)
    case_action(client,sales,row,'resolve',actor='finance',kind='credit_note',invoice_id=inv['id'],reference='Too early',root_cause='Damaged during transit handling.',message='A full credit has been requested.',expected=409)

def test_customer_scope_sla_and_notification_failure(client,sales,db):
    order=accepted(client,sales)
    customer_role=db.scalar(select(Role).where(Role.code=='customer',Role.company_id.is_(None)))
    person=User(company_id=sales['company'],email='customer@example.com',full_name='Customer contact',password_hash=sales['accounts']['owner'].password_hash,roles=[customer_role]);db.add(person);db.flush()
    db.add(CustomerAccess(company_id=sales['company'],user_id=person.id,customer_id=sales['customer'].id));db.commit();sales['accounts']['portal']=person;sales['portal']=header(sign_in(client,sales['accounts'],'portal'))
    context=client.get('/api/v1/service/orders/'+order['id'],headers=sales['portal']);assert context.status_code==200
    row=complaint(client,sales,order)
    public=client.get('/api/v1/service/cases/'+row['id'],headers=sales['portal']).json();assert 'notifications' not in public and 'root_cause' not in public
    audit_role=db.scalar(select(Role).where(Role.code=='auditor',Role.company_id.is_(None)))
    auditor=User(company_id=sales['company'],email='service-audit@example.com',full_name='Service auditor',password_hash=person.password_hash,roles=[audit_role]);db.add(auditor);db.commit()
    sales['accounts']['auditor']=auditor;sales['auditor']=header(sign_in(client,sales['accounts'],'auditor'))
    case_action(client,sales,row,'comment',actor='auditor',expected=403,message='A read-only role cannot respond to the case')
    catalog=client.get('/api/v1/service/catalog',headers=sales['auditor']).json();assert not any(a['can_manage'] for a in catalog)
    case_action(client,sales,row,'update',actor='portal',expected=403,status='in_progress',message='Unauthorized status change')
    record=db.get(m.Case,uuid.UUID(row['id']));record.resolution_due=utcnow()-timedelta(hours=1);db.commit()
    v.sla_sweep(db);db.flush();v.sla_sweep(db)
    assert db.scalar(select(func.count(m.Event.id)).where(m.Event.case_id==record.id,m.Event.kind=='sla_escalated'))==1
    notifications.deliver(db,limit=1000,company_id=sales['company'],transport=lambda msg:(_ for _ in ()).throw(RuntimeError('secret provider response')))
    assert all(n.status=='retry' and 'secret' not in n.last_error for n in db.scalars(select(m.Notification).where(m.Notification.case_id==record.id)))

def test_refund_follows_paid_invoice_return_credit_and_bank_approval(client,sales,db,finance):
    inv,order=invoice(client,sales,db)
    paid=D(inv['amount'])/2
    receipt=finance_call(client,sales,'receipts',customer_id=str(sales['customer'].id),bank_account_id=finance['bank']['id'],amount=str(paid),posted_on=sales['today'],reference='Part payment of original invoice')
    receipt=approve(client,sales,receipt)
    finance_call(client,sales,'documents/'+receipt['id']+'/allocate',version=receipt['version'],reference='Original invoice part settlement',lines=[{'invoice_id':inv['id'],'amount':str(paid)}])
    row=complaint(client,sales,order);row,b=receive_return(client,sales,db,row,order,inspection='damaged',disposition='scrap')
    row=case_action(client,sales,row,'resolve',actor='finance',kind='refund',invoice_id=inv['id'],reference='Refund agreement',root_cause='Packaging damaged during delivery handling.',message='The paid invoice will be refunded in full.')
    credit=client.get('/api/v1/finance/documents/'+row['resolution']['credit_note_id'],headers=sales['owner']).json();credit=approve(client,sales,credit,actor='owner')
    refund=finance_call(client,sales,'refunds',credit_id=credit['id'],bank_account_id=finance['bank']['id'],amount=str(paid),posted_on=sales['today'],reference='Bank refund transaction',note='Customer return refund evidence')
    case_action(client,sales,row,'link-refund',actor='finance',refund_id=refund['id'],expected=422)
    refund=approve(client,sales,refund)
    row=case_action(client,sales,row,'link-refund',actor='finance',refund_id=refund['id'])
    row=case_action(client,sales,row,'close',message='The approved refund is paid and the complaint resolved.')
    assert row['status']=='closed' and row['resolution']['refund_status']=='posted'
    assert D(row['resolution']['refund_total'])==paid

def test_replacement_is_canonical_order_and_closure_waits_for_delivery(client,sales,db,finance):
    carton=db.scalar(select(master.Uom).where(master.Uom.company_id==sales['company'],master.Uom.code=='CTN'))
    sales['product'].sales_uom_id=carton.id;sales['product'].sales_conversion_factor=2;sales['product'].standard_selling_price=200;db.commit()
    inv,order=invoice(client,sales,db);row=complaint(client,sales,order);row,b=receive_return(client,sales,db,row,order)
    role=db.scalar(select(Role).where(Role.code=='owner',Role.company_id.is_(None)))
    sales['accounts']['finance'].roles=[role];db.commit()
    row=case_action(client,sales,row,'resolve',actor='finance',kind='replacement',invoice_id=inv['id'],reference='Replacement agreement',root_cause='Customer packaging was damaged by transit handling.',message='Returned goods are credited and a replacement order is created.')
    replacement_id=row['resolution']['replacement_order_id']
    replacement=client.get('/api/v1/sales/orders/'+replacement_id,headers=sales['owner']).json()
    assert replacement['status']=='draft' and replacement['source_reference']=='service:'+row['id']
    assert replacement['lines'][0]['uom_id']==str(sales['uom'].id) and D(replacement['lines'][0]['quantity'])==1
    credit=client.get('/api/v1/finance/documents/'+row['resolution']['credit_note_id'],headers=sales['owner']).json();approve(client,sales,credit,actor='owner')
    case_action(client,sales,row,'close',message='The replacement order has been arranged.',expected=409)
    from test_sales import action
    from wms_support import fulfil
    replacement=action(client,sales,replacement,'confirm',actor='owner');replacement=action(client,sales,replacement,'release-credit',actor='owner')
    warehouse=db.scalar(select(master.Warehouse).where(master.Warehouse.company_id==sales['company']))
    staging=db.scalar(select(master.Bin).where(master.Bin.company_id==sales['company'],master.Bin.area_type=='dispatch'))
    replacement=fulfil(client,sales,replacement,{'warehouse_id':str(warehouse.id),'dispatch':str(staging.id)})
    replacement=action(client,sales,replacement,'handoff',actor='owner',to_status='delivered',physical_action_completed=True,lines=[{'order_line_id':l['id'],'quantity':l['quantity']} for l in replacement['lines']],note='Replacement pickup verified',evidence_reference='Replacement POD')
    row=case_action(client,sales,row,'close',message='Replacement delivery has been verified and the original invoice credited.')
    assert row['status']=='closed'

def test_partial_carton_credit_uses_base_quantity_and_cannot_overcredit(client,sales,db,finance):
    carton=db.scalar(select(master.Uom).where(master.Uom.company_id==sales['company'],master.Uom.code=='CTN'))
    assert carton
    sales['product'].sales_uom_id=carton.id;sales['product'].sales_conversion_factor=12;sales['customer'].credit_limit=100000;db.commit()
    inv,order=invoice(client,sales,db)
    original=inv['data']['lines'][0];assert D(original['base_quantity'])==12
    notes=[]
    for n in range(3):
        credit=finance_call(client,sales,'credit-notes',invoice_id=inv['id'],reference='Partial carton '+str(n),note='Physical return in base UOM',lines=[{'line_key':original['key'],'base_quantity':'4'}]);notes.append(credit)
    assert sum((D(n['amount']) for n in notes),D(0))==D(inv['amount'])
    result=client.post('/api/v1/finance/credit-notes',headers=sales['owner'],json=cmd(invoice_id=inv['id'],reference='Excess',note='Excess credit',lines=[{'line_key':original['key'],'base_quantity':'1'}]))
    assert result.status_code==409

def test_return_hold_supplier_dispatch_and_encrypted_evidence(client,sales,db,finance):
    inv,order=invoice(client,sales,db);row=complaint(client,sales,order)
    from PIL import Image
    from io import BytesIO
    content=BytesIO();Image.new('RGB',(2,2),'white').save(content,format='PNG');raw=content.getvalue()
    response=client.post('/api/v1/service/cases/'+row['id']+'/attachments',headers=sales['owner'],files={'file':('damage.png',raw,'image/png')})
    assert response.status_code==200,response.text
    attachment=db.get(m.Attachment,uuid.UUID(response.json()['id']));assert attachment.encrypted!=raw
    assert client.get('/api/v1/service/cases/'+row['id']+'/attachments/'+str(attachment.id),headers=sales['other']).status_code==404
    assert client.get('/api/v1/service/cases/'+row['id']+'/attachments/'+str(attachment.id),headers=sales['owner']).content==raw
    bad=client.post('/api/v1/service/cases/'+row['id']+'/attachments',headers=sales['owner'],files={'file':('bad.png',b'<svg>not a PNG</svg>','image/png')});assert bad.status_code==422
    row=client.get('/api/v1/service/cases/'+row['id'],headers=sales['owner']).json()
    row,b=receive_return(client,sales,db,row,order,inspection='damaged',disposition='hold')
    receipt=row['rma']['lines'][0]['receipts'][0];assert not receipt['dispositions']
    public=v.output(db,db.get(m.Case,uuid.UUID(row['id'])),public=True)
    public_receipt=public['rma']['lines'][0]['receipts'][0]
    assert 'unit_cost' not in public_receipt and 'bin_id' not in public_receipt
    assert public_receipt['inspection']['findings']==''
    assert not v.return_complete(db,db.get(m.Case,uuid.UUID(row['id'])))
    supplier=db.scalar(select(master.Supplier).where(master.Supplier.company_id==sales['company'],master.Supplier.status=='approved'))
    row=call(client,sales,'cases/'+row['id']+'/disposition',version=row['rma']['version'],receipt_id=receipt['id'],disposition='supplier_return',quantity=1,supplier_id=str(supplier.id),reference='Supplier return dispatch evidence')
    from app.finance import posting as f
    assert f.balance(db,sales['accounts']['owner'],'SUPPLIER_RETURN')==60
    assert v.return_complete(db,db.get(m.Case,uuid.UUID(row['id'])))

def test_legacy_partial_credit_keeps_correct_remaining_return_quantity(client,sales,db,finance):
    from test_sales import create,action
    from wms_support import setup,fulfil
    bins=setup(client,sales,db)
    order=create(client,sales,lines=[{'product_id':str(sales['product'].id),'quantity':'3'}])
    order=action(client,sales,order,'confirm');order=action(client,sales,order,'release-credit');order=fulfil(client,sales,order,bins)
    order=action(client,sales,order,'handoff',actor='owner',to_status='delivered',physical_action_completed=True,lines=[{'order_line_id':l['id'],'quantity':l['quantity']} for l in order['lines']],note='Original delivery evidence',evidence_reference='LEGACY-POD')
    inv=client.get('/api/v1/finance/documents?kind=customer_invoice',headers=sales['owner']).json()['items'][0];original=inv['data']['lines'][0]
    first=finance_call(client,sales,'credit-notes',invoice_id=inv['id'],reference='Earlier partial invoice credit',note='One item credited',lines=[{'line_key':original['key'],'quantity':'1'}])
    pending=db.get(fm.Document,uuid.UUID(first['id']));legacy={**pending.data['lines'][0],'base_quantity':original['base_quantity']};legacy.pop('quantity_basis',None);pending.data={**pending.data,'lines':[legacy]};db.commit()
    approve(client,sales,first)
    remaining=finance_call(client,sales,'credit-notes',invoice_id=inv['id'],reference='Remaining return credit',note='Remaining two base units returned',lines=[{'line_key':original['key'],'base_quantity':'2'}])
    assert D(first['amount'])+D(remaining['amount'])==D(inv['amount'])

def test_wrong_item_return_identifies_actual_sku_and_keeps_its_cost_private(client,sales,db,finance):
    inv,order=invoice(client,sales,db)
    actual=master.Product(company_id=sales['company'],code='ACTUAL-CUP',name='Actual returned paper cup',uom_id=sales['uom'].id,purchase_uom_id=sales['uom'].id,sales_uom_id=sales['uom'].id,standard_cost=80,standard_selling_price=120)
    db.add(actual);db.commit()
    line=order['lines'][0]
    row=complaint(client,sales,order,category='wrong_item',lines=[{'order_line_id':line['id'],'quantity':'1','issue':'Paper cup received instead of the expected item','received_description':'Paper cup with a different packing label'}])
    row=case_action(client,sales,row,'authorize-return',reference='Confirmed wrong SKU on carton',lines=[{'order_line_id':line['id'],'quantity':'1','actual_product_id':str(actual.id)}])
    assert row['rma']['lines'][0]['product_code']=='ACTUAL-CUP'
    row=call(client,sales,'cases/'+row['id']+'/review-return',version=row['rma']['version'],actor='finance',decision='approve',reference='Wrong-item evidence reviewed')
    warehouse=db.scalar(select(master.Warehouse).where(master.Warehouse.company_id==sales['company']))
    b=master.Bin(company_id=sales['company'],warehouse_id=warehouse.id,code='WRONG-ITEM-HOLD',name='Wrong item hold',area_type='returns');db.add(b);db.commit()
    row=call(client,sales,'cases/'+row['id']+'/receive',version=row['rma']['version'],order_line_id=line['id'],quantity='1',bin_id=str(b.id),reference='Actual SKU physically received')
    entry=db.scalar(select(stock.Ledger).where(stock.Ledger.company_id==sales['company'],stock.Ledger.bin_id==b.id))
    assert entry.product_id==actual.id
    public=v.output(db,db.get(m.Case,uuid.UUID(row['id'])),public=True)
    assert 'unit_cost' not in public['rma']['lines'][0]['receipts'][0]
    from app.finance import posting as f
    assert f.balance(db,sales['accounts']['owner'],'COGS')==60
