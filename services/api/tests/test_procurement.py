import uuid
from datetime import date,timedelta
from decimal import Decimal as D
import pytest
from sqlalchemy import select
from app.db.models import Role,User
from app.masters import models as master
from app.procurement import models as m
from test_foundation import header,sign_in
from test_sales import sales,cmd
from test_wms import inventory


@pytest.fixture
def procurement(client,sales,inventory,db):
    for key,rolecode in [('buyer','buyer'),('manager','procurement_manager'),('vendor','supplier'),('vendor2','supplier')]:
        role = db.scalar(select(Role).where(Role.company_id.is_(None),Role.code == rolecode))
        user = User(company_id=sales['company'],email=key+'@procurement.example.com',full_name='Test '+key,
            password_hash=sales['accounts']['owner'].password_hash,roles=[role])
        db.add(user);db.flush();sales['accounts'][key] = user
    db.commit()
    for key in ('buyer','manager','vendor','vendor2'):sales[key] = header(sign_in(client,sales['accounts'],key))
    data = {**inventory,**sales,'locations':inventory,'day':date.fromisoformat(sales['today'])}
    data['due'] = str(data['day']+timedelta(days=10));data['delivery'] = str(data['day']+timedelta(days=5));data['valid'] = str(data['day']+timedelta(days=7))
    supplier2 = master.Supplier(company_id=sales['company'],code='SECOND-SUPPLIER',name='Second supplier',legal_name='Second supplier',status='approved')
    db.add(supplier2);db.commit();data['supplier2_id'] = str(supplier2.id)
    for key,supplier_id in [('vendor',data['supplier_id']),('vendor2',data['supplier2_id'])]:
        send(client,data,'srm/access','owner',user_id=str(sales['accounts'][key].id),supplier_id=supplier_id)
    return data


def send(client,data,path,actor='buyer',**values):
    if path=='srm/requirements':
        values.setdefault('note','Authorised catalogue exception for verified business demand')
        values.setdefault('purpose_reference','Independent test demand '+str(uuid.uuid4()))
    result = client.post('/api/v1/'+path,headers=data[actor],json={'command_id':str(uuid.uuid4()),**values})
    assert result.status_code == 200,result.text
    return result.json()
def action(client,data,item,key,actor='buyer',**values):return send(client,data,'srm/documents/'+item['id']+'/'+key,actor,version=item['version'],**values)
def approve(client,data,item,actor='manager'):return action(client,data,item,'review',actor,decision='approve',note='Independently reviewed supporting evidence')


def sourcing(client,data,qty=12,both=False):
    req = send(client,data,'srm/requirements',product_id=str(data['product'].id),warehouse_id=data['warehouse_id'],quantity=qty,needed_on=data['due'],note='Business demand')
    pr = send(client,data,'srm/requisitions',needed_on=data['due'],lines=[{'requirement_id':req['id'],'quantity':qty}])
    pr = approve(client,data,action(client,data,pr,'submit'))
    rfq = send(client,data,'srm/rfqs',requisition_id=pr['id'],closes_on=data['today'],supplier_ids=[data['supplier_id']]+([data['supplier2_id']] if both else []),terms='Delivered price and committed lead time')
    rfq = action(client,data,rfq,'distribute')
    quote = offer(client,data,rfq)
    return req,pr,rfq,quote
def offer(client,data,rfq,actor='vendor',price=60,**changes):
    return send(client,data,'supplier/quotations',actor,rfq_id=rfq['id'],supplier_reference='SUPPLIER-OFFER-1',valid_until=data['valid'],delivery_on=data['delivery'],
        lead_time_days=5,minimum_order_quantity=1,payment_term_id=str(data['term'].id),freight=12,
        lines=[{'rfq_line_id':row['id'],'unit_price':price,'tax_rate':18} for row in rfq['lines']],**changes)
def po_chain(client,data,qty=12):
    req,pr,rfq,quote = sourcing(client,data,qty)
    award = approve(client,data,send(client,data,'srm/awards',quotation_id=quote['id'],note='Best compliant delivered offer'))
    po = approve(client,data,action(client,data,send(client,data,'srm/purchase-orders',award_id=award['id']),'submit'))
    po = send(client,data,'supplier/documents/'+po['id']+'/acknowledge','vendor',version=po['version'],decision='accept',promised_delivery_on=data['delivery'])
    return req,pr,rfq,quote,award,po
