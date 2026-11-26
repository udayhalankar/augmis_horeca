import uuid
from datetime import timedelta
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
import pytest
from app.db.models import utcnow
from app.work import models as m, service as v
from app.work.mail import deliver
from test_sales import sales, cmd

def call(client,sales,path,actor='owner',**values):
    r=client.post('/api/v1/work/'+path,headers=sales[actor],json=cmd(**values));assert r.status_code==200,r.text;return r.json()

def new(client,sales,actor='owner',**values):
    return call(client,sales,'tasks',actor,title='Confirm supplier dispatch appointment',description='Call the supplier and confirm the receiving slot.',
        assigned_to=str(sales['accounts'][actor].id),due_at=(utcnow()+timedelta(hours=2)).isoformat(),**values)

def test_manual_lifecycle_replay_assignment_and_history(client,sales,db):
    data=cmd(title='Confirm receiving slot',description='Coordinate with the warehouse supervisor.',assigned_to=str(sales['accounts']['field'].id),due_at=(utcnow()+timedelta(hours=2)).isoformat())
    url='/api/v1/work/tasks';r=client.post(url,headers=sales['owner'],json=data);assert r.status_code==200,r.text;row=r.json()
    assert client.post(url,headers=sales['owner'],json=data).json()==row
    assert client.post(url,headers=sales['owner'],json={**data,'title':'Different task'}).status_code==409
    assert client.get(url+'/'+row['id'],headers=sales['other']).status_code==404
    assert client.get(url+'/'+row['id'],headers=sales['field']).status_code==200
    assert client.get(url+'/'+row['id'],headers=sales['finance']).status_code==200 # authorized company manager
    started=call(client,sales,'tasks/'+row['id']+'/action',actor='field',version=row['version'],action='start',note='Calling the supplier now.')
    assert client.post(url+'/'+row['id']+'/action',headers=sales['field'],json=cmd(version=row['version'],action='complete',note='Stale update')).status_code==409
    completed=call(client,sales,'tasks/'+row['id']+'/action',actor='field',version=started['version'],action='complete',note='Appointment confirmed.')
    assert completed['status']=='completed';assert len(completed['history'])==3
    with pytest.raises(DBAPIError):
        with db.begin_nested():db.execute(text('DELETE FROM work_events WHERE task_id=:id'),{'id':uuid.UUID(row['id'])})

def test_assignment_validation_and_personal_notifications(client,sales,db):
    row=new(client,sales,'field')
    assert client.post('/api/v1/work/tasks',headers=sales['field'],json=cmd(title='Unauthorized assignment',description='Cannot assign another colleague.',assigned_to=str(sales['accounts']['owner'].id),due_at=(utcnow()+timedelta(days=1)).isoformat())).status_code==403
    assert client.post('/api/v1/work/tasks/'+row['id']+'/action',headers=sales['owner'],json=cmd(version=row['version'],action='assign',note='Invalid company assignment',assigned_to=str(sales['accounts']['other'].id))).status_code==422
    notifications=client.get('/api/v1/work/notifications',headers=sales['field']).json()['items'];assert len(notifications)==1
    ident=notifications[0]['id']
    assert client.post('/api/v1/work/notifications/'+ident+'/read',headers=sales['owner'],json=cmd()).status_code==404
    call(client,sales,'notifications/'+ident+'/read',actor='field')
    assert client.get('/api/v1/work/unread-count',headers=sales['field']).json()['count']==0
    assert client.get('/api/v1/work/tasks/'+row['id'],headers=sales['other']).status_code==404

def test_duplicate_detection_resolution_recurrence_and_no_manual_bypass(client,sales,db,monkeypatch):
    signal={'key':'low_inventory:test','id':sales['product'].id,'code':'Test stock','facts':{'available':'2'},'preferred':None}
    monkeypatch.setattr(v,'detect',lambda db,company,kind,lead:[signal] if kind=='low_inventory' else [])
    first=call(client,sales,'evaluate');assert first['created']==1
    assert call(client,sales,'evaluate')['created']==0
    row=db.scalar(select(m.Task).where(m.Task.company_id==sales['company']));assert row.assigned_to is not None
    # Sales staff cannot access warehouse facts even if they know the ID.
    assert client.get('/api/v1/work/tasks/'+str(row.id),headers=sales['field']).status_code==404
    assert client.post('/api/v1/work/tasks/'+str(row.id)+'/action',headers=sales['owner'],json=cmd(version=row.version,action='complete',note='Try bypassing the stock condition')).status_code==409
    monkeypatch.setattr(v,'detect',lambda *args:[]);assert call(client,sales,'evaluate')['resolved']==1
    db.refresh(row);assert row.status=='resolved'
    monkeypatch.setattr(v,'detect',lambda db,company,kind,lead:[signal] if kind=='low_inventory' else [])
    assert call(client,sales,'evaluate')['reopened']==1;db.refresh(row);assert row.episode==2
    assert len(list(db.scalars(select(m.Task).where(m.Task.company_id==sales['company']))))==1

