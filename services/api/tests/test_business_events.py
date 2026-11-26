import uuid
import pytest
from sqlalchemy import select,func,text
from sqlalchemy.exc import DBAPIError
from fastapi import HTTPException
from app.business_events import service as v,models as m
from app.wms import models as wm
from app.work.models import Task
from app.masters.models import Warehouse,Supplier
from app.sales.models import SalesOrder
from test_sales import sales,create,action,position,accepted
from wms_support import setup,stock,post

def deliveries(db,company,kind=None):
    q=select(m.Delivery).join(m.Event,m.Event.id==m.Delivery.event_id).where(m.Delivery.company_id==company)
    if kind:q=q.where(m.Event.event_type==kind)
    return list(db.scalars(q))

def test_transactional_publish_dedupe_and_immutable_history(client,sales,db):
    actor=sales['accounts']['owner'];ident=uuid.uuid4()
    count=db.scalar(select(func.count()).select_from(m.Event))
    with pytest.raises(RuntimeError):
        with db.begin_nested():
            v.emit(db,actor,'packing.completed','sales_order',ident,{'reference':'rollback'},'rollback')
            raise RuntimeError('source command failed')
    assert db.scalar(select(func.count()).select_from(m.Event))==count
    row=v.emit(db,actor,'packing.completed','sales_order',ident,{'reference':'SO-DEMO'},'once')
    assert v.emit(db,actor,'packing.completed','sales_order',ident,{'reference':'SO-DEMO'},'once').id==row.id
    with pytest.raises(HTTPException) as error:v.emit(db,actor,'packing.completed','sales_order',ident,{'reference':'different'},'once')
    assert error.value.status_code==409
    assert len(deliveries(db,sales['company']))==1
    for query in ['UPDATE business_events SET schema_version=2 WHERE id=:id','DELETE FROM business_events WHERE id=:id']:
        with pytest.raises(DBAPIError):
            with db.begin_nested():db.execute(text(query),{'id':row.id})

def test_retry_rolls_back_effect_and_preserves_attempts(client,sales,db,monkeypatch):
    from app.business_events import handlers
    actor=sales['accounts']['owner'];product=sales['product'];original=product.name
    event=v.emit(db,actor,'packing.completed','sales_order',uuid.uuid4(),{},'failure')
    delivery=deliveries(db,sales['company'])[0]
    def failing(*args):
        product.name='must roll back';db.flush();raise RuntimeError('internal detail')
    monkeypatch.setattr(handlers,'handle',failing)
    for _ in range(8):v.execute(db,event,delivery,actor)
    db.refresh(product);assert product.name==original
    assert delivery.status=='dead_letter' and delivery.attempts==8
    assert 'internal detail' not in delivery.last_message
    task=db.scalar(select(Task).where(Task.source_key=='business-handoff:'+str(delivery.id)))
    assert task and task.status=='open'
    v.retry(db,delivery,actor,'test');assert delivery.attempts==0
    monkeypatch.setattr(handlers,'handle',lambda *args:{'verified':True})
    v.execute(db,event,delivery,actor);v.execute(db,event,delivery,actor)
    assert delivery.status=='processed' and task.status=='resolved'
    history=list(db.scalars(select(m.Attempt).where(m.Attempt.delivery_id==delivery.id)))
    assert len(history)==10
    with pytest.raises(DBAPIError):
        with db.begin_nested():db.execute(text('UPDATE business_event_attempts SET message=\'changed\' WHERE id=:id'),{'id':history[0].id})

def test_confirm_reserves_once_and_company_worker_cannot_login(client,sales,db):
    locations=setup(client,sales,db,10)
    other=db.get(Warehouse,uuid.UUID(locations['warehouse2_id']));other.is_active=False;db.commit()
    position(client,sales)
    order=action(client,sales,create(client,sales),'confirm')
    assert order['status']=='confirmed'
    v.dispatch_company(db,sales['company'])
    db.expire_all();stored=db.get(SalesOrder,uuid.UUID(order['id']))
    assert stored.status=='allocated'
    assert len(list(db.scalars(select(wm.Reservation).where(wm.Reservation.order_id==stored.id))))==1
    handled=deliveries(db,sales['company'],'sales_order.confirmed')[0]
    assert handled.status=='processed'
    v.dispatch_company(db,sales['company']);assert handled.attempts==1
    actor=v.principal(db,sales['company'])
    from app.db.models import User
    assert not db.get(User,actor.id).is_active and not db.get(User,actor.id).roles

