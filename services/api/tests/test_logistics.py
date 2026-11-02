import base64
import uuid
from datetime import date, timedelta
from decimal import Decimal
import pytest
from sqlalchemy import select, func, text
from app.db.models import User, Role, utcnow
from app.masters import models as master
from app.logistics import models as logistics
from app.wms import models as stock
from test_sales import sales, accepted, cmd
from test_foundation import sign_in, header
from wms_support import setup, post

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=')

def gps(**changes):
    return dict(latitude=12.97, longitude=77.59, accuracy_m=10, captured_at=utcnow().isoformat(), **changes)

def call(client, sales, path, item=None, actor='owner', **values):
    response=client.post('/api/v1/logistics/'+path,headers=sales[actor],json=cmd(item,**values))
    assert response.status_code==200,response.text
    return response.json()

@pytest.fixture
def route(client,sales,db):
    bins=setup(client,sales,db)
    role=db.scalar(select(Role).where(Role.code=='driver',Role.company_id.is_(None)))
    user=User(company_id=sales['company'],email='driver@example.com',full_name='Test Driver',password_hash=sales['accounts']['field'].password_hash,roles=[role])
    db.add(user);db.flush();sales['accounts']['driver']=user
    carrier=master.Transporter(company_id=sales['company'],code='TEST-CARRIER',name='Test carrier')
    db.add(carrier);db.flush()
    person=master.Driver(company_id=sales['company'],code='TEST-DRIVER',name='Test driver',user_id=user.id,license_number='TEST-LICENCE',license_expiry=date.fromisoformat(sales['today'])+timedelta(days=90),transporter_id=carrier.id)
    db.add(person);db.flush()
    vehicle=master.Vehicle(company_id=sales['company'],code='TEST-VAN',name='Test van',registration_number='TEST-001',capacity_kg=100,driver_id=person.id,transporter_id=carrier.id)
    returns=master.Bin(company_id=sales['company'],code='TEST-RETURN',name='Returns',warehouse_id=uuid.UUID(bins['warehouse_id']),area_type='returns')
    db.add_all([vehicle,returns]);db.commit()
    sales['driver']=header(sign_in(client,sales['accounts'],'driver'))
    order=accepted(client,sales,lines=[{'product_id':str(sales['product'].id),'quantity':4}])
    for key,values in [('reserve',{'warehouse_id':bins['warehouse_id']}),('pick',None),('pack',{'cartons':1,'weight_kg':2,'packing_reference':'TEST-PACK'})]:
        if key=='pick':values={'staging_bin_id':bins['dispatch'],'reservation_ids':[r['id'] for r in order['reservations'] if r['status']=='reserved']}
        order=post(client,sales,'orders/'+order['id']+'/'+key,version=order['version'],**values)
    delivery=call(client,sales,'deliveries',order_id=order['id'],planned_date=sales['today'],latitude=12.97,longitude=77.59,cod_due=100)
    def plan(delivery):
        return call(client,sales,'runs',name='Test route',run_date=sales['today'],warehouse_id=bins['warehouse_id'],driver_id=str(person.id),vehicle_id=str(vehicle.id),transporter_id=str(carrier.id),delivery_ids=[delivery['id']])
    run=plan(delivery)
    return dict(bins=bins,order=order,delivery=delivery,run=run,plan=plan,returns=str(returns.id),vehicle=vehicle)

def start(client,sales,route):
    return call(client,sales,'runs/'+route['run']['id']+'/start',route['run'],actor='driver',position=gps())

def arrive(client,sales,delivery):
    return call(client,sales,'deliveries/'+delivery['id']+'/check-in',delivery,actor='driver',position=gps())

def evidence(client,sales,delivery):
    r=client.post('/api/v1/logistics/deliveries/'+delivery['id']+'/evidence?kind=photo',headers=sales['driver'],files={'file':('pod.png',PNG,'image/png')})
    assert r.status_code==200,r.text
    return r.json()['id']

def pod(client,sales,delivery,quantity=4,**changes):
    return call(client,sales,'deliveries/'+delivery['id']+'/pod',delivery,actor='driver',position=gps(),lines=[{'order_line_id':delivery['lines'][0]['order_line_id'],'quantity':quantity}],**{'outcome':'delivered','receiver':'Test receiver','evidence_ids':[evidence(client,sales,delivery)],**changes})