def receive(client,data,po,qty=12,damage=0,asn=True):
    advice = send(client,data,'supplier/asns','vendor',purchase_order_id=po['id'],dispatch_on=data['today'],estimated_arrival=data['delivery'],carrier='Actual carrier',tracking_reference=str(uuid.uuid4()),lines=[{'po_line_id':po['lines'][0]['id'],'quantity':qty}]) if asn else None
    grn = send(client,data,'wms/receiving','owner',purchase_order_id=po['id'],asn_id=advice['id'] if advice else None,supplier_id=data['supplier_id'],supplier_po_reference=po['code'],delivery_reference=str(uuid.uuid4()),bin_id=data['receiving'],
        lines=[{'product_id':str(data['product'].id),'purchase_order_line_id':po['lines'][0]['id'],'expected_quantity':qty,'received_quantity':qty,'damaged_quantity':damage}])
    receipts = client.get('/api/v1/srm/receipts?purchase_order_id='+po['id'],headers=data['buyer']).json()
    receipt = next(row for row in receipts if row['grn_id'] == grn['id'])
    return grn,receipt,advice
def inspect(client,data,receipt,accepted=12,rejected=0,hold=0,source='receiving'):
    return send(client,data,'wms/qc','owner',receipt_line_id=receipt['id'],product_id=str(data['product'].id),bin_id=data['receiving'],accepted_quantity=accepted,rejected_quantity=rejected,hold_quantity=hold,source_bucket=source,note='Actual inspection results')
def invoice(client,data,po,qty=12,price=60,total='861.60',**changes):
    return send(client,data,'supplier/invoices','vendor',purchase_order_id=po['id'],supplier_invoice_number='INV-'+str(uuid.uuid4()),invoice_date=data['today'],declared_total=total,freight=12,
        lines=[{'po_line_id':po['lines'][0]['id'],'quantity':qty,'unit_price':price,'tax_rate':18}],**changes)


def test_complete_supplier_portal_procurement_to_verified_payment(client,procurement):
    data = procurement;req,pr,rfq,quote,award,po = po_chain(client,data)
    assert D(quote['data']['landed_cost']) == D('861.60')
    assert 'history' not in quote and 'created_by' not in quote
    grn,receipt,advice = receive(client,data,po)
    assert grn['data']['po_provenance'] == 'approved_internal_purchase_order'
    inspect(client,data,receipt)
    send(client,data,'wms/putaway','owner',receipt_line_id=receipt['id'],product_id=str(data['product'].id),source_bin_id=data['receiving'],target_bin_id=data['storage'],quantity=12)
    bill = invoice(client,data,po);bill = action(client,data,bill,'match','finance')
    assert bill['status'] == 'matched' and bill['data']['match_result']['lines'][0]['grn_ids'] == [grn['id']]
    bill = approve(client,data,action(client,data,bill,'submit-invoice','finance'),'finance')
    settlement = send(client,data,'srm/payments','owner',invoice_id=bill['id'],amount='861.60',paid_on=data['today'],evidence_reference='BANK-PROOF-1',note='Verified actual bank settlement')
    assert client.get('/api/v1/supplier/documents/payments',headers=data['vendor']).json()['total'] == 0
    settlement = approve(client,data,settlement,'finance');assert settlement['status'] == 'posted'
    current = client.get('/api/v1/srm/documents/invoices/'+bill['id'],headers=data['finance']).json()
    assert current['status'] == 'paid' and D(current['data']['payment_balance']) == 0
    assert settlement['data']['bank_execution_requested'] is False and settlement['data']['general_ledger_posted'] is False
    assert client.get('/api/v1/supplier/documents/payments',headers=data['vendor']).json()['total'] == 1
    perf = client.get('/api/v1/supplier/performance',headers=data['vendor']).json()[0]
    assert D(perf['quality_receipt_line_pass_percent']) == 100 and D(perf['paid_amount']) == D('861.60')


