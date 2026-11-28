import uuid
from datetime import timedelta
from decimal import Decimal as D
import pytest
from sqlalchemy import select
from app.db.models import utcnow
from app.masters import models as master
from app.operations import locations
from app.operations.models import CapacityReservation
from test_sales import sales,committed_sales_company
from test_crm import crm
from test_wms import inventory
from test_procurement import procurement,po_chain,receive,inspect,send


def get(client,data,path,actor='owner',status=200):
    response=client.get('/api/v1/'+path,headers=data[actor])
    assert response.status_code==status,response.text
    return response.json()


def test_progress_preserves_po_partial_receipts_and_scope(client,procurement):
    data=procurement;*_,po=po_chain(client,data)
    receive(client,data,po,qty=4)
    result=get(client,data,'operations/progress/purchasing/'+po['id'])
    assert D(result['lines'][0]['ordered'])==12 and D(result['lines'][0]['received'])==4
    assert result['statuses']['receiving']=='not_accepted'
    assert {'po','requisition','rfq','quotation','award','grn'} <= {r['kind'] for r in result['documents']}
    assert result['money']['paid']=='0'
    get(client,data,'operations/progress/purchasing/'+po['id'],'other',404)
    get(client,data,'operations/progress/purchasing/'+po['id'],'vendor',403)
    assert get(client,data,'operations/progress/purchasing','buyer')['total']==1


def test_dashboard_supplier_isolation_and_personal_scope(client,procurement):
    data=procurement;*_,po=po_chain(client,data)
    assert 'enterprise' in {r['key'] for r in get(client,data,'operations/catalog')['dashboards']}
    assert 'enterprise' not in {r['key'] for r in get(client,data,'operations/catalog','field')['dashboards']}
    get(client,data,'operations/dashboard/enterprise','field',403)
    get(client,data,'operations/catalog','vendor',403)
    result=get(client,data,'operations/dashboard/procurement','manager')
    assert result['as_of'] and result['metrics']
    for metric in result['metrics'][:2]:
        get(client,data,'operations/dashboard/procurement/evidence/'+metric['key'],'manager')


def test_storage_unknown_capacity_and_reservations_do_not_double_count_receipts(client,procurement,db):
    data=procurement;rows=get(client,data,'operations/storage')['items']
    assert all(r['status']!='vacant' for r in rows if r['basis']=='unknown')
    bin=db.get(master.Bin,uuid.UUID(data['receiving']));bin.storage={'capacity_basis':'weight_kg','capacity':'20','mixed_sku':True}
    data['product'].storage_profile={'weight_kg':'1'};db.commit()
    *_,po=po_chain(client,data)
    reserved=send(client,data,'operations/capacity-reservations','owner',bin_id=str(bin.id),product_id=str(data['product'].id),quantity=12,source_kind='purchase_order',source_id=po['id'],expires_at=(utcnow()+timedelta(days=2)).isoformat(),note='Reserve supplier arrival capacity')
    state=next(r for r in get(client,data,'operations/storage')['items'] if r['id']==str(bin.id))
    assert state['reserved_inbound']=='12.000000' and D(state['remaining'])==8
    receive(client,data,po,qty=4)
    state=next(r for r in get(client,data,'operations/storage')['items'] if r['id']==str(bin.id))
    assert D(state['used'])==4 and D(state['reserved_inbound'])==8 and D(state['remaining'])==8
    with pytest.raises(Exception):
        from app.operations.storage import guard
        from types import SimpleNamespace
        guard(db,data['accounts']['owner'],SimpleNamespace(data={}),data['product'],bin,D(9))


def test_daily_receiving_counts_boundary_once_and_uses_site_timezone(client,procurement,db):
    data=procurement;site=db.get(master.Warehouse,uuid.UUID(data['warehouse_id']));site.operating_window={'timezone':'Asia/Kolkata','shift_start':'00:00','shift_end':'00:00','cutoff':'00:00'};db.commit()
    *_,po=po_chain(client,data);_,receipt,_=receive(client,data,po,qty=4);inspect(client,data,receipt,accepted=4)
    result=get(client,data,'operations/daily?warehouse_id='+data['warehouse_id']+'&day='+data['today'])
    assert result['timezone']=='Asia/Kolkata'
    assert sum(D(r['quantity']) for r in result['actual'] if r['direction']=='incoming')==4
    assert D(result['incoming'][0]['accepted'])==4