def test_credit_hold_is_blocked_without_stock_mutation(client,sales,db):
    setup(client,sales,db,10)
    order=action(client,sales,create(client,sales),'confirm')
    v.dispatch_company(db,sales['company'])
    row=deliveries(db,sales['company'],'sales_order.confirmed')[0]
    assert row.status=='blocked' and row.last_code=='credit_hold'
    assert not db.scalar(select(wm.Reservation.id).where(wm.Reservation.order_id==uuid.UUID(order['id'])))

def test_qc_and_shortage_are_inline_and_replay_safe(client,sales,db):
    locations=setup(client,sales,db,0);sales['product'].reorder_level=5;db.commit()
    stock(client,sales,locations,2)
    qc=deliveries(db,sales['company'],'grn.accepted')
    assert len(qc)==1 and qc[0].status=='processed'
    assert deliveries(db,sales['company'],'inventory.shortage')
    before=db.scalar(select(func.count()).select_from(wm.Ledger).where(wm.Ledger.company_id==sales['company']))
    v.execute(db,db.get(m.Event,qc[0].event_id),qc[0],sales['accounts']['owner'])
    assert db.scalar(select(func.count()).select_from(wm.Ledger).where(wm.Ledger.company_id==sales['company']))==before

def test_packed_order_missing_location_blocks_then_existing_delivery_preserved(client,sales,db):
    locations=setup(client,sales,db,10);order=accepted(client,sales)
    order=post(client,sales,'orders/'+order['id']+'/reserve',version=order['version'],warehouse_id=locations['warehouse_id'])
    order=post(client,sales,'orders/'+order['id']+'/pick',version=order['version'],staging_bin_id=locations['dispatch'],reservation_ids=[r['id'] for r in order['reservations']])
    assert deliveries(db,sales['company'],'pick.completed')[0].status=='processed'
    order=post(client,sales,'orders/'+order['id']+'/pack',version=order['version'],cartons=1,weight_kg=2,packing_reference='PACK-TEST')
    v.dispatch_company(db,sales['company'])
    row=deliveries(db,sales['company'],'packing.completed')[0]
    assert row.status=='blocked'
    result=client.post('/api/v1/logistics/deliveries',headers=sales['owner'],json={'command_id':str(uuid.uuid4()),'order_id':order['id'],'planned_date':sales['today'],'latitude':12.9716,'longitude':77.5946,'radius_m':200})
    assert result.status_code==200,result.text
    v.retry(db,row,sales['accounts']['owner'],'test');db.commit();v.dispatch_company(db,sales['company'])
    assert row.status=='processed' and row.result['delivery_id']==result.json()['id']

def test_event_api_permissions_scope_and_version(client,sales,db):
    event=v.emit(db,sales['accounts']['owner'],'packing.completed','sales_order',uuid.uuid4(),{'reference':'SO-SCOPE'},'scope');db.commit()
    row=deliveries(db,sales['company'])[0]
    assert client.get('/api/v1/events/catalog',headers=sales['field']).status_code==403
    from app.db.models import Role,User
    from test_foundation import sign_in,header
    role=db.scalar(select(Role).where(Role.code=='system_admin',Role.company_id.is_(None)))
    person=User(company_id=sales['company'],email='events-admin@example.com',full_name='Account administrator',password_hash=sales['accounts']['owner'].password_hash,roles=[role])
    db.add(person);db.commit();sales['accounts']['administrator']=person
    admin_header=header(sign_in(client,sales['accounts'],'administrator'))
    assert client.get('/api/v1/events/catalog',headers=admin_header).status_code==403
    assert client.get('/api/v1/events/items/'+str(row.id),headers=sales['other']).status_code==404
    response=client.get('/api/v1/events/items',headers=sales['owner']);assert response.status_code==200 and response.json()['total']==1
    assert client.post('/api/v1/events/items/'+str(row.id)+'/retry',headers=sales['owner'],json={'version':row.version}).status_code==409
    assert client.put('/api/v1/events/policy',headers=sales['owner'],json={'version':1,'warehouse_id':None,'reserve_on_confirmation':False,'delivery_on_packing':True}).status_code==200
    assert client.put('/api/v1/events/policy',headers=sales['owner'],json={'version':1}).status_code==409


from test_sales import committed_sales_company
from test_finance import finance,invoice,approve,call as finance_call,activate
from test_wms import inventory
from test_procurement import procurement,po_chain
from test_logistics import route,start,arrive,pod
from test_customer_service import complaint,receive_return