def test_supplier_inbox_scope_private_comparison_and_role_assignment(client,procurement):
    data = procurement;req,pr,rfq,quote = sourcing(client,data,both=False)
    assert client.get('/api/v1/supplier/documents/rfqs',headers=data['vendor']).json()['total'] == 1
    assert client.get('/api/v1/supplier/documents/rfqs',headers=data['vendor2']).json()['total'] == 0
    assert client.get('/api/v1/supplier/documents/item/'+rfq['id'],headers=data['vendor2']).status_code == 404
    assert client.get('/api/v1/supplier/documents/item/'+rfq['id'],headers=data['vendor']).status_code == 200
    assert client.get('/api/v1/srm/rfqs/'+rfq['id']+'/comparison',headers=data['vendor']).status_code == 403
    assert client.get('/api/v1/srm/documents/quotations/'+quote['id'],headers=data['other']).status_code == 404
    assert client.get('/api/v1/supplier/documents/item/'+quote['id'],headers=data['vendor2']).status_code == 404
    assert client.post('/api/v1/supplier/quotations',headers=data['vendor2'],json={**cmd(), 'rfq_id':rfq['id'],'supplier_id':data['supplier_id'],'supplier_reference':'FORGED','valid_until':data['valid'],'delivery_on':data['delivery'],'lead_time_days':1,'payment_term_id':str(data['term'].id),'lines':[{'rfq_line_id':rfq['lines'][0]['id'],'unit_price':1,'tax_rate':18}]}).status_code == 403


def test_requisition_and_po_approval_cannot_be_self_approved(client,procurement):
    data = procurement
    req = send(client,data,'srm/requirements',product_id=str(data['product'].id),warehouse_id=data['warehouse_id'],quantity=10,needed_on=data['due'])
    pr = send(client,data,'srm/requisitions',needed_on=data['due'],lines=[{'requirement_id':req['id'],'quantity':10}]);pr = action(client,data,pr,'submit')
    assert client.post('/api/v1/srm/documents/'+pr['id']+'/review',headers=data['buyer'],json=cmd(pr,decision='approve',note='Self')).status_code == 403
    assert client.post('/api/v1/srm/rfqs',headers=data['buyer'],json=cmd(requisition_id=pr['id'],closes_on=data['today'],supplier_ids=[data['supplier_id']])).status_code == 409
    assert client.post('/api/v1/srm/requisitions',headers=data['buyer'],json=cmd(needed_on=data['due'],lines=[{'requirement_id':req['id'],'quantity':1}])).status_code == 409


def test_commercial_comparison_and_award_lock_offer_revisions(client,procurement):
    data = procurement;req,pr,rfq,quote = sourcing(client,data,both=True)
    other = offer(client,data,rfq,'vendor2',price=65)
    comparison = client.get('/api/v1/srm/rfqs/'+rfq['id']+'/comparison',headers=data['buyer']).json()
    assert len(comparison) == 2 and comparison[0]['id'] == quote['id'] and D(comparison[0]['total_amount']) < D(comparison[1]['total_amount'])
    award = send(client,data,'srm/awards',quotation_id=quote['id'],note='Best compliant offer')
    result = client.post('/api/v1/supplier/quotations',headers=data['vendor'],json=cmd(rfq_id=rfq['id'],version=quote['version'],supplier_reference='CHANGE',valid_until=data['valid'],delivery_on=data['delivery'],lead_time_days=1,payment_term_id=str(data['term'].id),lines=[{'rfq_line_id':rfq['lines'][0]['id'],'unit_price':1,'tax_rate':18}]))
    assert result.status_code == 409
    assert client.post('/api/v1/srm/purchase-orders',headers=data['buyer'],json=cmd(award_id=award['id'])).status_code == 409


