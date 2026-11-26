"""Acceptance chains use real HTTP commands, PostgreSQL and the durable outbox.

Only initial identities/master data are fixtures. No business handler is mocked.
The surrounding test transaction rolls back every business record.
"""
import uuid
from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import select, func

from app.db.models import Role, User
from app.masters import models as master
from app.wms import models as wm
from app.business_events import models as events, service as bus
from app.crm.models import CustomerLocation
from test_sales import sales, create, action
from test_commerce import shop, cart, checkout
from test_finance import finance, approve, call as money
from test_foundation import header, sign_in
from test_logistics import call as logistics, start, arrive, pod
from test_customer_service import complaint, receive_return, case_action
from test_wms import inventory
from test_procurement import procurement, send, action as srm_action, approve as srm_approve, offer, receive, inspect, invoice
from wms_support import setup, post


def drain(db, sales):
    # Processing an event may emit a later event; each sweep is deliberately bounded.
    for _ in range(4):
        bus.dispatch_company(db, sales['company'])
        db.commit()
    db.expire_all()
    failed = list(db.scalars(select(events.Delivery).where(
        events.Delivery.company_id == sales['company'],
        events.Delivery.status.in_(['blocked', 'retry', 'dead_letter']))))
    assert not failed, [(row.consumer, row.last_code) for row in failed]


def reconciled(db, sales):
    balances = list(db.scalars(select(wm.Balance).where(wm.Balance.company_id == sales['company'])))
    ledger_keys = set(db.execute(select(wm.Ledger.product_id, wm.Ledger.bin_id, wm.Ledger.bucket).where(
        wm.Ledger.company_id == sales['company'])).all())
    assert ledger_keys <= {(b.product_id, b.bin_id, b.bucket) for b in balances}
    for row in balances:
        quantity, reserved = db.execute(select(
            func.coalesce(func.sum(wm.Ledger.quantity_in - wm.Ledger.quantity_out), 0),
            func.coalesce(func.sum(wm.Ledger.reserved_delta), 0)).where(
                wm.Ledger.company_id == row.company_id, wm.Ledger.product_id == row.product_id,
                wm.Ledger.bin_id == row.bin_id, wm.Ledger.bucket == row.bucket)).one()
        assert (quantity, reserved) == (row.quantity, row.reserved)
        assert 0 <= row.reserved <= row.quantity


def deliver(client, sales, db, order, bins):
    role = db.scalar(select(Role).where(Role.code == 'driver', Role.company_id.is_(None)))
    user = User(company_id=sales['company'], email='uat-driver@example.com', full_name='UAT Driver',
                password_hash=sales['accounts']['owner'].password_hash, roles=[role])
    db.add(user); db.flush()
    driver = master.Driver(company_id=sales['company'], code='UAT-DRIVER', name='UAT Driver', user_id=user.id,
                           license_number='UAT-LICENCE', license_expiry=date.today() + timedelta(days=365))
    db.add(driver); db.flush()
    vehicle = master.Vehicle(company_id=sales['company'], code='UAT-VAN', name='UAT Van',
                             registration_number='KA01UAT01', capacity_kg=100, driver_id=driver.id)
    db.add(vehicle); db.commit()
    sales['accounts']['driver'] = user
    sales['driver'] = header(sign_in(client, sales['accounts'], 'driver'))
    drain(db, sales)
    order = client.get('/api/v1/sales/orders/' + order['id'], headers=sales['owner']).json()
    assert order['status'] == 'allocated'
    reservations = list(db.scalars(select(wm.Reservation).where(wm.Reservation.order_id == uuid.UUID(order['id']), wm.Reservation.status == 'reserved')))
    order = post(client, sales, 'orders/' + order['id'] + '/pick', version=order['version'],
                 staging_bin_id=bins['dispatch'], reservation_ids=[str(r.id) for r in reservations])
    order = post(client, sales, 'orders/' + order['id'] + '/pack', version=order['version'],
                 cartons=1, weight_kg=2, packing_reference='UAT-PACK')
    drain(db, sales)
    from app.logistics.models import Delivery
    delivery = db.scalar(select(Delivery).where(Delivery.order_id == uuid.UUID(order['id'])))
    assert delivery is not None
    delivery = logistics(client, sales, 'deliveries/' + str(delivery.id) + '/collection-terms',
                         {'version': delivery.version}, cod_due=0, reference='Approved credit terms')
    run = logistics(client, sales, 'runs', name='UAT route', run_date=sales['today'],
                    warehouse_id=bins['warehouse_id'], driver_id=str(driver.id), vehicle_id=str(vehicle.id),
                    delivery_ids=[delivery['id']])
    run = start(client, sales, {'run': run})
    delivery = pod(client, sales, arrive(client, sales, run['stops'][0]), quantity=1)
    assert delivery['status'] == 'delivered'
    drain(db, sales)
    order = client.get('/api/v1/sales/orders/' + order['id'], headers=sales['owner']).json()
    assert order['status'] == 'delivered'
    return order, delivery


