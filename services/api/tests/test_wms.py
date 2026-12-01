import uuid
from decimal import Decimal as D
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from app.db.models import Role, User
from app.masters import models as master
from app.wms import models as m
from app.wms.service import catalogue_availability
from test_foundation import header, sign_in
from test_sales import sales, accepted, action, create, cmd, committed_sales_company
from wms_support import setup, stock, post, fulfil


@pytest.fixture
def inventory(client,sales,db):
    values = setup(client,sales,db,0)
    role = db.scalar(select(Role).where(Role.company_id.is_(None),Role.code == 'operations'))
    operator = User(company_id=sales['company'],email='wms-operations@example.com',full_name='Inventory Reviewer',
        password_hash=sales['accounts']['owner'].password_hash,roles=[role])
    db.add(operator); db.commit(); sales['accounts']['operator'] = operator
    sales['operator'] = header(sign_in(client,sales['accounts'],'operator'))
    return values


def balances(client,sales): return client.get('/api/v1/wms/balances',headers=sales['owner']).json()
def detail(client,sales,item): return client.get('/api/v1/wms/orders/'+item['id'],headers=sales['owner']).json()


def test_receipt_qc_hold_damage_putaway_and_immutable_ledger(client,sales,inventory,db):
    data = {'command_id':str(uuid.uuid4()),'supplier_id':inventory['supplier_id'],'supplier_po_reference':'PO-EXTERNAL-1','delivery_reference':'DN-1',
        'bin_id':inventory['receiving'],'lines':[{'product_id':inventory['product_id'],'expected_quantity':15,'received_quantity':12,'damaged_quantity':2}]}
    result = client.post('/api/v1/wms/receiving',headers=sales['owner'],json=data); assert result.status_code == 200,result.text
    receipt = result.json(); assert receipt['code'].startswith('GRN-') and receipt['data']['lines'][0]['shortage_quantity'] == '3'
    assert client.post('/api/v1/wms/receiving',headers=sales['owner'],json=data).json() == receipt
    assert client.post('/api/v1/wms/receiving',headers=sales['owner'],json={**data,'command_id':str(uuid.uuid4())}).status_code == 409
    assert D(balances(client,sales)[0]['available']) == 0
    post(client,sales,'qc',product_id=inventory['product_id'],bin_id=inventory['receiving'],accepted_quantity=7,rejected_quantity=1,hold_quantity=2,note='Inspection recorded')
    post(client,sales,'putaway',product_id=inventory['product_id'],source_bin_id=inventory['receiving'],target_bin_id=inventory['storage'],quantity=7)
    group = balances(client,sales)[0]; assert D(group['on_hand']) == 12 and D(group['available']) == 7 and D(group['hold_damage']) == 5
    post(client,sales,'qc',product_id=inventory['product_id'],bin_id=inventory['receiving'],source_bucket='hold',accepted_quantity=2,note='Released after retest')
    post(client,sales,'putaway',product_id=inventory['product_id'],source_bin_id=inventory['receiving'],target_bin_id=inventory['storage'],quantity=2)
    ledger = client.get('/api/v1/wms/ledger?page_size=100',headers=sales['owner']).json()
    assert sum(D(row['quantity_in'])-D(row['quantity_out']) for row in ledger['items']) == 12
    assert all(row['document_reference'] and row['actor_id'] and row['uom_id'] for row in ledger['items'])
    with pytest.raises(DBAPIError):
        with db.begin_nested(): db.execute(text('UPDATE inventory_ledger SET quantity_in = 999 WHERE company_id = :company'),{'company':sales['company']})
    with pytest.raises(DBAPIError):
        with db.begin_nested(): db.execute(text('DELETE FROM inventory_ledger WHERE company_id = :company'),{'company':sales['company']})


def test_reserved_picked_packed_dispatch_and_stock_reconciliation(client,sales,inventory,db):
    stock(client,sales,inventory,10)
    assert not [r for r in client.get('/api/v1/wms/requirements',headers=sales['owner']).json()['items'] if r['warehouse_id'] == inventory['warehouse_id']]
    order = accepted(client,sales,lines=[{'product_id':inventory['product_id'],'quantity':3}])
    result = fulfil(client,sales,order,inventory); assert result['status'] == 'dispatched'
    group = balances(client,sales)[0]; assert D(group['on_hand']) == 7 and D(group['reserved']) == 0 and D(group['available']) == 7
    picked = detail(client,sales,order)['reservations'][0]
    assert picked['picker_name'] == 'Test Owner' and picked['staging_bin_id'] == inventory['dispatch'] and picked['status'] == 'dispatched'
    assert detail(client,sales,order)['packing']['data']['cartons'] == 1
    rows = client.get('/api/v1/wms/ledger?page_size=100',headers=sales['owner']).json()['items']
    assert sum(D(r['quantity_in'])-D(r['quantity_out']) for r in rows) == 7
    assert sum(D(r['reserved_delta']) for r in rows) == 0
    response = client.post('/api/v1/wms/orders/'+order['id']+'/dispatch',headers=sales['owner'],json=cmd(result,dispatch_reference='AGAIN'))
    assert response.status_code == 409