def test_grn_over_receipt_asn_and_external_reference_bypass_are_blocked(client,procurement):
    data = procurement;*_,po = po_chain(client,data)
    grn,receipt,asn = receive(client,data,po)
    values = {'supplier_id':data['supplier_id'],'supplier_po_reference':po['code'],'delivery_reference':'ANOTHER-DN','bin_id':data['receiving'],
        'lines':[{'product_id':str(data['product'].id),'expected_quantity':1,'received_quantity':1}]}
    assert client.post('/api/v1/wms/receiving',headers=data['owner'],json=cmd(**values)).json()['error']['code'] == 'internal_po_link_required'
    values['purchase_order_id'] = po['id'];values['lines'][0]['purchase_order_line_id'] = po['lines'][0]['id']
    assert client.post('/api/v1/wms/receiving',headers=data['owner'],json=cmd(**values)).status_code == 409
    assert client.post('/api/v1/wms/qc',headers=data['owner'],json=cmd(product_id=str(data['product'].id),bin_id=data['receiving'],accepted_quantity=12,note='No reference')).json()['error']['code'] == 'receipt_qc_reference_required'


def test_damage_rejection_hold_and_unaccepted_goods_block_payment(client,procurement):
    data = procurement;*_,po = po_chain(client,data)
    grn,receipt,asn = receive(client,data,po,damage=2)
    inspect(client,data,receipt,accepted=6,rejected=1,hold=3)
    bill = action(client,data,invoice(client,data,po),'match','finance')
    assert bill['status'] == 'held' and 'accepted_grn_quantity_exceeded' in bill['data']['match_result']['reasons']
    assert client.post('/api/v1/srm/documents/'+bill['id']+'/submit-invoice',headers=data['finance'],json=cmd(bill)).status_code == 409
    inspect(client,data,receipt,accepted=3,source='hold')
    receipts = client.get('/api/v1/srm/receipts?purchase_order_id='+po['id'],headers=data['buyer']).json()
    assert D(receipts[0]['accepted']) == 9 and D(receipts[0]['damaged']) == 2 and D(receipts[0]['rejected']) == 1


def test_invoice_match_rejects_price_and_total_variance_and_duplicate_quantity(client,procurement):
    data = procurement;*_,po = po_chain(client,data);_,receipt,_ = receive(client,data,po);inspect(client,data,receipt)
    bad = action(client,data,invoice(client,data,po,price=61,total='875.76'),'match','finance')
    assert bad['status'] == 'held' and 'po_price_or_tax_variance' in bad['data']['match_result']['reasons']
    bill = action(client,data,invoice(client,data,po),'match','finance');assert bill['status'] == 'matched'
    duplicate = action(client,data,invoice(client,data,po),'match','finance')
    assert duplicate['status'] == 'held' and 'accepted_grn_quantity_exceeded' in duplicate['data']['match_result']['reasons']


def test_payment_pending_reservations_and_independent_review(client,procurement):
    data = procurement;*_,po = po_chain(client,data);_,receipt,_ = receive(client,data,po);inspect(client,data,receipt)
    bill = action(client,data,invoice(client,data,po),'match','finance');bill = approve(client,data,action(client,data,bill,'submit-invoice','finance'),'finance')
    payment = send(client,data,'srm/payments','owner',invoice_id=bill['id'],amount=500,paid_on=data['today'],evidence_reference='BANK-PART-1',note='Actual settlement proof')
    assert client.post('/api/v1/srm/documents/'+payment['id']+'/review',headers=data['owner'],json=cmd(payment,decision='approve',note='Self')).status_code == 403
    assert client.post('/api/v1/srm/payments',headers=data['owner'],json=cmd(invoice_id=bill['id'],amount=500,paid_on=data['today'],evidence_reference='BANK-PART-2',note='Another')).status_code == 409
    payment = approve(client,data,payment,'finance')
    assert client.get('/api/v1/srm/documents/invoices/'+bill['id'],headers=data['finance']).json()['status'] == 'part_paid'