def test_supplier_notice_once_and_external_event_access_denied(client,sales,procurement,db):
    from app.work.models import SupplierNotice,Notification
    from app.work.mail import deliver_supplier
    _,_,_,_,_,po=po_chain(client,procurement)
    supplier=db.get(Supplier,uuid.UUID(procurement['supplier_id']))
    supplier.email='supplier-events@example.com';db.commit()
    assert deliveries(db,sales['company'],'po.approved')
    v.dispatch_company(db,sales['company']);db.expire_all()
    row=deliveries(db,sales['company'],'po.approved')[0]
    assert row.status=='processed',row.last_message
    notices=list(db.scalars(select(SupplierNotice).where(SupplierNotice.company_id==sales['company'])))
    assert len(notices)==1
    assert client.get('/api/v1/events/catalog',headers=procurement['vendor']).status_code==403
    v.dispatch_company(db,sales['company']);sent=[]
    deliver_supplier(db,transport=sent.append)
    assert len(sent)==1 and notices[0].status=='submitted'
    deliver_supplier(db,transport=sent.append);assert len(sent)==1


def test_delivery_receivable_repeat_and_receipt_use_canonical_finance(client,sales,route,db):
    from app.finance.models import Document
    activate(client,sales,db)
    run=start(client,sales,route);delivery=arrive(client,sales,run['stops'][0]);delivery=pod(client,sales,delivery,4)
    assert deliveries(db,sales['company'],'delivery.completed')
    v.dispatch_company(db,sales['company']);db.expire_all()
    row=deliveries(db,sales['company'],'delivery.completed')[0]
    assert row.status=='processed',row.last_message
    repeat=deliveries(db,sales['company'],'order.delivered')[0]
    assert repeat.status=='processed',repeat.last_message
    before=db.scalar(select(func.count()).select_from(Document).where(Document.company_id==sales['company'],Document.kind=='customer_invoice'))
    v.execute(db,db.get(m.Event,row.event_id),row,v.principal(db,sales['company']))
    assert db.scalar(select(func.count()).select_from(Document).where(Document.company_id==sales['company'],Document.kind=='customer_invoice'))==before==1


@pytest.mark.parametrize("inspection,disposition",[("accepted","restock"),("damaged","hold"),("quality_failure","hold"),("unidentified","hold")])
def test_posted_receipt_exposure_event_and_return_review(client,sales,db,finance,inspection,disposition):
    from app.finance.models import Document
    inv,order=invoice(client,sales,db)
    receipt=approve(client,sales,finance_call(client,sales,'receipts',customer_id=str(sales['customer'].id),bank_account_id=finance['bank']['id'],amount=118,posted_on=sales['today'],reference='EVENT-RECEIPT'))
    case=complaint(client,sales,order);case,_=receive_return(client,sales,db,case,order,inspection=inspection,disposition=disposition)
    assert deliveries(db,sales['company'],'receipt.posted') and deliveries(db,sales['company'],'rma.accepted')
    v.dispatch_company(db,sales['company']);db.expire_all()
    receipt_event=deliveries(db,sales['company'],'receipt.posted')[0]
    assert receipt_event.status=='processed',receipt_event.last_message
    ret=deliveries(db,sales['company'],'rma.accepted')[0]
    assert ret.status=='processed',ret.last_message
    assert ret.result['financial_approval_required']
    assert not db.scalar(select(Document.id).where(Document.company_id==sales['company'],Document.kind.in_(['credit_note','refund'])))
    assert db.scalar(select(Task.id).where(Task.company_id==sales['company'],Task.source_key=='rma-review:'+case['rma']['id']))


def test_two_workers_consume_one_delivery(engine,committed_sales_company):
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy.orm import Session
    from app.db.models import User
    ids=committed_sales_company
    with Session(engine) as db:
        actor=db.get(User,ids['actor'])
        v.emit(db,actor,'inventory.shortage','product',ids['product'],{'warehouse_id':str(uuid.uuid4()),'product_id':str(ids['product']),'quantity':'2'},'concurrent-failure')
        db.commit()
    def run(_):
        with Session(engine) as db:return v.dispatch_company(db,ids['company'])
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,range(2)))
    assert sum(results)==1
    with Session(engine) as db:
        row=deliveries(db,ids['company'])[0]
        assert row.attempts==1 and row.status=='retry'
        assert db.scalar(select(func.count()).select_from(m.Attempt).where(m.Attempt.delivery_id==row.id))==1