def test_shortage_partial_reserve_reorder_deduplicates_and_retry(client,sales,inventory,db):
    sales['product'].reorder_level = 5; sales['product'].safety_stock = 8; db.commit()
    stock(client,sales,inventory,2)
    order = accepted(client,sales,lines=[{'product_id':inventory['product_id'],'quantity':4}])
    order = post(client,sales,'orders/'+order['id']+'/reserve',version=order['version'],warehouse_id=inventory['warehouse_id'])
    assert order['status'] == 'credit_approved' and D(order['lines'][0]['shortage_quantity']) == 2
    assert D(balances(client,sales)[0]['reserved']) == 2
    requirements = client.get('/api/v1/wms/requirements',headers=sales['owner']).json()['items']
    assert len(requirements) == 1 and D(requirements[0]['quantity']) == 8
    post(client,sales,'requirements/refresh'); post(client,sales,'requirements/refresh')
    assert client.get('/api/v1/wms/requirements',headers=sales['owner']).json()['total'] == 2 # second configured warehouse also needs stock
    stock(client,sales,inventory,10)
    assert not [r for r in client.get('/api/v1/wms/requirements',headers=sales['owner']).json()['items'] if r['warehouse_id'] == inventory['warehouse_id']]
    order = post(client,sales,'orders/'+order['id']+'/reserve',version=order['version'],warehouse_id=inventory['warehouse_id'])
    assert order['status'] == 'allocated' and D(order['lines'][0]['reserved_quantity']) == 4
    own = [r for r in client.get('/api/v1/wms/requirements',headers=sales['owner']).json()['items'] if r['warehouse_id'] == inventory['warehouse_id']]
    assert not own


def test_hold_transfers_never_expose_quarantined_or_intransit_goods(client,sales,inventory,db):
    stock(client,sales,inventory,12)
    post(client,sales,'disposition',product_id=inventory['product_id'],bin_id=inventory['storage'],quantity=2,target_bucket='damage',note='Damaged cartons')
    post(client,sales,'bin-transfer',product_id=inventory['product_id'],source_bin_id=inventory['storage'],target_bin_id=inventory['storage2'],quantity=3)
    transfer = post(client,sales,'stock-transfer',product_id=inventory['product_id'],source_bin_id=inventory['storage2'],target_bin_id=inventory['destination'],quantity=3)
    assert transfer['status'] == 'in_transit' and D(catalogue_availability(db,sales['product'])['available_quantity']) == 7
    transfer = post(client,sales,'operations/'+transfer['id']+'/receive-transfer',version=transfer['version'],note='Destination received')
    assert transfer['status'] == 'received' and D(catalogue_availability(db,sales['product'])['available_quantity']) == 10
    assert client.post('/api/v1/wms/operations/'+transfer['id']+'/receive-transfer',headers=sales['owner'],json=cmd(transfer)).status_code == 409
    groups = balances(client,sales); assert sum(D(r['on_hand']) for r in groups) == 12 and sum(D(r['in_transit']) for r in groups) == 0


def test_adjustment_approval_independent_stale_and_negative_stock(client,sales,inventory):
    request = post(client,sales,'adjustment',product_id=inventory['product_id'],bin_id=inventory['storage'],quantity_change=10,note='Verified opening stock count')
    assert D(balances(client,sales)[0]['on_hand']) == 0
    url = 'operations/'+request['id']+'/review'
    assert client.post('/api/v1/wms/'+url,headers=sales['owner'],json=cmd(request,decision='approve',note='Own approval')).status_code == 403
    approved = post(client,sales,url,actor='operator',version=request['version'],decision='approve',note='Independent opening count verified')
    assert approved['status'] == 'posted' and D(balances(client,sales)[0]['available']) == 10
    stale = post(client,sales,'adjustment',product_id=inventory['product_id'],bin_id=inventory['storage'],quantity_change=-2,note='Recount')
    post(client,sales,'disposition',product_id=inventory['product_id'],bin_id=inventory['storage'],quantity=1,note='Hold for inspection')
    assert client.post('/api/v1/wms/operations/'+stale['id']+'/review',headers=sales['operator'],json=cmd(stale,decision='approve',note='Stale')).status_code == 409
    post(client,sales,'operations/'+stale['id']+'/review',actor='operator',version=stale['version'],decision='reject',note='Stock changed')
    negative = post(client,sales,'adjustment',product_id=inventory['product_id'],bin_id=inventory['storage'],quantity_change=-100,note='Invalid loss')
    assert client.post('/api/v1/wms/operations/'+negative['id']+'/review',headers=sales['operator'],json=cmd(negative,decision='approve',note='Check')).status_code == 409


