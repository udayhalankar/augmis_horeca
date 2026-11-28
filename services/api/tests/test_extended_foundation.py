import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D
import pytest
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from app.db.models import User
from app.masters import models as master
from app.procurement import models as m,replenishment as r
from app.wms import models as w
from test_sales import sales,committed_sales_company
from test_wms import inventory
from test_procurement import procurement,send,action,approve,offer,po_chain,receive,inspect
from datetime import timedelta
from app.procurement import service_coverage


@pytest.mark.parametrize('basis',['expiry','calendar','entitlement'])
def test_service_coverage_is_approved_once_without_stock(client,procurement,db,basis):
    data=procurement;product=data['product'];product.item_type='service';product.publish_to_ecommerce=False
    today=__import__('datetime').date.fromisoformat(data['today'])
    policy=master.ServiceCoveragePolicy(company_id=data['company'],code='SERVICE',name='Service agreement',product_id=product.id,warehouse_id=uuid.UUID(data['warehouse_id']),quantity=1,trigger_basis=basis,covered_until=today-timedelta(days=1),first_due_on=today,remaining_entitlement=0,auto_renew=True,buyer_id=data['accounts']['buyer'].id,contract_reference='HVAC-26',budget_reference='FAC-26',purpose='Scheduled HVAC maintenance',service_scope='Engineer visit and independent acceptance report')
    db.add(policy);db.commit();evaluate(client,data);evaluate(client,data)
    rows=list(db.scalars(select(m.Document).where(m.Document.company_id==data['company'],m.Document.data['automatic_service'].as_boolean())))
    assert len(rows)==1 and rows[0].status=='pending_approval'
    assert rows[0].data['requirements'][0]['budget_reference']=='FAC-26'
    assert not db.scalar(select(w.Ledger.id).where(w.Ledger.company_id==data['company']))
    if basis=='entitlement':
        policy.remaining_entitlement=10;db.flush();assert service_coverage.period(policy,today)[0] is None
        policy.remaining_entitlement=0;db.flush();assert service_coverage.period(policy,today)[0]=='entitlement:1'
        service_coverage.evaluate_company(db,data['accounts']['buyer']);assert len(rows)==1


def test_service_coverage_missing_cost_stays_draft(client,procurement,db):
    data=procurement;product=data['product'];product.item_type='service';product.standard_cost=0;product.publish_to_ecommerce=False
    today=__import__('datetime').date.fromisoformat(data['today'])
    policy=master.ServiceCoveragePolicy(company_id=data['company'],code='SERVICE',name='Service agreement',product_id=product.id,warehouse_id=uuid.UUID(data['warehouse_id']),quantity=1,trigger_basis='expiry',covered_until=today-timedelta(days=1),auto_renew=True,buyer_id=data['accounts']['buyer'].id,contract_reference='HVAC-26',budget_reference='FAC-26',purpose='Scheduled HVAC maintenance',service_scope='Engineer visit and acceptance report')
    db.add(policy);db.commit();evaluate(client,data)
    item=db.scalar(select(m.Document).where(m.Document.company_id==data['company'],m.Document.data['automatic_service'].as_boolean()))
    assert item.status=='draft'
    response=client.post('/api/v1/srm/documents/'+str(item.id)+'/submit',headers=data['buyer'],json={'command_id':str(uuid.uuid4()),'version':item.version,'note':'Try unresolved service approval'})
    assert response.status_code==409


def test_product_policy_update_evaluates_enabled_sites_only(client,procurement,db):
    data=procurement;warehouse=db.get(master.Warehouse,uuid.UUID(data['warehouse_id']));warehouse.replenishment_enabled=True
    cold=[master.Warehouse(company_id=data['company'],code='COLD-'+str(i),name='Unconfigured site '+str(i)) for i in range(20)]
    db.add_all(cold);db.commit()
    item=client.get('/api/v1/masters/products/'+str(data['product'].id),headers=data['owner']).json()
    response=client.put('/api/v1/masters/products/'+item['id'],headers=data['owner'],json={**item['values'],'auto_replenish':True,'target_stock':'12','buyer_id':str(data['accounts']['buyer'].id)})
    assert response.status_code==200,response.text
    rows=list(db.scalars(select(m.ReplenishmentEvaluation).where(m.ReplenishmentEvaluation.company_id==data['company'])))
    assert len(rows)==1 and rows[0].warehouse_id==warehouse.id and rows[0].state=='submitted'