def test_full_delivery_dispatch_once_pod_cod_freight_and_handoffs(client,sales,route,db):
    run=start(client,sales,route); delivery=arrive(client,sales,run['stops'][0])
    assert client.post('/api/v1/sales/orders/'+route['order']['id']+'/deliver',headers=sales['owner'],json=cmd(route['order'])).status_code!=200
    delivery=pod(client,sales,delivery,cod_received=100,collection_reference='CASH-001')
    assert delivery['status']=='delivered' and delivery['invoice_ready']
    order=client.get('/api/v1/sales/orders/'+route['order']['id'],headers=sales['owner']).json()
    assert order['status']=='delivered'
    assert db.scalar(select(func.count()).select_from(stock.Operation).where(stock.Operation.company_id==sales['company'],stock.Operation.kind=='dispatch',stock.Operation.reference==order['code']))==1
    collection=client.get('/api/v1/logistics/collections',headers=sales['finance']).json()['items'][0]
    assert collection['status']=='unreconciled'
    reviewed=call(client,sales,'collections/'+collection['id']+'/review',collection,actor='finance',decision='approve',reference='BANK-CASH-001')
    assert reviewed['status']=='verified'
    run=call(client,sales,'runs/'+run['id']+'/complete',run,actor='driver')
    freight=call(client,sales,'freight',run_id=run['id'],invoice_number='FREIGHT-001',amount=50,tax=9,reference='Carrier evidence')
    assert client.post('/api/v1/logistics/freight/'+freight['id']+'/review',headers=sales['owner'],json=cmd(freight,decision='approve',reference='Own approval')).status_code==403
    call(client,sales,'freight/'+freight['id']+'/review',freight,actor='finance',decision='approve',reference='Approved carrier statement')
    kpi=client.get('/api/v1/logistics/kpis',params={'starts_on':sales['today'],'ends_on':sales['today']},headers=sales['owner']).json()
    assert Decimal(kpi['otif_percent'])==100 and Decimal(kpi['fill_rate_percent'])==100 and Decimal(kpi['cost_per_delivery'])==59
    assert any(e['kind']=='delivery.completed' for e in client.get('/api/v1/logistics/handoffs',headers=sales['owner']).json()['items'])
    with pytest.raises(Exception),db.begin_nested():
        db.execute(text("UPDATE logistics_pod_attempts SET receiver='altered' WHERE delivery_id=:id"),{'id':delivery['id']})

def test_partial_return_posts_hold_and_never_full_delivery(client,sales,route,db):
    run=start(client,sales,route); delivery=arrive(client,sales,run['stops'][0]); delivery=pod(client,sales,delivery,2,outcome='partial',reason='Customer refused two')
    assert delivery['status']=='partial' and not delivery['invoice_ready']
    delivery=call(client,sales,'deliveries/'+delivery['id']+'/return',delivery,bin_id=route['returns'],lines=[{'order_line_id':delivery['lines'][0]['order_line_id'],'quantity':2}],reference='Warehouse physical receipt')
    assert delivery['status']=='partial_returned' and Decimal(delivery['lines'][0]['remaining'])==0
    assert db.scalar(select(func.sum(stock.Ledger.quantity_in)).where(stock.Ledger.company_id==sales['company'],stock.Ledger.bin_id==uuid.UUID(route['returns']),stock.Ledger.bucket=='hold'))==2

def test_failure_reschedule_and_redelivery_uses_original_stock_dispatch(client,sales,route,db):
    run=start(client,sales,route); delivery=run['stops'][0]
    delivery=call(client,sales,'deliveries/'+delivery['id']+'/pod',delivery,actor='driver',outcome='failed',reason='Business closed',position=gps(),lines=[{'order_line_id':delivery['lines'][0]['order_line_id'],'quantity':0}])
    call(client,sales,'runs/'+run['id']+'/complete',run,actor='driver')
    delivery=call(client,sales,'deliveries/'+delivery['id']+'/reschedule',delivery,planned_date=sales['today'],note='Customer requested another attempt today')
    route['run']=route['plan'](delivery);run=start(client,sales,route);delivery=pod(client,sales,arrive(client,sales,run['stops'][0]))
    assert len(delivery['attempts'])==2 and delivery['status']=='delivered'
    assert db.scalar(select(func.count()).select_from(stock.Operation).where(stock.Operation.company_id==sales['company'],stock.Operation.kind=='dispatch',stock.Operation.reference==route['order']['code']))==1

def test_scope_gps_replay_and_quantity_guards(client,sales,route):
    url='/api/v1/logistics/runs/'+route['run']['id']+'/start'; body=cmd(route['run'],position=gps())
    assert client.get('/api/v1/logistics/runs/'+route['run']['id'],headers=sales['other']).status_code==404
    assert client.post(url,headers=sales['field'],json=body).status_code==403
    first=client.post(url,headers=sales['driver'],json=body);assert first.status_code==200,first.text
    assert client.post(url,headers=sales['driver'],json=body).json()==first.json()
    assert client.post(url,headers=sales['driver'],json={**body,'note':'changed'}).status_code==409
    delivery=first.json()['stops'][0];url='/api/v1/logistics/deliveries/'+delivery['id']+'/check-in'
    position=gps();position['latitude']=13
    assert client.post(url,headers=sales['driver'],json=cmd(delivery,position=position)).status_code==422
    position=gps();position['captured_at']=(utcnow()-timedelta(minutes=10)).isoformat()
    assert client.post(url,headers=sales['driver'],json=cmd(delivery,position=position)).status_code==422
    delivery=arrive(client,sales,delivery)
    assert client.post('/api/v1/logistics/deliveries/'+delivery['id']+'/pod',headers=sales['driver'],json=cmd(delivery,outcome='delivered',receiver='Receiver',position=gps(),lines=[{'order_line_id':delivery['lines'][0]['order_line_id'],'quantity':5}],evidence_ids=[evidence(client,sales,delivery)])).status_code==422
    assert client.get('/api/v1/logistics/collections',headers=sales['driver']).status_code==403