@pytest.mark.parametrize('origin', ['ecommerce', 'crm'])
def test_order_to_real_pod_collection_and_return_credit(client, sales, shop, finance, db, origin):
    bins = setup(client, sales, db, 20)
    db.add(events.Policy(company_id=sales['company'], warehouse_id=uuid.UUID(bins['warehouse_id'])))
    db.add(CustomerLocation(company_id=sales['company'], executive_id=sales['accounts']['field'].id,
                            customer_id=sales['customer'].id, latitude=12.97, longitude=77.59))
    db.commit()
    if origin == 'ecommerce':
        cart(client, shop)
        order, payload = checkout(client, shop)
        assert client.post('/api/v1/portal/checkout', headers=shop['buyer'], json=payload).json()['id'] == order['id']
    else:
        result = client.post('/api/v1/crm/opportunities', headers=sales['owner'], json={
            'customer_id': str(sales['customer'].id), 'executive_id': str(sales['accounts']['field'].id),
            'title': 'Monthly packaging supplies', 'expected_value': '100'})
        assert result.status_code == 200, result.text
        opportunity = result.json()
        quote = create(client, sales, 'quotations', source='crm', opportunity_id=opportunity['id'])
        quote = action(client, sales, quote, 'submit', 'quotations')
        order = action(client, sales, quote, 'convert', 'quotations')
        assert order['quotation_id'] == quote['id']
    order, delivery = deliver(client, sales, db, order, bins)
    docs = client.get('/api/v1/finance/documents?kind=customer_invoice', headers=sales['owner']).json()['items']
    assert len(docs) == 1
    inv = docs[0]
    if inv['status'] == 'pending_tax':
        inv = money(client, sales, 'documents/' + inv['id'] + '/tax-review', version=inv['version'],
                    place_of_supply='29', reference='Verified delivery destination')
    assert D(inv['amount']) == 118 and inv['status'] == 'posted' and inv['data']['order_id'] == order['id']
    receipt = approve(client, sales, money(client, sales, 'receipts',
        customer_id=str(sales['customer'].id), bank_account_id=finance['bank']['id'],
        amount='118', posted_on=sales['today'], reference='UAT bank collection'))
    money(client, sales, 'documents/' + receipt['id'] + '/allocate', version=receipt['version'],
          reference='Settlement of delivered order', lines=[{'invoice_id': inv['id'], 'amount': '118'}])
    drain(db, sales)
    dashboard = client.get('/api/v1/finance/dashboard', headers=sales['owner']).json()
    assert D(dashboard['ar']) == 0 and D(dashboard['trial_balance_difference']) == 0
    assert D(dashboard['cash_bank']) == 10118
    assert D(dashboard['stock']) == 1140 and D(dashboard['in_transit']) == 0
    assert sum((b.quantity for b in db.scalars(select(wm.Balance).where(
        wm.Balance.company_id == sales['company'], wm.Balance.bucket == 'available'))), D(0)) == 19
    reconciled(db, sales)
    case = complaint(client, sales, order)
    case, _ = receive_return(client, sales, db, case, order)
    case = case_action(client, sales, case, 'resolve', actor='finance', kind='credit_note', invoice_id=inv['id'],
                       reference='Verified customer return', root_cause='Outer packaging damaged in handling.',
                       message='Returned quantity credited after warehouse inspection.')
    credit = client.get('/api/v1/finance/documents/' + case['resolution']['credit_note_id'], headers=sales['owner']).json()
    approve(client, sales, credit, actor='owner')
    case = case_action(client, sales, case, 'close', message='Credit issued and customer notified.')
    assert case['status'] == 'closed'
    drain(db, sales)
    dashboard = client.get('/api/v1/finance/dashboard', headers=sales['owner']).json()
    assert D(dashboard['ar']) == -118 and D(dashboard['trial_balance_difference']) == 0
    assert D(dashboard['stock']) == 1200 and D(dashboard['in_transit']) == 0
    assert sum((b.quantity for b in db.scalars(select(wm.Balance).where(
        wm.Balance.company_id == sales['company'], wm.Balance.bucket == 'available'))), D(0)) == 20
    reconciled(db, sales)