def test_service_policy_api_uses_canonical_service_and_contract_context(client,procurement,db):
    data=procurement;today=__import__('datetime').date.fromisoformat(data['today'])
    payload={'name':'Annual service agreement','product_id':str(data['product'].id),'warehouse_id':data['warehouse_id'],'auto_renew':True,'covered_until':str(today-timedelta(days=1)),'buyer_id':str(data['accounts']['buyer'].id),'contract_reference':'FAC-2026','budget_reference':'OPS-26','purpose':'Approved kitchen equipment maintenance','service_scope':'One completed inspection and service report'}
    url='/api/v1/masters/service-coverage-policies'
    assert client.post(url,headers=data['owner'],json=payload).status_code==422
    data['product'].item_type='service';data['product'].publish_to_ecommerce=False;db.commit()
    response=client.post(url,headers=data['owner'],json=payload);assert response.status_code==200,response.text
    policy_id=response.json()['id']
    rows=list(db.scalars(select(m.Document).where(m.Document.company_id==data['company'],m.Document.data['automatic_service'].as_boolean())))
    assert len(rows)==1 and rows[0].status=='pending_approval' and rows[0].data['service_policy_id']==policy_id


def enable(db,data,**changes):
    db.get(master.Warehouse,uuid.UUID(data['warehouse_id'])).replenishment_enabled=True
    product=db.get(master.Product,data['product'].id)
    for key,value in {'auto_replenish':True,'target_stock':D(12),'reorder_level':D(0),'buyer_id':data['accounts']['buyer'].id,**changes}.items():setattr(product,key,value)
    db.flush();return product

def evaluate(client,data):return send(client,data,'srm/replenishment/evaluate','buyer',note='Evaluate verified demand and supply')
def generated(db,data):return list(db.scalars(select(m.Document).where(m.Document.company_id==data['company'],m.Document.kind=='requisition',m.Document.data['automatic'].as_boolean())))


def test_inclusive_zero_boundary_pack_rounding_independent_approval_and_retry(client,procurement,db):
    data=procurement;enable(db,data,purchase_pack=D(5),minimum_purchase=D(6));db.commit()
    command={'command_id':str(uuid.uuid4()),'note':'Explicit catch-up sweep'}
    response=client.post('/api/v1/srm/replenishment/evaluate',headers=data['buyer'],json=command);assert response.status_code==200,response.text
    assert client.post('/api/v1/srm/replenishment/evaluate',headers=data['buyer'],json=command).json()==response.json()
    evaluate(client,data);rows=generated(db,data);assert len(rows)==1
    item=rows[0];assert item.status=='pending_approval' and item.created_by==data['accounts']['buyer'].id
    calc=item.data['calculation'];assert D(calc['base_quantity'])==15 and D(calc['available'])==0
    line=db.scalar(select(m.Line).where(m.Line.document_id==item.id));assert line.base_quantity==15
    requests=client.get('/api/v1/approvals/requests?view=all',headers=data['manager']).json()['items'];assert any(row['source_id']==str(item.id) for row in requests)
    own=client.post('/api/v1/srm/documents/'+str(item.id)+'/review',headers=data['buyer'],json={'command_id':str(uuid.uuid4()),'version':item.version,'decision':'approve','note':'Not independent'});assert own.status_code==403
    assert client.get('/api/v1/srm/replenishment',headers=data['field']).status_code==403
    assert client.get('/api/v1/srm/replenishment',headers=data['other']).json()['total']==0


def test_disabled_and_invalid_target_do_not_generate(client,procurement,db):
    data=procurement;product=data['product'];product.reorder_level=0;product.target_stock=12;db.commit();evaluate(client,data);assert not generated(db,data)
    enable(db,data,target_stock=D(0));db.commit();evaluate(client,data);assert not generated(db,data)
    result=client.get('/api/v1/srm/replenishment',headers=data['buyer']).json();assert any(row['state']=='configuration_error' for row in result['items'])


def test_missing_buyer_is_a_visible_draft(client,procurement,db):
    data=procurement;enable(db,data,buyer_id=None);db.commit();evaluate(client,data);rows=generated(db,data)
    assert len(rows)==1 and rows[0].status=='draft' and rows[0].data['exception_reasons']
    evaluate(client,data);assert len(generated(db,data))==1