def test_packing_creates_delivery_from_verified_location_once(client,sales,db):
    from app.crm.models import CustomerLocation
    from app.logistics.models import Delivery
    locations=setup(client,sales,db,10);order=accepted(client,sales)
    db.add(CustomerLocation(company_id=sales['company'],executive_id=sales['accounts']['field'].id,customer_id=sales['customer'].id,latitude=12.97,longitude=77.59));db.commit()
    order=post(client,sales,'orders/'+order['id']+'/reserve',version=order['version'],warehouse_id=locations['warehouse_id'])
    order=post(client,sales,'orders/'+order['id']+'/pick',version=order['version'],staging_bin_id=locations['dispatch'],reservation_ids=[r['id'] for r in order['reservations']])
    order=post(client,sales,'orders/'+order['id']+'/pack',version=order['version'],cartons=1,weight_kg=2,packing_reference='VERIFIED-PACK')
    v.dispatch_company(db,sales['company']);db.expire_all()
    row=deliveries(db,sales['company'],'packing.completed')[0]
    assert row.status=='processed',row.last_message
    delivered=db.scalar(select(Delivery).where(Delivery.order_id==uuid.UUID(order['id'])))
    assert delivered.latitude==12.97 and delivered.status=='draft' and delivered.run_id is None
    assert delivered.data['collection_review_required']
    from types import SimpleNamespace
    from app.logistics import service as logistics
    pending_run=SimpleNamespace(id=uuid.uuid4(),run_date=delivered.planned_date,warehouse_id=uuid.UUID(locations['warehouse_id']))
    with pytest.raises(HTTPException) as error:logistics.assign_stops(db,pending_run,[delivered.id],sales['accounts']['owner'])
    assert error.value.detail['code']=='collection_terms_required'
    path='/api/v1/logistics/deliveries/'+str(delivered.id)+'/collection-terms'
    payload={'command_id':str(uuid.uuid4()),'version':delivered.version,'cod_due':'100','reference':'Verified payment terms'}
    assert client.post(path,headers=sales['field'],json=payload).status_code==403
    response=client.post(path,headers=sales['owner'],json=payload)
    assert response.status_code==200,response.text
    assert not response.json()['collection_review_required'] and response.json()['cod_due']=='100'
    assert client.post(path,headers=sales['owner'],json=payload).json()==response.json()
    assert client.post(path,headers=sales['owner'],json={**payload,'command_id':str(uuid.uuid4())}).status_code==409
    v.dispatch_company(db,sales['company'])
    assert db.scalar(select(func.count()).select_from(Delivery).where(Delivery.order_id==uuid.UUID(order['id'])))==1


def test_inline_qc_failure_rolls_back_source_and_event(client,sales,db,monkeypatch):
    from app.wms import service as w
    locations=setup(client,sales,db,0)
    post(client,sales,'receiving',supplier_id=locations['supplier_id'],supplier_po_reference='QC-ROLLBACK',delivery_reference='QC-ROLLBACK',bin_id=locations['receiving'],lines=[{'product_id':locations['product_id'],'expected_quantity':5,'received_quantity':5}])
    before=db.scalar(select(func.count()).select_from(wm.Ledger).where(wm.Ledger.company_id==sales['company']))
    def broken(*args):raise RuntimeError('Acceptance posting unavailable')
    monkeypatch.setattr(w,'apply_quality_acceptance',broken)
    with pytest.raises(RuntimeError):
        client.post('/api/v1/wms/qc',headers=sales['owner'],json={'command_id':str(uuid.uuid4()),'product_id':locations['product_id'],'bin_id':locations['receiving'],'accepted_quantity':5,'note':'Should roll back'})
    assert not deliveries(db,sales['company'],'grn.accepted')
    assert db.scalar(select(func.count()).select_from(wm.Ledger).where(wm.Ledger.company_id==sales['company']))==before
    assert not db.scalar(select(wm.Operation.id).where(wm.Operation.company_id==sales['company'],wm.Operation.kind=='qc'))


def test_partial_pod_has_its_own_ar_event_without_marking_order_delivered(client,sales,route,db):
    from app.finance.models import Document
    activate(client,sales,db)
    run=start(client,sales,route);delivery=arrive(client,sales,run['stops'][0]);pod(client,sales,delivery,2,outcome='partial',reason='Customer accepted part of delivery')
    v.dispatch_company(db,sales['company']);db.expire_all()
    row=deliveries(db,sales['company'],'delivery.partial')[0]
    assert row.status=='processed',row.last_message
    assert not deliveries(db,sales['company'],'order.delivered')
    assert db.scalar(select(func.count()).select_from(Document).where(Document.company_id==sales['company'],Document.kind=='customer_invoice'))==1
