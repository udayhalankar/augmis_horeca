import json,uuid
from datetime import timedelta
from decimal import Decimal as D
import pytest
from sqlalchemy import select
from app.db.models import utcnow
from app.approvals import models as approval,service as engine
from app.commerce import models as commerce
from app.masters import models as master
from app.crm import models as crm
from app.crm import discovery
from app.work.models import Notification
from test_wms import inventory
from test_sales import sales,cmd
from test_commerce import shop,cart,quote,checkout
from test_procurement import procurement,send,action,approve,receive,inspect

def request(client,data,path,actor='owner',status=200,method='get',**body):
    response=getattr(client,method)('/api/v1/'+path,headers=data[actor],**({'json':body} if body else {}))
    assert response.status_code==status,response.text
    return response.json()

def test_matrix_warehouse_risk_margin_matches_only_known_canonical_context():
    rule={'module':'*','approval_type':'*','minimum_amount':'0','maximum_amount':None,'minimum_percentage':'0','maximum_percentage':'100','territory_id':None,'warehouse_id':'site1','risk_levels':['high'],'minimum_margin':'-20','maximum_margin':'10'}
    data={'module':'sales','approval_type':'discount','context':{'amount':'100','percentage':'20','territory_id':None,'warehouse_id':'site1','risk':'high','margin':'5'}}
    assert engine.matches(rule,data)
    for field,value in [('margin',None),('warehouse_id','site2'),('risk','normal'),('margin','15')]:
        assert not engine.matches(rule,{**data,'context':{**data['context'],field:value}})

def test_store_hide_unavailable_and_override_server_enforcement(client,shop,db):
    store=db.get(commerce.Store,shop['company']);store.fulfilment={'out_of_stock':'hide'};db.commit()
    assert request(client,shop,f"public/stores/{shop['slug']}/products")['total']==0
    cart(client,shop)
    request(client,shop,'portal/cart/quote','buyer',409,'post')
    shop['product'].commerce_policy={'out_of_stock':'allow_backorder','backorder_lead_days':8};db.commit()
    products=request(client,shop,f"public/stores/{shop['slug']}/products")
    assert products['total']==1 and products['items'][0]['availability']['available_quantity'] is None
    priced=quote(client,shop)
    assert priced['fulfilment']['requires_acknowledgement'] and priced['fulfilment']['lines'][0]['expected_dispatch_date'] is None
    request(client,shop,'portal/checkout','buyer',422,'post',**cmd(version=priced['cart']['version'],quote_token=priced['quote_token'],customer_reference='NO-ACK'))
    order,_=checkout(client,shop,priced)
    assert order['fulfilment']['policy']=='wait_complete'
    assert D(order['fulfilment']['lines'][0]['waiting'])>0

def test_stock_or_policy_change_invalidates_saved_quote_and_cancel_is_scoped(client,shop,db):
    cart(client,shop);priced=quote(client,shop)
    shop['product'].commerce_policy={'out_of_stock':'show_unavailable'};db.commit()
    request(client,shop,'portal/checkout','buyer',409,'post',**cmd(version=priced['cart']['version'],quote_token=priced['quote_token'],customer_reference='STALE',accept_backorder=True))
    shop['product'].commerce_policy={'out_of_stock':'allow_backorder'};db.commit()
    order,_=checkout(client,shop)
    request(client,shop,'portal/orders/'+order['id']+'/cancel','unlinked',403,'post',**cmd(version=order['version'],note='Wrong customer cannot cancel'))
    cancelled=request(client,shop,'portal/orders/'+order['id']+'/cancel','buyer',200,'post',**cmd(version=order['version'],note='Restaurant opening postponed'))
    assert cancelled['status']=='cancelled'
    assert db.scalar(select(Notification.id).where(Notification.event_key.like('commerce-order:%'),Notification.recipient_id==shop['person'].id))

def approved_pr(client,data,quantity=12):
    req=send(client,data,'srm/requirements',product_id=str(data['product'].id),warehouse_id=data['warehouse_id'],quantity=quantity,needed_on=data['due'])
    pr=send(client,data,'srm/requisitions',needed_on=data['due'],lines=[{'requirement_id':req['id'],'quantity':quantity}])
    return approve(client,data,action(client,data,pr,'submit'))