def test_warehouse_override_pack_factor_and_exact_threshold(client,procurement,db):
    data=procurement;product=enable(db,data,target_stock=D(100),reorder_level=D(50))
    carton=db.scalar(select(master.Uom).where(master.Uom.company_id==data['company'],master.Uom.code=='CTN'));product.purchase_uom_id=carton.id;product.conversion_factor=D('2.5')
    policy=master.ReplenishmentPolicy(company_id=data['company'],code='LOCAL',name='Local policy',product_id=product.id,warehouse_id=uuid.UUID(data['warehouse_id']),auto_replenish=True,target_stock=12,reorder_level=0,safety_stock=0,buyer_id=data['accounts']['buyer'].id,purchase_pack=1,minimum_purchase=1)
    db.add(policy);db.commit();evaluate(client,data)
    calc=generated(db,data)[0].data['calculation'];assert calc['policy_source']=='warehouse_override'
    assert D(calc['purchase_quantity'])==6 and D(calc['base_quantity'])==15


def test_unreserved_demand_not_subtracted_twice_and_pr_coverage(client,procurement,db):
    data=procurement;product=enable(db,data,target_stock=D(12),reorder_level=D(5));warehouse=db.get(master.Warehouse,uuid.UUID(data['warehouse_id']))
    first=r.evaluate(db,data['accounts']['buyer'],product,warehouse,D(5),D(3));db.flush()
    assert D(first.evidence['gross_requirement'])==10
    again=r.evaluate(db,data['accounts']['buyer'],product,warehouse,D(5),D(3));assert again.state=='covered'
    assert len(generated(db,data))==1


def test_existing_po_counted_once_and_cancellation_releases(client,procurement,db):
    data=procurement;*_,po=po_chain(client,data)
    product=enable(db,data);db.commit();evaluate(client,data);assert not generated(db,data)
    covered,details=r.coverage(db,data['accounts']['buyer'],product,db.get(master.Warehouse,uuid.UUID(data['warehouse_id'])))
    assert covered==12 and len(details)==1 and details[0]['kind']=='purchase_order'
    action(client,data,po,'cancel','manager',note='Supplier cannot fulfil; rebuild uncovered demand')
    assert len(generated(db,data))==1


def adhoc(data,**changes):
    return {'description':'Annual kitchen pest-control treatment','item_type':'service','category_id':str(data['category'].id),'warehouse_id':data['warehouse_id'],'uom_id':str(data['uom'].id),'quantity':1,'estimated_unit_cost':1000,'gst_rate':18,'hsn_sac':'998531','purpose':'Annual food-safe pest-control contract','department':'Kitchen operations','budget_reference':'OPS-FY-26-27','service_scope':'One completed treatment, verified report and manager acceptance','needed_on':data['due'],**changes}

@pytest.fixture
def adhoc_data(procurement,db):
    data=procurement;category=master.ProductCategory(company_id=data['company'],code='FACILITIES',name='Facility services');db.add(category);db.commit();data['category']=category;return data