def test_cancel_run_releases_assignments_and_location_correction_is_audited(client,sales,route):
    run=call(client,sales,'runs/'+route['run']['id']+'/cancel-run',route['run'],note='Vehicle maintenance')
    assert run['status']=='cancelled' and run['stops']==[]
    delivery=client.get('/api/v1/logistics/deliveries/'+route['delivery']['id'],headers=sales['owner']).json()
    corrected=call(client,sales,'deliveries/'+delivery['id']+'/coordinates',delivery,latitude=12.98,longitude=77.6,radius_m=100,note='Customer confirmed entrance coordinates')
    assert corrected['latitude']==12.98 and corrected['history'][-1]['kind']=='delivery.location_corrected'
    assert route['plan'](corrected)['status']=='planned'


def test_capacity_revalidated_and_legacy_handoff_cannot_bypass_pod(client,sales,route,db):
    route['vehicle'].capacity_kg=1;db.commit()
    result=client.post('/api/v1/logistics/runs/'+route['run']['id']+'/start',headers=sales['driver'],json=cmd(route['run'],position=gps()))
    assert result.status_code==422
    # Physical capacity is checked again at run start, not only at planning.
    assert client.get('/api/v1/sales/orders/'+route['order']['id'],headers=sales['owner']).json()['status']=='packed'
    result=client.post('/api/v1/sales/orders/'+route['order']['id']+'/handoff',headers=sales['owner'],json=cmd(route['order'],to_status='delivered',physical_action_completed=True,evidence_reference='Manual bypass',lines=[{'order_line_id':route['order']['lines'][0]['id'],'quantity':4}]))
    assert result.status_code==409 and result.json()['error']['code']=='logistics_pod_required'


def test_driver_only_reads_own_assigned_runs_and_evidence(client,sales,route,db):
    role=db.scalar(select(Role).where(Role.code=='driver',Role.company_id.is_(None)))
    user=User(company_id=sales['company'],email='unassigned-driver@example.com',full_name='Other driver',password_hash=sales['accounts']['field'].password_hash,roles=[role])
    db.add(user);db.flush();sales['accounts']['unassigned']=user
    db.add(master.Driver(company_id=sales['company'],code='OTHER-DRIVER',name='Other driver',user_id=user.id));db.commit()
    token=header(sign_in(client,sales['accounts'],'unassigned'))
    assert client.get('/api/v1/logistics/runs',headers=token).json()['items']==[]
    assert client.get('/api/v1/logistics/runs/'+route['run']['id'],headers=token).status_code==404
    assert client.get('/api/v1/logistics/deliveries/'+route['delivery']['id'],headers=token).status_code==404
    run=start(client,sales,route);delivery=arrive(client,sales,run['stops'][0]);ident=evidence(client,sales,delivery)
    assert client.get('/api/v1/logistics/evidence/'+ident,headers=token).status_code==404
    assert client.get('/api/v1/logistics/evidence/'+ident,headers=sales['driver']).content==PNG


def test_partial_then_complete_preserves_attempts_and_command_replay(client,sales,route):
    run=start(client,sales,route);delivery=pod(client,sales,arrive(client,sales,run['stops'][0]),2,outcome='partial',reason='Customer accepted half now')
    call(client,sales,'runs/'+run['id']+'/complete',run,actor='driver')
    delivery=call(client,sales,'deliveries/'+delivery['id']+'/reschedule',delivery,planned_date=sales['today'],note='Customer ready for balance')
    route['run']=route['plan'](delivery);run=start(client,sales,route);delivery=arrive(client,sales,run['stops'][0])
    payload=cmd(delivery,position=gps(),outcome='delivered',receiver='Receiver',lines=[{'order_line_id':delivery['lines'][0]['order_line_id'],'quantity':2}],evidence_ids=[evidence(client,sales,delivery)])
    url='/api/v1/logistics/deliveries/'+delivery['id']+'/pod'
    response=client.post(url,headers=sales['driver'],json=payload);assert response.status_code==200,response.text
    saved=response.json();assert saved['status']=='delivered' and len(saved['attempts'])==2
    assert client.post(url,headers=sales['driver'],json=payload).json()==saved