def test_repeat_source_independent_approval_to_canonical_po_and_limits(client,procurement,db):
    data=procurement;pr=approved_pr(client,data)
    source=send(client,data,'srm/agreements',name='South India packaging annual source',supplier_id=data['supplier_id'],product_id=str(data['product'].id),warehouse_id=data['warehouse_id'],payment_term_id=str(data['term'].id),starts_on=data['today'],ends_on=data['due'],maximum_quantity=20,unit_price=60,tax_rate=18,note='Approved supplier commercial agreement with fixed delivered terms')
    row=db.scalar(select(approval.Request).where(approval.Request.source=='agreement',approval.Request.source_id==uuid.UUID(source['id'])))
    request(client,data,'approvals/requests/'+str(row.id)+'/decision','buyer',403,'post',**cmd(version=row.version,action='approve',note='Maker cannot approve own source'))
    decision=request(client,data,'approvals/requests/'+str(row.id)+'/decision','manager',200,'post',**cmd(version=row.version,action='approve',note='Independent fixed-price and quantity evidence review'))
    assert decision['status']=='approved'
    po=send(client,data,'srm/agreements/call-off',agreement_id=source['id'],requisition_id=pr['id'],requisition_version=pr['version'],note='Call off approved restaurant demand')
    assert po['kind']=='po' and po['status']=='draft' and po['parent_id']==pr['id']
    po=approve(client,data,action(client,data,po,'submit'))
    assert po['status']=='approved'
    progress=request(client,data,'operations/progress/purchasing/'+po['id'])
    assert {'po','requisition','approved_source'}<={r['kind'] for r in progress['documents']}
    second=approved_pr(client,data)
    request(client,data,'srm/agreements/call-off','buyer',409,'post',**cmd(agreement_id=source['id'],requisition_id=second['id'],requisition_version=second['version'],note='This quantity would exceed the approved source cap'))
    assert request(client,data,'srm/agreements')['items'][0]['remaining_quantity']=='8.000000'
    request(client,data,'srm/agreements','vendor',403)

def test_process_queues_and_approval_notices_are_company_scoped(client,procurement,db):
    data=procurement
    req=send(client,data,'srm/requirements',product_id=str(data['product'].id),warehouse_id=data['warehouse_id'],quantity=12,needed_on=data['due'])
    pr=send(client,data,'srm/requisitions',needed_on=data['due'],lines=[{'requirement_id':req['id'],'quantity':12}]);pr=action(client,data,pr,'submit')
    request(client,data,'approvals/refresh','manager',200,'post',**cmd())
    queue=request(client,data,'approvals/processes?process=requisition','manager')
    assert queue['total']==1 and queue['items'][0]['reference']==pr['code']
    notices=list(db.scalars(select(Notification).where(Notification.company_id==data['company'],Notification.event_key.like('approval:%'))))
    assert notices and all(r.required_permission=='approvals.view' for r in notices)
    assert request(client,data,'approvals/processes','other')['total']==0
    request(client,data,'approvals/processes','vendor',403)

def discovery_setup(client,data,db):
    territory=master.Territory(company_id=data['company'],code='IND-DISCOVERY',name='Indiranagar assigned business area');db.add(territory);db.flush()
    allocation=crm.TerritoryAllocation(company_id=data['company'],territory_id=territory.id,executive_id=data['accounts']['field'].id,notes='Assigned acceptance territory');db.add(allocation);db.commit()
    pin=send(client,data,'locations/confirm','owner',address='Indiranagar Bengaluru public business area',latitude=12.9716,longitude=77.6412,source='map_pin',reason='Confirm permitted discovery business centre')
    request(client,data,'crm/discovery/policy','owner',200,'put',**cmd(enabled=True,provider_terms_acknowledged=True,maximum_radius_metres=1000,areas=[{'territory_id':str(territory.id),'location_id':pin['id'],'radius_metres':2000}],reason='Approved bounded interactive OpenStreetMap provider use'))
    return territory,pin

def test_external_discovery_scope_cache_duplicates_and_no_master_creation(client,procurement,db,monkeypatch):
    data=procurement;territory,pin=discovery_setup(client,data,db)
    lead=request(client,data,'crm/prospects','owner',200,'post',name='Indiranagar Coffee House',executive_id=str(data['accounts']['field'].id),territory_id=str(territory.id),phone='9988776655')
    payload={'osm3s':{'timestamp_osm_base':'2026-11-27T10:00:00Z'},'elements':[{'type':'node','id':42,'lat':12.9716,'lon':77.6412,'tags':{'name':'Indiranagar Coffee House','amenity':'cafe','phone':'9988776655','addr:city':'Bengaluru'}}]}
    calls=[]
    class Response:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def raise_for_status(self):pass
        def iter_bytes(self):yield json.dumps(payload).encode()
    def stream(*args,**kwargs):calls.append(kwargs);return Response()
    monkeypatch.setattr(discovery.httpx,'stream',stream)
    search={'location_id':pin['id'],'territory_id':str(territory.id),'radius_metres':500,'category':'cafe'}
    result=request(client,data,'crm/discovery/search','field',200,'post',**search)
    assert result['items'][0]['provider_id']=='osm:node:42' and result['items'][0]['existing_matches'][0]['id']==lead['id']
    assert not result['cached']
    assert request(client,data,'crm/discovery/search','field',200,'post',**search)['cached']
    assert len(calls)==1 and len(list(db.scalars(select(crm.Prospect).where(crm.Prospect.company_id==data['company']))))==1
    request(client,data,'crm/discovery/search','field',422,'post',**{**search,'radius_metres':1500})
    request(client,data,'crm/discovery/search','vendor',403,'post',**search)
    request(client,data,'crm/discovery/search','other',409,'post',**search)