def test_location_confirm_is_immutable_scoped_and_never_claims_gps_attendance(client,procurement,db):
    data=procurement
    pin=send(client,data,'locations/confirm','field',address='Indiranagar Bengaluru India',latitude=12.9716,longitude=77.6412,source='map_pin',reason='Confirm planned customer entrance')
    assert pin['source']=='map_pin' and pin['accuracy_m'] is None
    get(client,data,'locations/selections/'+pin['id'],'other',404)
    get(client,data,'locations/config','vendor',403)
    manual=send(client,data,'locations/confirm','field',address='New business address Bengaluru',source='manual_address',reason='Offline pin confirmation pending')
    assert manual['latitude'] is None and manual['longitude'] is None
    response=client.post('/api/v1/locations/confirm',headers=data['field'],json={'command_id':str(uuid.uuid4()),'address':'Bengaluru India','source':'map_pin','reason':'No pin selected'})
    assert response.status_code==422
    assert client.get('/api/v1/locations/map-assets/picker.html').status_code==200
    assert client.get('/api/v1/locations/map-assets/.env').status_code==404
    row=db.get(locations.Selection,uuid.UUID(pin['id']));row.address='Changed later'
    with pytest.raises(Exception):db.flush()


def test_public_search_is_explicit_cached_and_globally_throttled(client,procurement,db,monkeypatch):
    data=procurement;calls=[]
    class Response:
        def raise_for_status(self):pass
        def json(self):return [{'lat':'12.97','lon':'77.59','display_name':'Bengaluru India','osm_type':'node','osm_id':123}]
    def fake(*args,**kwargs):calls.append(kwargs);return Response()
    monkeypatch.setattr(locations.httpx,'get',fake)
    query='Business Park '+str(uuid.uuid4())
    from urllib.parse import quote
    first=get(client,data,'locations/search?q='+quote(query));assert not first['cached']
    second=get(client,data,'locations/search?q='+quote(query.upper()),'field');assert second['cached'] and len(calls)==1
    get(client,data,'locations/search?q=Different%20public%20business%20address','field',429)
    assert calls[0]['params']['limit']==5 and calls[0]['headers']['User-Agent'].startswith('NexaHORECA')


def test_personal_dashboard_and_sales_progress_without_finance_activation(client,sales):
    from test_sales import create,action
    order=create(client,sales)
    result=get(client,sales,'operations/progress/sales/'+order['id'],'field')
    assert result['summary']['stage']=='draft' and result['stage_elapsed_hours'] is not None
    assert D(result['lines'][0]['ordered'])==1 and result['statuses']['payment']=='not_invoiced'
    get(client,sales,'operations/progress/sales/'+order['id'],'other',404)
    empty=get(client,sales,'operations/progress/sales?product_id='+str(uuid.uuid4()),'field')
    assert empty['total']==0
    result=get(client,sales,'operations/dashboard/personal','field')
    assert any('Finance' in warning for warning in result['warnings'])
    assert result['metrics']
    get(client,sales,'operations/progress/sales?supplier_id='+str(uuid.uuid4()),'field',422)