def test_linked_quarantine_disposition_and_approved_writeoff_preserve_quality_history(client,procurement):
    data = procurement;*_,po = po_chain(client,data);_,receipt,_ = receive(client,data,po)
    inspect(client,data,receipt,accepted=10,hold=2)
    assert client.post('/api/v1/wms/disposition',headers=data['owner'],json=cmd(product_id=str(data['product'].id),bin_id=data['receiving'],source_bucket='hold',target_bucket='damage',quantity=2,note='Damage')).status_code == 409
    send(client,data,'wms/disposition','owner',receipt_line_id=receipt['id'],product_id=str(data['product'].id),bin_id=data['receiving'],source_bucket='hold',target_bucket='damage',quantity=2,note='Confirmed transit damage')
    request = send(client,data,'wms/adjustment','owner',receipt_line_id=receipt['id'],product_id=str(data['product'].id),bin_id=data['receiving'],bucket='damage',quantity_change=-2,note='Approved damaged goods disposal')
    send(client,data,'wms/operations/'+request['id']+'/review','operator',version=request['version'],decision='approve',note='Witnessed disposal')
    row = client.get('/api/v1/srm/receipts?purchase_order_id='+po['id'],headers=data['buyer']).json()[0]
    assert D(row['damaged']) == 2 and D(row['accepted']) == 10 and D(row['hold']) == 0
    groups = client.get('/api/v1/wms/balances?product_id='+str(data['product'].id),headers=data['owner']).json()
    assert D(groups[0]['on_hand']) == 10


def test_purchase_uom_and_zero_tolerance_invoice_total(client,procurement,db):
    data = procurement
    carton = db.scalar(select(master.Uom).where(master.Uom.company_id == data['company'],master.Uom.code == 'CTN'))
    data['product'].purchase_uom_id = carton.id;data['product'].conversion_factor = 6;db.commit()
    req,pr,rfq,quote = sourcing(client,data,qty=12)
    assert D(rfq['lines'][0]['quantity']) == 2 and D(rfq['lines'][0]['base_quantity']) == 12
    assert rfq['lines'][0]['uom_code'] == 'CTN'
    cfg = client.get('/api/v1/admin/settings',headers=data['owner']).json()
    assert client.put('/api/v1/admin/settings',headers=data['owner'],json={**cfg,'currency':'USD'}).status_code == 409


def test_invoice_correction_reuses_unapproved_identity_and_keeps_audit(client,procurement):
    data = procurement;*_,po = po_chain(client,data);_,receipt,_ = receive(client,data,po);inspect(client,data,receipt)
    bill = action(client,data,invoice(client,data,po,price=61,total='875.76'),'match','finance')
    corrected = send(client,data,'supplier/invoices','vendor',version=bill['version'],purchase_order_id=po['id'],supplier_invoice_number=bill['reference'],invoice_date=data['today'],declared_total='861.60',freight=12,
        lines=[{'po_line_id':po['lines'][0]['id'],'quantity':12,'unit_price':60,'tax_rate':18}])
    assert corrected['id'] == bill['id']
    corrected = action(client,data,corrected,'match','finance');assert corrected['status'] == 'matched'
    assert any(h['action'] == 'invoice.previous_revision' for h in corrected['history'])


def test_step7_stock_command_receipts_survive_optional_po_provenance_upgrade(client,procurement,db):
    from app.sales import common,models as sales_models
    from app.wms.schemas import Receive
    data=procurement
    body=cmd(supplier_id=data['supplier_id'],supplier_po_reference='EXTERNAL-OLD-PO',delivery_reference='EXTERNAL-OLD-DN',bin_id=data['receiving'],
        lines=[{'product_id':str(data['product'].id),'expected_quantity':2,'received_quantity':2}])
    response=client.post('/api/v1/wms/receiving',headers=data['owner'],json=body);assert response.status_code==200
    receipt=db.scalar(select(sales_models.SalesCommandReceipt).where(sales_models.SalesCommandReceipt.company_id==data['company'],sales_models.SalesCommandReceipt.command_id==uuid.UUID(body['command_id'])))
    legacy=Receive(**body).model_dump(mode='json');legacy.pop('purchase_order_id');legacy.pop('asn_id');legacy['lines'][0].pop('purchase_order_line_id')
    receipt.fingerprint=common.digest({'path':'wms.receiving','body':legacy});db.commit()
    assert client.post('/api/v1/wms/receiving',headers=data['owner'],json=body).json()==response.json()
    assert client.post('/api/v1/wms/receiving',headers=data['owner'],json={**body,'purchase_order_id':str(uuid.uuid4())}).status_code==409