def test_srm_and_purchasing_dashboards_are_distinct_and_authorized(client,procurement):
    data=procurement;catalog=request(client,data,'operations/catalog','manager')
    assert {'sourcing','procurement'}<={r['key'] for r in catalog['dashboards']}
    assert request(client,data,'operations/dashboard/sourcing','manager')['view']=='sourcing'
    request(client,data,'operations/dashboard/sourcing','field',403)


def test_wait_complete_allocation_uses_full_stock_and_retries_without_duplicate_reservations(client,shop,inventory,db):
    from test_wms import stock
    store=db.get(commerce.Store,shop['company']);store.fulfilment={'out_of_stock':'allow_backorder','warehouse_ids':[inventory['warehouse_id']]};db.commit()
    from test_sales import position
    position(client,shop)
    cart(client,shop,quantity='4');order,_=checkout(client,shop)
    assert order['status']=='credit_approved'
    request(client,shop,'wms/orders/'+order['id']+'/reserve','owner',409,'post',**cmd(version=order['version'],warehouse_id=inventory['warehouse_id']))
    stock(client,shop,inventory,3)
    assert request(client,shop,'commerce/admin/allocate-waiting','owner',200,'post',**cmd(warehouse_id=inventory['warehouse_id']))['items']==[]
    stock(client,shop,inventory,1)
    command=cmd(warehouse_id=inventory['warehouse_id'])
    result=request(client,shop,'commerce/admin/allocate-waiting','owner',200,'post',**command)
    assert result['items'][0]['status']=='allocated'
    assert request(client,shop,'commerce/admin/allocate-waiting','owner',200,'post',**command)==result
    from app.wms.models import Reservation
    rows=list(db.scalars(select(Reservation).where(Reservation.order_id==uuid.UUID(order['id']))))
    assert sum((r.quantity for r in rows),D(0))==4
    current=request(client,shop,'portal/orders/'+order['id'],'buyer')
    assert current['fulfilment']['lines'][0]['waiting']=='0'


def test_confirmed_waiting_commitments_are_not_promised_to_a_second_checkout(client,shop,inventory,db):
    from test_wms import stock
    from test_sales import position
    from app.commerce.fulfilment import availability
    position(client,shop)
    store=db.get(commerce.Store,shop['company']);store.fulfilment={'out_of_stock':'show_unavailable','warehouse_ids':[inventory['warehouse_id']]};db.commit()
    stock(client,shop,inventory,4)
    cart(client,shop,quantity='4');offer=quote(client,shop)
    assert not offer['fulfilment']['requires_acknowledgement']
    order,_=checkout(client,shop,offer)
    assert order['status']=='credit_approved'
    assert D(availability(db,shop['product'])['available_quantity'])==0
    cart(client,shop,quantity='1',version=offer['cart']['version']+1)
    request(client,shop,'portal/cart/quote','buyer',409,'post')


def test_blocked_storage_stock_is_excluded_from_store_promises(client,shop,inventory,db):
    from test_wms import stock
    from app.commerce.fulfilment import availability
    stock(client,shop,inventory,4)
    bin=db.get(master.Bin,uuid.UUID(inventory['storage']));bin.storage={'blocked':True};db.commit()
    assert D(availability(db,shop['product'])['available_quantity'])==0


def test_dispatch_estimate_changes_are_scoped_versioned_visible_and_notified(client,shop,db):
    cart(client,shop);order,_=checkout(client,shop)
    path='commerce/admin/orders/'+order['id']+'/schedule'
    expected=(utcnow().date()+timedelta(days=10)).isoformat()
    body=cmd(version=order['version'],expected_dispatch_date=expected,note='Supplier confirmed provisional inbound; estimate remains subject to QC')
    request(client,shop,path,'buyer',403,'post',**body)
    updated=request(client,shop,path,'owner',200,'post',**body)
    assert updated['fulfilment']['lines'][0]['expected_dispatch_date']==expected
    assert request(client,shop,'portal/orders/'+order['id'],'buyer')['fulfilment']['expected_dispatch_date']==expected
    request(client,shop,path,'owner',409,'post',**{**body,'command_id':str(uuid.uuid4())})
    cleared=request(client,shop,path,'owner',200,'post',**cmd(version=updated['version'],expected_dispatch_date=None,note='Supplier delayed inbound; reliable dispatch estimate is no longer available'))
    assert cleared['fulfilment']['lines'][0]['expected_dispatch_date'] is None
    assert db.scalar(select(Notification.id).where(Notification.event_key.like('commerce-order:%:dispatch_estimate_changed'),Notification.recipient_id==shop['person'].id))
