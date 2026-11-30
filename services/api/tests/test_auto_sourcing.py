import uuid
from datetime import datetime, timedelta
from decimal import Decimal as D
import pytest
from sqlalchemy import func, select
from app.auctions import live, models as am
from app.auto_sourcing import models as m, service as auto
from app.db.models import utcnow
from app.masters import models as master
from app.procurement import models as pm
from app.sales import models as so
from test_auction_live import room, get, bid
from test_auction_participants import published, invite, qualify, post
from test_auctions import auction_data, create, call, approve
from test_commerce import shop, cart, checkout
from test_procurement import procurement
from test_sales import sales, cmd
from test_wms import inventory


# ------------------------------------------------------------------ pricing rules

def test_starting_price_is_seventy_percent_of_the_customers_discounted_price():
    assert auto.start_unit_price(D('100'), 70) == D('70.000000')
    assert auto.start_unit_price(D('85'), 70) == D('59.500000')      # 15% discounted customer
    assert auto.start_unit_price(D('65'), 70) == D('45.500000')      # special rate keeps its margin


def test_ladder_steps_three_percent_of_start_from_the_current_lowest_bid_with_a_floor():
    assert auto.lot_step(D('200'), 3) == D('6.00')
    assert auto.ladder_limits(D('200'), None, 3, 50) == (D('194.00'), D('100.00'))   # first bid
    assert auto.ladder_limits(D('200'), D('194'), 3, 50)[0] == D('188.00')           # next supplier
    assert auto.ladder_limits(D('200'), D('188'), 3, 50)[0] == D('182.00')
    assert auto.lot_floor(D('59.50'), 50) == D('29.75')


# ------------------------------------------------------------------ live ladder and floor

@pytest.fixture
def ladder_room(client, auction_data, db, monkeypatch):
    """A live auction whose draft configuration carries the auto-sourcing ladder marker."""
    data, payload, _, _ = auction_data
    category = master.ProductCategory(company_id=data['company'], code='LADDER', name='Food packaging')
    capability = master.SupplierCategory(company_id=data['company'], code='LADDER-PACK', name='Food contact packaging')
    db.add_all([category, capability]); db.flush(); data['product'].category_id = category.id
    for key in ('supplier_id', 'supplier2_id'):
        supplier = db.get(master.Supplier, uuid.UUID(data[key])); supplier.onboarding_status = 'completed'; supplier.supplied_categories = [capability]
    db.commit()
    row = create(client, data, payload)
    draft = db.get(am.Auction, uuid.UUID(row['id']))
    draft.config = {**draft.config, 'auto_sourcing': {'reduction_basis': 'market_lowest_lot_bid', 'step_percent': 3, 'floor_percent': 50}}; db.commit()
    row = call(client, data, '/' + row['id'] + '/submit', version=draft.version); row = approve(client, data, row)
    row = call(client, data, '/' + row['id'] + '/publish', actor='manager', version=row['version'])
    coverage = [{'product_category_id': str(category.id), 'supplier_category_id': str(capability.id)}]
    parts = []
    for actor in ('vendor', 'vendor2'):
        part = qualify(client, data, row, invite(client, data, row, actor), coverage)
        detail = client.get('/api/v1/supplier/auctions/' + part['id'], headers=data[actor]).json()
        post(client, data, 'supplier/auctions/' + part['id'] + '/respond', actor, version=part['version'], decision='confirm', accept_terms=True, terms_digest=detail['terms_digest'])
        parts.append(part)
    now = {'at': datetime.fromisoformat(row['config']['opens_at'])}
    monkeypatch.setattr(live, 'clock', lambda db: now['at'])
    return data, row, parts, now


def test_market_ladder_requires_undercutting_the_lowest_bid_and_respects_the_floor(client, ladder_room, db):
    data, auction, parts, now = ladder_room
    start = D(auction['config']['lots'][0]['starting_price'])
    step = auto.lot_step(start, 3)
    state = get(client, data, parts[0])
    too_high = client.post('/api/v1/supplier/auctions/' + parts[0]['id'] + '/bids', headers=data['vendor'],
        json=cmd(revision=state['revision'], sequence=state['sequence'], prices=[{'lot': 0, 'amount': str(start - step + D('0.01'))}])).json()
    assert not too_high['accepted'] and too_high['code'] == 'ladder_step'
    first, _ = bid(client, data, parts[0], get(client, data, parts[0]), amount=str(start - step))
    assert first['accepted']
    state = get(client, data, parts[1], 'vendor2')
    same = client.post('/api/v1/supplier/auctions/' + parts[1]['id'] + '/bids', headers=data['vendor2'],
        json=cmd(revision=state['revision'], sequence=state['sequence'], prices=[{'lot': 0, 'amount': str(start - step)}])).json()
    assert not same['accepted'] and same['code'] == 'ladder_step'   # must bid lower than the first supplier
    second, _ = bid(client, data, parts[1], get(client, data, parts[1], 'vendor2'), amount=str(start - 2 * step), actor='vendor2')
    assert second['accepted']
    state = get(client, data, parts[0])
    below = client.post('/api/v1/supplier/auctions/' + parts[0]['id'] + '/bids', headers=data['vendor'],
        json=cmd(revision=state['revision'], sequence=state['sequence'], prices=[{'lot': 0, 'amount': str(auto.lot_floor(start, 50) - D('0.01'))}])).json()
    assert not below['accepted'] and below['code'] == 'floor_price'