@pytest.mark.parametrize('books_active',[False,True])
def test_service_pr_rfq_po_acceptance_and_invoice_without_inventory(client,adhoc_data,db,books_active):
    data=adhoc_data
    if books_active:
        from test_finance import activate
        activate(client,data,db)
    request=send(client,data,'srm/adhoc-requirements',**adhoc(data))
    assert request['product_id'] is None and request['catalogue_line'] is False
    pr=send(client,data,'srm/requisitions',needed_on=data['due'],lines=[{'requirement_id':request['id'],'quantity':1}]);assert D(pr['total_amount'])==1180
    pr=approve(client,data,action(client,data,pr,'submit'))
    rfq=send(client,data,'srm/rfqs',requisition_id=pr['id'],closes_on=data['today'],supplier_ids=[data['supplier_id']])
    rfq=action(client,data,rfq,'distribute');quote=offer(client,data,rfq,price=1000)
    for key in ('estimated_unit_cost','budget_reference','department'):assert key not in rfq['lines'][0]
    award=approve(client,data,send(client,data,'srm/awards',quotation_id=quote['id'],note='Verified non-stock service offer'))
    po=approve(client,data,action(client,data,send(client,data,'srm/purchase-orders',award_id=award['id']),'submit'))
    bill=send(client,data,'supplier/invoices','vendor',purchase_order_id=po['id'],supplier_invoice_number='SERVICE-001',invoice_date=data['today'],declared_total='1192',freight=12,lines=[{'po_line_id':po['lines'][0]['id'],'quantity':1,'unit_price':1000,'tax_rate':18}])
    held=action(client,data,bill,'match','finance');assert held['status']=='held'
    po=action(client,data,po,'accept-nonstock','manager',po_line_id=po['lines'][0]['id'],quantity=1,accepted_on=data['today'],note='Completed treatment and report accepted independently')
    matched=action(client,data,held,'match','finance');assert matched['status']=='matched'
    assert matched['data']['match_result']['lines'][0]['receipt_basis']=='independent_acceptance'
    assert len(matched['data']['match_result']['lines'][0]['acceptance_ids'])==1
    bill=approve(client,data,action(client,data,matched,'submit-invoice','finance'),'finance')
    payment=send(client,data,'srm/payments','owner',invoice_id=bill['id'],amount='1192',paid_on=data['today'],evidence_reference='BANK-SERVICE-001',note='Verified completed service bank settlement')
    assert approve(client,data,payment,'finance')['status']=='posted'
    if books_active:
        from app.finance import models as fm,posting as accounting
        actor=data['accounts']['owner']
        assert accounting.balance(db,actor,'NONSTOCK_EXPENSE')==1000
        assert accounting.balance(db,actor,'GRNI')==0 and accounting.balance(db,actor,'STOCK')==0
        assert accounting.balance(db,actor,'AP')==0
        invoices=list(db.scalars(select(fm.Document).where(fm.Document.company_id==data['company'],fm.Document.source_key=='ap:'+bill['id'])))
        assert len(invoices)==1 and invoices[0].data['lines'][0]['product_id'] is None
        assert invoices[0].data['lines'][0]['hsn_sac']=='998531'
    assert db.scalar(select(func.count()).select_from(w.Ledger).where(w.Ledger.company_id==data['company']))==0
    assert db.scalar(select(func.count()).select_from(m.NonStockAcceptance).where(m.NonStockAcceptance.company_id==data['company']))==1
    blocked=client.post('/api/v1/srm/documents/'+po['id']+'/cancel',headers=data['manager'],json={'command_id':str(uuid.uuid4()),'version':po['version'],'note':'Would discard received service'});assert blocked.status_code==409


def test_stock_adhoc_requires_canonical_mapping_and_duplicate_override(client,adhoc_data,db):
    data=adhoc_data;req=send(client,data,'srm/adhoc-requirements',**adhoc(data,item_type='stock_goods',description='One-off custom kitchen containers'))
    attempt=client.post('/api/v1/srm/requisitions',headers=data['buyer'],json={'command_id':str(uuid.uuid4()),'needed_on':data['due'],'lines':[{'requirement_id':req['id'],'quantity':1}]});assert attempt.status_code==409
    mapped=send(client,data,'srm/map-requirement',requirement_id=req['id'],product_id=str(data['product'].id),note='Approved canonical packaging specification verified');assert mapped['product_id']==str(data['product'].id)
    similar=client.post('/api/v1/srm/adhoc-requirements',headers=data['buyer'],json={'command_id':str(uuid.uuid4()),**adhoc(data,description=data['product'].name)});assert similar.status_code==409


def test_service_cannot_generate_physical_stock(client,procurement,db):
    data=procurement;product=data['product'];product.item_type='service';product.auto_replenish=True;db.commit();evaluate(client,data);assert not generated(db,data)
    from app.wms.service import product as physical_product
    from fastapi import HTTPException
    with pytest.raises(HTTPException):physical_product(db,product.id,data['accounts']['owner'])


def test_concurrent_sweeps_create_one_pr(engine,committed_sales_company):
    ids=committed_sales_company
    with Session(engine) as db:
        actor=db.get(User,ids['actor']);product=db.get(master.Product,ids['product']);warehouse=master.Warehouse(company_id=ids['company'],code='REPL-WH',name='Replenishing warehouse',replenishment_enabled=True);db.add(warehouse);db.flush()
        product.auto_replenish=True;product.target_stock=10;product.reorder_level=0;product.buyer_id=actor.id;db.commit()
    def sweep(_):
        with Session(engine) as db:r.sweep_company(db,db.get(User,ids['actor']));db.commit()
    with ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(sweep,range(2)))
    with Session(engine) as db:
        rows=list(db.scalars(select(m.Document).where(m.Document.company_id==ids['company'],m.Document.kind=='requisition')));assert len(rows)==1 and rows[0].status=='draft'