def test_cycle_count_snapshot_variance_and_approval(client,sales,inventory):
    stock(client,sales,inventory,10)
    count = post(client,sales,'cycle-count',product_id=inventory['product_id'],bin_id=inventory['storage'],note='Scheduled cycle count')
    count = post(client,sales,'operations/'+count['id']+'/submit-count',version=count['version'],counted_quantity=8,note='Counted eight')
    assert count['status'] == 'pending_approval' and D(count['data']['quantity_change']) == -2
    post(client,sales,'operations/'+count['id']+'/review',actor='operator',version=count['version'],decision='approve',note='Second count agrees')
    assert D(balances(client,sales)[0]['on_hand']) == 8
    stale = post(client,sales,'cycle-count',product_id=inventory['product_id'],bin_id=inventory['storage'],note='Second cycle')
    post(client,sales,'bin-transfer',product_id=inventory['product_id'],source_bin_id=inventory['storage'],target_bin_id=inventory['storage2'],quantity=1)
    assert client.post('/api/v1/wms/operations/'+stale['id']+'/submit-count',headers=sales['owner'],json=cmd(stale,counted_quantity=8)).status_code == 409


def test_cancellation_returns_picks_and_releases_reservation(client,sales,inventory):
    stock(client,sales,inventory,4)
    order = accepted(client,sales,lines=[{'product_id':inventory['product_id'],'quantity':2}])
    order = post(client,sales,'orders/'+order['id']+'/reserve',version=order['version'],warehouse_id=inventory['warehouse_id'])
    order = post(client,sales,'orders/'+order['id']+'/pick',version=order['version'],staging_bin_id=inventory['dispatch'],reservation_ids=[r['id'] for r in order['reservations']])
    assert D(balances(client,sales)[0]['picked']) == 2
    result = action(client,sales,order,'cancel',actor='owner',note='Returned picks and cancelled',release_reference='TEST-RETURN')
    assert result['status'] == 'cancelled'
    group = balances(client,sales)[0]; assert D(group['available']) == 4 and D(group['reserved']) == 0 and D(group['picked']) == 0


def test_warehouse_rbac_scope_credit_master_and_precision_guards(client,sales,inventory,db):
    assert client.get('/api/v1/wms/balances',headers=sales['field']).status_code == 403
    stock(client,sales,inventory,2)
    operation = client.get('/api/v1/wms/operations',headers=sales['owner']).json()['items'][0]
    assert client.get('/api/v1/wms/operations/'+operation['id'],headers=sales['other']).status_code == 404
    wrong = {'product_id':inventory['product_id'],'source_bin_id':inventory['storage'],'target_bin_id':inventory['destination'],'quantity':1}
    assert client.post('/api/v1/wms/bin-transfer',headers=sales['owner'],json=cmd(**wrong)).status_code == 422
    wrong['target_bin_id'] = inventory['storage2']; wrong['quantity'] = '0.5'
    assert client.post('/api/v1/wms/bin-transfer',headers=sales['owner'],json=cmd(**wrong)).status_code == 422
    record = client.get('/api/v1/masters/bins/'+inventory['storage'],headers=sales['owner']).json()
    assert client.put('/api/v1/masters/bins/'+record['id'],headers=sales['owner'],json={**record['values'],'is_active':False}).status_code == 409
    record = client.get('/api/v1/masters/products/'+inventory['product_id'],headers=sales['owner']).json()
    other_uom = db.scalar(select(master.Uom).where(master.Uom.company_id == sales['company'],master.Uom.code == 'CTN'))
    assert client.put('/api/v1/masters/products/'+record['id'],headers=sales['owner'],json={**record['values'],'uom_id':str(other_uom.id)}).status_code == 409
    order = accepted(client,sales)
    role = db.scalar(select(Role).where(Role.company_id.is_(None),Role.code == 'warehouse'))
    operator = User(company_id=sales['company'],email='warehouse-only@example.com',full_name='Warehouse staff',
        password_hash=sales['accounts']['owner'].password_hash,roles=[role])
    db.add(operator);db.commit();sales['accounts']['warehouse'] = operator
    warehouse_headers = header(sign_in(client,sales['accounts'],'warehouse'))
    demand = client.get('/api/v1/wms/orders/'+order['id'],headers=warehouse_headers)
    assert demand.status_code == 200 and 'pricing' not in demand.text and 'margin' not in demand.text
    assert set(demand.json()['delivery']) <= {'method','address','requested_date'}
    assert client.post('/api/v1/wms/operations/'+operation['id']+'/review',headers=warehouse_headers,json=cmd(operation,decision='approve',note='Unauthorized')).status_code == 403
    rows = [{'order_line_id':row['id'],'quantity':row['quantity']} for row in order['lines']]
    assert client.post('/api/v1/sales/orders/'+order['id']+'/handoff',headers=sales['owner'],json=cmd(order,to_status='allocated',evidence_reference='BYPASS',physical_action_completed=True,lines=rows)).json()['error']['code'] == 'wms_required'