def test_visit_pin_never_moves_master_or_bypasses_gps_and_manual_is_reviewed(client,crm,db):
    from test_crm import create,command,position
    from app.crm.models import Prospect,Visit
    from app.work.models import Task
    prospect=create(client,crm)
    # A visit-specific planning pin deliberately differs from the master reference.
    response=client.post('/api/v1/locations/confirm',headers=crm['field'],json=command(address='Planned alternate entrance Bengaluru',latitude=13.0,longitude=77.5946,source='map_pin',reason='Visit planning entrance only'))
    assert response.status_code==200,response.text
    pin=response.json()
    started=client.post('/api/v1/crm/attendance/start',headers=crm['field'],json=command(exception_reason='Location permission declined during field visit'))
    assert started.status_code==200,started.text
    assert started.json()['facts']['start_position']['verification']=='manual_unverified'
    refused=client.post('/api/v1/crm/visits/start',headers=crm['field'],json=command(prospect_id=prospect['id'],planned_location_id=pin['id'],position=position(latitude=13.0)))
    assert refused.status_code==422 and refused.json()['error']['code']=='outside_visit_radius'
    manual=client.post('/api/v1/crm/visits/start',headers=crm['field'],json=command(prospect_id=prospect['id'],planned_location_id=pin['id'],exception_reason='GPS unavailable; manager must review the visit'))
    assert manual.status_code==200,manual.text
    assert manual.json()['facts']['verification_status']=='manual_unverified'
    assert manual.json()['facts']['distance_metres'] is None
    db.expire_all();assert db.get(Prospect,uuid.UUID(prospect['id'])).latitude==12.9716
    assert db.scalar(select(Task.id).where(Task.source_key=='crm-location-exception:'+manual.json()['id']))


def test_leadership_permissions_do_not_grant_finance_approval_or_bank_access(db,accounts):
    from app.seed import seed_roles
    roles=seed_roles(db)
    codes={r.code for r in roles['supply_chain_head'].permissions}
    assert 'operations.supply_chain.leadership' in codes
    assert 'finance.approve' not in codes and 'masters.supplier_bank.view' not in codes


@pytest.mark.parametrize('view',['enterprise','sales','supply_chain','procurement','warehouse','logistics','finance'])
def test_leadership_dashboard_source_formulas_and_exports(client,procurement,view):
    data=procurement
    result=get(client,data,'operations/dashboard/'+view)
    assert result['as_of'] and result['metrics']
    metric=result['metrics'][0]
    exported=client.get('/api/v1/operations/dashboard/'+view+'/evidence/'+metric['key']+'/export',headers=data['owner'])
    assert exported.status_code==200,exported.text
    assert 'text/csv' in exported.headers['content-type']


def test_personal_filter_names_remain_assigned_and_source_lookup_is_not_a_company_directory(client,sales):
    customers=get(client,sales,'operations/lookups/customers','field')
    assert {r['id'] for r in customers}=={str(sales['customer'].id)}
    users=get(client,sales,'operations/lookups/users','field')
    assert {r['id'] for r in users}=={str(sales['accounts']['field'].id)}



def test_storage_capacity_rejects_simultaneous_inbound_overcommit(engine,committed_sales_company):
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy.orm import Session
    from fastapi import HTTPException
    from app.db.models import User
    from app.sales import common as c
    from app.wms import models as wm,service as w
    ids=committed_sales_company
    with Session(engine) as db:
        site=master.Warehouse(company_id=ids['company'],code='CAPACITY',name='Capacity race warehouse');db.add(site);db.flush()
        bin=master.Bin(company_id=ids['company'],code='CAPACITY',name='Measured bin',warehouse_id=site.id,area_type='storage',storage={'capacity_basis':'weight_kg','capacity':'10'})
        db.add(bin);db.get(master.Product,ids['product']).storage_profile={'weight_kg':'1'};db.commit();bin_id=bin.id
    def put(number):
        with Session(engine) as db:
            user=db.get(User,ids['actor']);c.lock(db,user)
            op=wm.Operation(company_id=ids['company'],code='CAPACITY-'+str(number),created_by=user.id,kind='receiving',status='posted',reference='Concurrent inbound test',data={},note='Capacity concurrency guard')
            db.add(op);db.flush()
            try:
                w.post(db,user,op,db.get(master.Product,ids['product']),db.get(master.Bin,bin_id),'available',D(7));db.commit();return 'accepted'
            except HTTPException as error:
                db.rollback();return error.detail['code']
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(put,range(2)))
    assert sorted(results)==['accepted','storage_capacity_exceeded']
    with Session(engine) as db:
        assert sum(r.quantity for r in db.scalars(select(wm.Balance).where(wm.Balance.company_id==ids['company'])))==7