def test_damage_rejection_and_hold_release_unusable_supply_coverage(client,procurement,db):
    data=procurement;*_,po=po_chain(client,data);enable(db,data);db.commit();evaluate(client,data)
    grn,receipt,_=receive(client,data,po,damage=2)
    inspect(client,data,receipt,accepted=5,rejected=3,hold=2)
    lines=[line for doc in generated(db,data) for line in db.scalars(select(m.Line).where(m.Line.document_id==doc.id))]
    assert sum((line.base_quantity for line in lines),D(0))==7
    evaluate(client,data)
    assert sum((line.base_quantity for doc in generated(db,data) for line in db.scalars(select(m.Line).where(m.Line.document_id==doc.id))),D(0))==7


def test_auto_pr_rejection_requires_reviewed_policy_revision(client,procurement,db):
    data=procurement;enable(db,data);db.commit();evaluate(client,data);first=generated(db,data)[0]
    doc=client.get('/api/v1/srm/documents/requisitions/'+str(first.id),headers=data['buyer']).json()
    action(client,data,doc,'review','manager',decision='reject',note='Rejected this proposed request; re-evaluate policy demand')
    rows=generated(db,data);assert len(rows)==1
    assert client.get('/api/v1/srm/replenishment',headers=data['buyer']).json()['items'][0]['state'] in ('approval_rejected','disabled')
    data['product'].version+=1;db.commit();evaluate(client,data);rows=generated(db,data);assert len(rows)==2
    assert next(row for row in rows if row.id==first.id).status=='rejected'
    assert next(row for row in rows if row.id!=first.id).status=='pending_approval'


def test_larger_target_adds_only_increment_and_preserves_submitted_request(client,procurement,db):
    data=procurement;product=enable(db,data);db.commit();evaluate(client,data)
    first=generated(db,data)[0];snapshot=dict(first.data);version=first.version
    product.target_stock=20;product.version+=1;db.commit();evaluate(client,data)
    docs=generated(db,data);assert len(docs)==2
    assert sum((line.base_quantity for doc in docs for line in db.scalars(select(m.Line).where(m.Line.document_id==doc.id))),D(0))==20
    assert first.version==version and first.data==snapshot
    evaluate(client,data);assert len(generated(db,data))==2


def test_canonical_classification_backfill_and_publication_validation(client,procurement,db):
    data=procurement;product=client.get('/api/v1/masters/products/'+str(data['product'].id),headers=data['owner']).json()
    assert product['values']['in_catalogue'] is True and product['values']['catalogue_status']=='approved' and product['values']['auto_replenish'] is False
    bad=client.put('/api/v1/masters/products/'+product['id'],headers=data['owner'],json={**product['values'],'item_type':'service','publish_to_ecommerce':True})
    assert bad.status_code==422
    missing_reason=client.post('/api/v1/srm/requirements',headers=data['buyer'],json={'command_id':str(uuid.uuid4()),'product_id':product['id'],'warehouse_id':data['warehouse_id'],'quantity':1,'needed_on':data['due']})
    assert missing_reason.status_code==422


def test_automatic_exception_cannot_be_submitted_without_repairs(client,procurement,db):
    data=procurement;product=enable(db,data,buyer_id=None);db.commit();evaluate(client,data)
    draft=generated(db,data)[0]
    result=client.post('/api/v1/srm/documents/'+str(draft.id)+'/submit',headers=data['buyer'],json={'command_id':str(uuid.uuid4()),'version':draft.version,'note':'Attempting unresolved submission'})
    assert result.status_code==409
    product.buyer_id=data['accounts']['buyer'].id;product.version+=1;db.commit()
    repaired=send(client,data,'srm/documents/'+str(draft.id)+'/submit','buyer',version=draft.version,note='Buyer and policy reviewed; submit repaired draft')
    assert repaired['status']=='pending_approval' and repaired['data']['exception_reasons']==[]


def test_surplus_commitments_are_flagged_without_cancelling_approved_documents(client,procurement,db):
    data=procurement;product=enable(db,data);db.commit();evaluate(client,data);first=generated(db,data)[0]
    product.target_stock=5;product.version+=1;db.commit();evaluate(client,data)
    result=client.get('/api/v1/srm/replenishment',headers=data['buyer']).json()
    assert any(row['state']=='surplus_review' for row in result['items'])
    assert generated(db,data)[0].status=='pending_approval' and len(generated(db,data))==1