def test_concurrent_reservations_cannot_double_allocate_the_last_unit(engine,committed_sales_company):
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy.orm import Session
    from app.sales import common, documents, models as sm, schemas as ss
    from app.wms import service as w, schemas as ws
    ids = committed_sales_company
    assert engine.url.database.endswith('_test')
    with Session(engine,expire_on_commit=False) as db:
        actor = db.get(User,ids['actor']); db.get(master.Customer,ids['customer']).credit_limit = 5000
        wh = master.Warehouse(company_id=ids['company'],code='WH',name='Concurrency test warehouse')
        supplier = master.Supplier(company_id=ids['company'],code='SUP',name='Concurrency supplier',legal_name='Supplier',status='approved')
        db.add_all([wh,supplier]);db.flush()
        receiving = master.Bin(company_id=ids['company'],code='RECEIVING',name='Receiving',warehouse_id=wh.id,area_type='receiving')
        storage = master.Bin(company_id=ids['company'],code='STORAGE',name='Storage',warehouse_id=wh.id,area_type='storage')
        db.add_all([receiving,storage]);db.commit()
        data = ws.Receive(command_id=uuid.uuid4(),supplier_id=supplier.id,supplier_po_reference='TEST-PO',delivery_reference='TEST-DN',bin_id=receiving.id,
            lines=[{'product_id':ids['product'],'expected_quantity':1,'received_quantity':1}])
        common.command(db,actor,'test','wms.receiving',data,lambda:w.receive(db,data,actor))
        data = ws.QC(command_id=uuid.uuid4(),product_id=ids['product'],bin_id=receiving.id,accepted_quantity=1,note='Verified test QC')
        common.command(db,actor,'test','wms.qc',data,lambda:w.qc(db,data,actor))
        data = ws.Move(command_id=uuid.uuid4(),product_id=ids['product'],source_bin_id=receiving.id,target_bin_id=storage.id,quantity=1)
        common.command(db,actor,'test','wms.putaway',data,lambda:w.move(db,data,actor,'putaway'))
        orders = []
        for _ in range(2):
            data = ss.OrderInput(command_id=uuid.uuid4(),customer_id=ids['customer'],delivery_method='pickup',lines=[{'product_id':ids['product'],'quantity':1}])
            order = common.command(db,actor,'test','order.create',data,lambda:documents.create_order(db,data,actor))
            for key,execute in [('confirm',documents.confirm_order),('release-credit',documents.release_credit)]:
                data = ss.VersionCommand(command_id=uuid.uuid4(),version=order['version'])
                order = common.command(db,actor,'test',f"order.{order['id']}.{key}",data,
                    lambda:execute(db,db.get(sm.SalesOrder,uuid.UUID(order['id'])),data,actor))
            orders.append(order)
        warehouse_id = wh.id
    def reserve(item):
        with Session(engine,expire_on_commit=False) as db:
            actor = db.get(User,ids['actor']); data = ws.Reserve(command_id=uuid.uuid4(),version=item['version'],warehouse_id=warehouse_id)
            return common.command(db,actor,'test',f"wms.orders.{item['id']}.reserve",data,lambda:w.reserve(db,w.order(db,uuid.UUID(item['id']),actor),data,actor))
    with ThreadPoolExecutor(max_workers=2) as pool: results = list(pool.map(reserve,orders))
    assert sorted(row['status'] for row in results) == ['allocated','credit_approved']
    with Session(engine) as db:
        row = db.scalar(select(m.Balance).where(m.Balance.company_id == ids['company'],m.Balance.bucket == 'available'))
        assert row.quantity == row.reserved == 1


def test_paged_balances_page_by_product_and_search(client,sales):
    full = balances(client,sales)
    products = sorted({r['product_code'] for r in full})
    first = client.get('/api/v1/wms/balances/paged?page_size=5',headers=sales['owner']).json()
    assert first['total'] == len(products) and first['page'] == 1
    assert {r['product_code'] for r in first['items']} <= set(products[:5])
    if products:
        one = client.get('/api/v1/wms/balances/paged',params={'q':products[0]},headers=sales['owner']).json()
        assert products[0] in {r['product_code'] for r in one['items']}
    assert client.get('/api/v1/wms/balances/paged',headers=sales['field']).status_code == 403