def test_existing_auctions_keep_their_own_bid_rule(client, room, db):
    data, auction, parts, now = room
    first, _ = bid(client, data, parts[0], get(client, data, parts[0]), amount='9900.00')
    same_price, _ = bid(client, data, parts[1], get(client, data, parts[1], 'vendor2'), amount='9900.00', actor='vendor2')
    assert first['accepted'] and same_price['accepted']   # no ladder without the auto-sourcing marker


# ------------------------------------------------------------------ end to end

@pytest.fixture
def automated(client, shop, auction_data, db):
    data = auction_data[0]
    product = db.get(master.Product, shop['product'].id)
    category = master.ProductCategory(company_id=data['company'], code='AUTO-PACK', name='Food packaging')
    capability = master.SupplierCategory(company_id=data['company'], code='AUTO-FOOD-PACK', name='Food contact packaging')
    db.add_all([category, capability]); db.flush(); product.category_id = category.id
    warehouse = db.get(master.Warehouse, uuid.UUID(data['warehouse_id']))
    warehouse.address = {'line1': '12 Industrial Road', 'city': 'Bengaluru', 'state': 'Karnataka', 'country': 'India'}
    local = db.get(master.Supplier, uuid.UUID(data['supplier_id']))
    local.onboarding_status = 'completed'; local.supplied_categories = [capability]; local.address = {'city': 'Bengaluru', 'state': 'Karnataka'}
    remote = db.get(master.Supplier, uuid.UUID(data['supplier2_id']))
    remote.onboarding_status = 'completed'; remote.supplied_categories = [capability]; remote.address = {'city': 'Pune', 'state': 'Maharashtra'}
    store = db.scalar(select(__import__('app.commerce.models', fromlist=['Store']).Store).where(
        __import__('app.commerce.models', fromlist=['Store']).Store.company_id == shop['company']))
    store.fulfilment = {**(store.fulfilment or {}), 'warehouse_ids': [data['warehouse_id']], 'out_of_stock': 'allow_backorder'}
    db.commit()
    settings = {'payment_term_id': str(shop['term'].id), 'categories': [{'product_category_id': str(category.id), 'supplier_category_ids': [str(capability.id)]}]}
    saved = client.put('/api/v1/auto-sourcing/policy', headers=data['manager'],
        json=cmd(buyer_id=str(data['accounts']['manager'].id), enabled=True, settings=settings))
    assert saved.status_code == 200, saved.text
    return {**data, **shop, 'category': category, 'capability': capability, 'policy': saved.json()}


def submit(client, data, actor='manager', expected=200):
    current = client.get('/api/v1/auto-sourcing/policy', headers=data[actor]).json()
    response = client.post('/api/v1/auto-sourcing/policy/submit', headers=data[actor], json=cmd(version=current['version']))
    assert response.status_code == expected, response.text
    return response.json()


def decide(client, data, request_id, action='approve', note='', actor='owner', expected=200):
    detail = client.get('/api/v1/approvals/requests/' + request_id, headers=data[actor]).json()
    response = client.post('/api/v1/approvals/requests/' + request_id + '/decision', headers=data[actor], json=cmd(version=detail['version'], action=action, note=note or 'Approved'))
    assert response.status_code == expected, response.text
    return response.json()


def approve_policy(client, data):
    policy = submit(client, data)
    decide(client, data, policy['approval_request_id'])
    return client.get('/api/v1/auto-sourcing/policy', headers=data['owner']).json()