def test_escalation_once_and_rule_configuration(client,sales,db,monkeypatch):
    row=new(client,sales,'field');task=db.get(m.Task,uuid.UUID(row['id']));task.due_at=utcnow()-timedelta(hours=26);db.commit()
    monkeypatch.setattr(v,'detect',lambda *args:[])
    assert call(client,sales,'evaluate')['escalated']==1
    assert call(client,sales,'evaluate')['escalated']==0
    assert client.get('/api/v1/work/notifications',headers=sales['owner']).json()['total']==1
    assert client.get('/api/v1/work/rules',headers=sales['field']).status_code==403
    rules=client.get('/api/v1/work/rules',headers=sales['owner']).json();assert len(rules)==9
    rule=rules[0];rule.pop('last_run_at');kind=rule.pop('kind');rule['due_hours']=3
    call(client,sales,'rules/'+kind,**rule)
    assert client.post('/api/v1/work/rules/'+kind,headers=sales['owner'],json=cmd(**rule)).status_code==409

def test_outbox_retry_demo_suppression_and_access_revocation(client,sales,db):
    new(client,sales);notice=db.scalar(select(m.Notification).where(m.Notification.company_id==sales['company']))
    deliver(db,company_id=sales['company']);db.refresh(notice);assert notice.email_status=='suppressed_demo'
    notice.email_status='queued';notice.next_attempt=utcnow();db.commit();messages=[]
    deliver(db,transport=messages.append,company_id=sales['company']);assert len(messages)==1
    db.refresh(notice);assert notice.email_status=='submitted'
    deliver(db,transport=messages.append,company_id=sales['company']);assert len(messages)==1
    notice.email_status='queued';notice.next_attempt=utcnow();notice.attempts=7;db.commit()
    def broken(message):raise RuntimeError('Sensitive provider response')
    deliver(db,transport=broken,company_id=sales['company']);db.refresh(notice);assert notice.email_status=='failed' and 'Sensitive' not in notice.last_error
    call(client,sales,'notifications/'+str(notice.id)+'/retry');db.refresh(notice);assert notice.attempts==0
    person=sales['accounts']['owner'];person.is_active=False;db.commit()
    deliver(db,transport=messages.append,company_id=sales['company']);db.refresh(notice);assert notice.email_status=='suppressed_access'

def test_real_low_stock_detector_includes_zero_balance_product(client,sales,db):
    from app.masters import models as master
    from app.work.detectors import detect
    wh=master.Warehouse(company_id=sales['company'],code='WORK-WH',name='Work test warehouse');db.add(wh)
    sales['product'].reorder_level=5;db.commit()
    signals=list(detect(db,sales['company'],'low_inventory'));assert len(signals)==1
    assert signals[0]['facts']['available']=='0'
    call(client,sales,'evaluate')
    assert db.scalar(select(m.Task).where(m.Task.company_id==sales['company'],m.Task.kind=='low_inventory'))

def test_real_margin_repeat_credit_and_delivery_sources(client,sales,db):
    from decimal import Decimal as D
    from datetime import date
    from app.sales import models as sm
    from app.logistics.models import Delivery
    from app.work.detectors import detect
    from test_sales import create
    company=sales['company'];p=sales['product'];p.standard_cost=D(120);p.minimum_margin=D(20);db.commit()
    quote=create(client,sales,'quotations');order=create(client,sales)
    assert len(list(detect(db,company,'margin_below_floor')))==2
    q=db.get(sm.Quotation,uuid.UUID(quote['id']));q.status='approved'
    o=db.get(sm.SalesOrder,uuid.UUID(order['id']));o.commercial_status='approved';o.status='credit_approved';o.confirmed_at=utcnow()-timedelta(days=15)
    profile=sm.RepeatProfile(company_id=company,customer_id=sales['customer'].id,product_id=p.id,cycle_days=7,reminder_days_before=1)
    db.add(profile);db.add(sm.CreditPosition(company_id=company,customer_id=sales['customer'].id,as_of_date=date.fromisoformat(sales['today']),currency='INR',outstanding=D(2000),overdue=D(0),source_reference='Verified test balance',verified_by=sales['accounts']['owner'].id))
    delivery=Delivery(company_id=company,code='WORK-DELIVERY',order_id=o.id,planned_date=date.fromisoformat(sales['today']),promised_date=date.fromisoformat(sales['today']),status='failed',created_by=sales['accounts']['owner'].id,latitude=12.9,longitude=77.5,data={})
    db.add(delivery);db.commit()
    assert not list(detect(db,company,'margin_below_floor'))
    assert len(list(detect(db,company,'missed_repeat_order')))==1
    assert len(list(detect(db,company,'credit_exceeded')))==1
    assert len(list(detect(db,company,'failed_delivery')))==1
    o.confirmed_at=utcnow();delivery.status='planned';db.commit()
    assert not list(detect(db,company,'missed_repeat_order'))
    assert not list(detect(db,company,'failed_delivery'))