def test_stock_shortage_through_sourcing_receipt_match_and_bank_payment(client, sales, procurement, finance, db):
    data = procurement
    db.get(master.Supplier, uuid.UUID(data['supplier_id'])).email = 'uat-supplier@example.com'
    sales['product'].reorder_level = 5; sales['product'].safety_stock = 12; db.commit()
    post(client, sales, 'requirements/refresh')
    demands = client.get('/api/v1/srm/requirements', headers=data['buyer']).json()['items']
    demand = next(r for r in demands if r['warehouse_id'] == data['warehouse_id'])
    assert D(demand['quantity']) == 12 and demand['reason'] == 'reorder_or_shortage'
    pr = send(client, data, 'srm/requisitions', needed_on=data['due'], lines=[{'requirement_id': demand['id'], 'quantity': 12}])
    pr = srm_approve(client, data, srm_action(client, data, pr, 'submit'))
    rfq = send(client, data, 'srm/rfqs', requisition_id=pr['id'], closes_on=data['today'], supplier_ids=[data['supplier_id']])
    rfq = srm_action(client, data, rfq, 'distribute')
    quoted = offer(client, data, rfq)
    award = srm_approve(client, data, send(client, data, 'srm/awards', quotation_id=quoted['id'], note='Compliant offer'))
    po = srm_approve(client, data, srm_action(client, data, send(client, data, 'srm/purchase-orders', award_id=award['id']), 'submit'))
    po = send(client, data, 'supplier/documents/' + po['id'] + '/acknowledge', 'vendor', version=po['version'], decision='accept', promised_delivery_on=data['delivery'])
    grn, receipt, _ = receive(client, data, po)
    inspect(client, data, receipt)
    send(client, data, 'wms/putaway', 'owner', receipt_line_id=receipt['id'], product_id=str(data['product'].id),
         source_bin_id=data['receiving'], target_bin_id=data['storage'], quantity=12)
    bill = srm_action(client, data, invoice(client, data, po), 'match', 'finance')
    assert bill['status'] == 'matched' and bill['data']['match_result']['lines'][0]['grn_ids'] == [grn['id']]
    bill = srm_approve(client, data, srm_action(client, data, bill, 'submit-invoice', 'finance'), 'finance')
    payable = client.get('/api/v1/finance/documents?kind=supplier_invoice', headers=sales['owner']).json()['items']
    assert len(payable) == 1 and D(payable[0]['amount']) == D('861.60')
    voucher = money(client, sales, 'payments', invoice_id=bill['id'], bank_account_id=finance['bank']['id'],
                    amount='861.60', paid_on=sales['today'], method='bank_transfer',
                    evidence_reference='UAT bank debit', note='Actual bank settlement verified')
    money(client, sales, 'payments/' + voucher['id'] + '/review', actor='finance', version=voucher['version'],
          decision='approve', reference='Independent bank check', note='Invoice and bank debit agree')
    drain(db, sales)
    dashboard = client.get('/api/v1/finance/dashboard', headers=sales['owner']).json()
    assert D(dashboard['ap']) == 0 and D(dashboard['cash_bank']) == D('9138.40')
    assert D(dashboard['trial_balance_difference']) == 0
    assert D(dashboard['stock']) == 720 and D(dashboard['in_transit']) == 0
    reconciled(db, sales)
    balances = list(db.scalars(select(wm.Balance).where(wm.Balance.company_id == sales['company'])))
    assert sum((b.quantity for b in balances), D(0)) == 12 and all(b.reserved == 0 for b in balances)