def test_policy_is_routed_to_the_approval_inbox_and_decided_there(client, automated):
    assert automated['policy']['status'] == 'draft'
    policy = submit(client, automated)
    assert policy['status'] == 'pending_approval' and policy['approval_request_id']
    request_id = policy['approval_request_id']
    # editing is locked while the policy awaits approval
    locked = client.put('/api/v1/auto-sourcing/policy', headers=automated['manager'], json=cmd(version=policy['version'], buyer_id=str(automated['accounts']['manager'].id), enabled=True, settings=policy['settings']))
    assert locked.status_code == 409
    inbox = client.get('/api/v1/approvals/requests', headers=automated['owner']).json()
    row = next(item for item in inbox['items'] if item['id'] == request_id)
    assert row['approval_type'] == 'auto_sourcing_policy' and 'approve' in row['actions']
    detail = client.get('/api/v1/approvals/requests/' + request_id, headers=automated['owner']).json()
    assert detail['source_path'] == '/auctions?tab=auto-sourcing'
    assert detail['context']['summary']['category_mapping'] == ['Food packaging -> Food contact packaging']
    assert detail['context']['summary']['starting_price'].startswith('70%')
    decide(client, automated, request_id, actor='manager', expected=403)                       # author cannot decide
    decide(client, automated, request_id, action='reject', note='no', expected=422)            # rejection needs a reason
    decide(client, automated, request_id, action='reject', note='Set a daily value limit first')
    rejected = client.get('/api/v1/auto-sourcing/policy', headers=automated['owner']).json()
    assert rejected['status'] == 'rejected' and rejected['approval_note'] == 'Set a daily value limit first'
    resubmitted = submit(client, automated)
    decide(client, automated, resubmitted['approval_request_id'])                               # approval comment optional
    approved = client.get('/api/v1/auto-sourcing/policy', headers=automated['owner']).json()
    assert approved['status'] == 'approved' and approved['approved_by'] == automated['accounts']['owner'].full_name


def test_pending_policy_can_be_withdrawn_back_to_draft(client, automated):
    policy = submit(client, automated)
    response = client.post('/api/v1/auto-sourcing/policy/withdraw', headers=automated['manager'], json=cmd(version=policy['version']))
    assert response.status_code == 200, response.text
    assert response.json()['status'] == 'draft'
    detail = client.get('/api/v1/approvals/requests/' + policy['approval_request_id'], headers=automated['owner']).json()
    assert detail['status'] == 'superseded' and detail['actions'] == []


def test_storefront_shortfall_becomes_a_policy_approved_public_auction(client, automated, db):
    approve_policy(client, automated)
    cart(client, automated, quantity='10'); order, _ = checkout(client, automated)
    so_row = db.get(so.SalesOrder, uuid.UUID(order['id']))
    assert so_row.source == 'ecommerce' and so_row.fulfilment['requires_acknowledgement']
    now = utcnow()
    result = auto.sweep_company(db, automated['company'], now); db.commit()
    assert result == {'ran': True, 'launched': 1}

    batch = db.scalar(select(m.Batch).where(m.Batch.company_id == automated['company']))
    assert batch.status == 'scheduled' and batch.requisition_id and batch.auction_id
    pr = db.get(pm.Document, batch.requisition_id)
    assert pr.status == 'approved' and pr.reviewed_by == automated['accounts']['owner'].id and pr.created_by == automated['accounts']['manager'].id
    auction = db.get(am.Auction, batch.auction_id)
    assert auction.status == 'scheduled' and auction.approved_by == automated['accounts']['owner'].id
    assert auction.config['auto_sourcing']['reduction_basis'] == 'market_lowest_lot_bid'
    opens = datetime.fromisoformat(auction.config['opens_at'])
    assert timedelta(minutes=9) < opens - now <= timedelta(minutes=10, seconds=1)

    line = db.scalar(select(so.OrderLine).where(so.OrderLine.order_id == so_row.id))
    sourced = db.scalar(select(m.Line).where(m.Line.order_line_id == line.id))
    assert sourced.start_unit_price == auto.start_unit_price(auto.customer_base_price(line), 70)
    assert D(auction.config['lots'][0]['starting_price']) == auto.lot_start(sourced.base_quantity, sourced.start_unit_price)

    invited = list(db.scalars(select(am.Participant).where(am.Participant.auction_id == auction.id)))
    assert {p.supplier_id for p in invited} == {uuid.UUID(automated['supplier_id'])}            # local supplier first
    assert all(p.qualification == 'qualified' for p in invited)
    auto.sweep_company(db, automated['company'], now + timedelta(minutes=6)); db.commit()
    invited = list(db.scalars(select(am.Participant).where(am.Participant.auction_id == auction.id)))
    assert {p.supplier_id for p in invited} == {uuid.UUID(automated['supplier_id']), uuid.UUID(automated['supplier2_id'])}

    assert auto.sweep_company(db, automated['company'], now + timedelta(minutes=7))['launched'] == 0   # never sourced twice
    assert db.scalar(select(m.Line.id).where(m.Line.order_line_id == line.id)) == sourced.id

    board = client.get('/api/v1/public/auction-board/' + automated['slug'])
    assert board.status_code == 200, board.text
    listing = board.json()['items'][0]
    assert listing['code'] == auction.code and listing['delivery_area'] == 'Bengaluru, Karnataka'
    assert listing['lots'][0]['current_lowest'] is None
    text = board.text
    assert automated['customer'].name not in text and order['code'] not in text and pr.code not in text