def test_real_late_po_unmatched_invoice_and_expiry_sources(client,sales,db):
    from decimal import Decimal as D
    from datetime import date
    from app.procurement import models as pm
    from app.onboarding import models as om
    from app.work.detectors import detect
    company=sales['company'];day=date.fromisoformat(sales['today']);uom=sales['uom'].id
    po=pm.Document(company_id=company,code='WORK-PO',kind='po',status='acknowledged',created_by=sales['accounts']['owner'].id,currency='INR',due_on=day-timedelta(days=1),data={'freight':'0','other_charges':'0','charges_tax_rate':'0'})
    db.add(po);db.flush()
    line=pm.Line(company_id=company,document_id=po.id,product_id=sales['product'].id,uom_id=uom,base_uom_id=uom,quantity=10,base_quantity=10,factor=1)
    db.add(line);db.flush()
    invoice=pm.Document(company_id=company,code='WORK-INV',kind='invoice',status='received',parent_id=po.id,created_by=sales['accounts']['owner'].id,currency='INR',total_amount=0,data={'declared_total':'0','freight':'0','other_charges':'0','charges_tax_rate':'0'})
    db.add(invoice);db.flush()
    db.add(pm.Line(company_id=company,document_id=invoice.id,source_line_id=line.id,product_id=sales['product'].id,uom_id=uom,base_uom_id=uom,quantity=2,base_quantity=2,factor=1))
    app=om.Application(company_id=company,code='WORK-SUPPLIER',token_hash=uuid.uuid4().hex,status='submitted',data={});db.add(app);db.flush()
    doc=om.Document(company_id=company,application_id=app.id,kind='gst',filename='gst-certificate.pdf',content_type='application/pdf',size_bytes=10,storage_key='work-test',sha256='a'*64,expires_on=day-timedelta(days=1),status='verified')
    db.add(doc);db.commit()
    assert len(list(detect(db,company,'late_po')))==1
    signals=list(detect(db,company,'unmatched_invoice'));assert len(signals)==1 and 'accepted_grn_quantity_exceeded' in signals[0]['facts']['reasons']
    assert len(list(detect(db,company,'document_expiry')))==1
    po.status='received';invoice.status='approved';doc.status='superseded';db.commit()
    for kind in ('late_po','unmatched_invoice','document_expiry'):assert not list(detect(db,company,kind))

def test_real_overdue_ar_uses_finance_allocations(client,sales,db):
    from app.work.detectors import detect
    from test_finance import activate
    from test_sales import position
    position(client,sales,outstanding='500',overdue='200');activate(client,sales,db)
    signals=list(detect(db,sales['company'],'overdue_invoice'));assert len(signals)==1
    assert signals[0]['facts']['outstanding']=='200.0000'

def test_clarification_notification_reaches_requester_without_approval_authority(client,sales,db):
    from decimal import Decimal as D
    from app.crm.models import Expense
    row=Expense(company_id=sales['company'],executive_id=sales['accounts']['field'].id,expense_date=utcnow().date(),category='travel',amount=D(1500),description='Travel for assigned restaurant visits',status='submitted')
    db.add(row);db.commit()
    r=client.post('/api/v1/approvals/refresh',headers=sales['owner'],json=cmd());assert r.status_code==200,r.text
    request=client.get('/api/v1/approvals/requests?view=all',headers=sales['owner']).json()['items'][0]
    r=client.post('/api/v1/approvals/requests/'+request['id']+'/decision',headers=sales['owner'],json=cmd(version=request['version'],action='clarify',note='Please attach the visit travel evidence.'));assert r.status_code==200,r.text
    call(client,sales,'evaluate')
    notes=client.get('/api/v1/work/notifications',headers=sales['field']).json()['items']
    assert any('clarification' in n['body'] for n in notes)
    assert any('Approval action required' in n['title'] for n in notes)

def test_supplier_portal_cannot_access_internal_tasks(client,sales,db):
    from app.db.models import Role,User
    from test_foundation import sign_in,header
    role=db.scalar(select(Role).where(Role.company_id.is_(None),Role.code=='supplier'))
    user=User(company_id=sales['company'],email='external-work@example.com',full_name='External supplier',password_hash=sales['accounts']['field'].password_hash,roles=[role])
    db.add(user);db.commit();sales['accounts']['external']=user;headers=header(sign_in(client,sales['accounts'],'external'))
    for path in ('catalog','tasks','notifications','dashboard','rules'):
        assert client.get('/api/v1/work/'+path,headers=headers).status_code==403