def test_round_without_bids_is_rescheduled_then_escalated(client, automated, db, monkeypatch):
    approve_policy(client, automated)
    cart(client, automated, quantity='10'); checkout(client, automated)
    now = utcnow()
    auto.sweep_company(db, automated['company'], now); db.commit()
    batch = db.scalar(select(m.Batch).where(m.Batch.company_id == automated['company']))
    auction = db.get(am.Auction, batch.auction_id)
    after = datetime.fromisoformat(auction.config['closes_at']) + timedelta(minutes=15)
    monkeypatch.setattr(live, 'clock', lambda db: after)
    monkeypatch.setattr(auto, 'utcnow', lambda: after)
    live.advance(db, auction); live.advance(db, auction); db.commit()
    assert auction.status == 'closed'
    policy = db.get(m.Policy, uuid.UUID(automated['policy']['id']))
    auto.follow_up(db, policy, batch, *auto._actors(db, policy)[:2], after); db.commit()
    assert batch.reschedules == 1 and batch.status == 'scheduled'
    assert auction.revision == 2 and auction.status == 'scheduled'
    assert datetime.fromisoformat(auction.config['opens_at']) == after + timedelta(minutes=60)
    batch.reschedules = 3; db.commit()
    later = datetime.fromisoformat(auction.config['closes_at']) + timedelta(minutes=15)
    monkeypatch.setattr(live, 'clock', lambda db: later)
    live.advance(db, auction); live.advance(db, auction); db.commit()
    auto.follow_up(db, policy, batch, *auto._actors(db, policy)[:2], later); db.commit()
    assert batch.status == 'escalated' and 'no valid bids' in batch.detail['escalation']


def test_nothing_runs_without_an_approved_enabled_policy(client, automated, db):
    cart(client, automated, quantity='10'); checkout(client, automated)
    assert auto.sweep_company(db, automated['company']) == {'ran': False}
    assert db.scalar(select(m.Batch.id).where(m.Batch.company_id == automated['company'])) is None


def test_board_link_serves_staff_and_supplier_logins(client, automated):
    for actor in ('owner', 'vendor'):
        response = client.get('/api/v1/auto-sourcing/board-link', headers=automated[actor])
        assert response.status_code == 200, response.text
        assert response.json() == {'slug': automated['slug'], 'path': '/auction-board/' + automated['slug']}
    assert client.get('/api/v1/auto-sourcing/board-link').status_code == 401


def test_minimum_values_hold_demand_until_the_auction_is_worth_running(client, automated, db):
    approve_policy(client, automated)
    policy = db.get(m.Policy, uuid.UUID(automated['policy']['id']))
    policy.settings = {**policy.settings, 'min_item_value': '100000000', 'min_auction_value': None}; db.commit()
    cart(client, automated, quantity='10'); checkout(client, automated)
    assert auto.sweep_company(db, automated['company'])['launched'] == 0; db.commit()
    batch = db.scalar(select(m.Batch).where(m.Batch.company_id == automated['company']))
    assert batch.status == 'sourcing' and 'minimum per item' in batch.detail['waiting']
    one_order = auto.item_values(list(db.scalars(select(m.Line).where(m.Line.batch_id == batch.id))))
    value = next(iter(one_order.values()))

    # Item now qualifies, but the auction minimum needs more than one order's worth.
    policy.settings = {**policy.settings, 'min_item_value': str(value), 'min_auction_value': str(value * D('1.5'))}; db.commit()
    assert auto.sweep_company(db, automated['company'])['launched'] == 0; db.commit()
    db.refresh(batch)
    assert batch.status == 'sourcing' and 'minimum per auction' in batch.detail['waiting'] and batch.total_start == value
    listed = client.get('/api/v1/auto-sourcing/batches', headers=automated['manager']).json()['items'][0]
    assert listed['waiting'] == batch.detail['waiting']

    current = client.get('/api/v1/portal/cart', headers=automated['buyer']).json()
    cart(client, automated, quantity='10', version=current['version']); checkout(client, automated)   # more demand in the same category
    assert auto.sweep_company(db, automated['company'])['launched'] == 1; db.commit()
    db.refresh(batch)
    assert batch.status == 'scheduled' and batch.auction_id and 'waiting' not in batch.detail
    assert db.scalar(select(func.count(m.Line.id)).where(m.Line.batch_id == batch.id)) == 2


def test_minimum_per_auction_cannot_exceed_the_maximum(client, automated):
    settings = {**automated['policy']['settings'], 'min_auction_value': 5000, 'max_auction_value': 1000}
    response = client.put('/api/v1/auto-sourcing/policy', headers=automated['manager'],
        json=cmd(version=automated['policy']['version'], buyer_id=str(automated['accounts']['manager'].id), enabled=True, settings=settings))
    assert response.status_code == 422 and 'cannot exceed' in response.text
