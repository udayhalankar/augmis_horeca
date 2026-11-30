import uuid
from datetime import timedelta
from decimal import Decimal as D
from sqlalchemy import select
from app.auto_sourcing import models as am
from app.db.models import utcnow
from app.marketplace import models as m
from app.masters import models as master
from app.work import models as wm
from test_auto_sourcing import automated, approve_policy  # noqa: F401  (fixtures)
from test_auction_live import room  # noqa: F401
from test_auction_participants import published  # noqa: F401
from test_auctions import auction_data  # noqa: F401
from test_commerce import shop  # noqa: F401
from test_procurement import procurement  # noqa: F401
from test_sales import sales, cmd  # noqa: F401
from test_wms import inventory  # noqa: F401

P = '/api/v1/portal/marketplace'


def enable(client, data, db, **extra):
    policy = db.get(am.Policy, uuid.UUID(data['policy']['id']))
    policy.settings = {**policy.settings, 'marketplace_enabled': True, **extra}; db.commit()
    approve_policy(client, data)
    sub = master.ProductCategory(company_id=data['company'], code='AUTO-CUPS', name='Cups', parent_id=data['category'].id)
    db.add(sub); db.flush()
    leaf = master.ProductCategory(company_id=data['company'], code='AUTO-CUPS-HOT', name='Hot cups', parent_id=sub.id)
    db.add(leaf); db.commit()
    return sub, leaf


def custom(data, leaf, **changes):
    options = data['_options']
    body = {'category_id': str(leaf.id), 'custom': {'name': 'Kraft hot cup with logo', 'length': '90', 'width': '90', 'height': '110', 'dimension_unit': 'mm',
        'material': 'Double-wall kraft paper', 'specifications': 'Food-grade double-wall kraft cup, 2-colour logo print, PE lined.'},
        'quantity': '5000', 'uom_id': options['uoms'][0]['id'], 'address_id': 'billing', 'required_on': (utcnow() + timedelta(days=10)).date().isoformat(),
        'budget': '60000', 'duration_minutes': 60}
    body.update(changes)
    return cmd(**body)


def test_customer_creates_pays_and_publishes_a_custom_auction(client, automated, db):
    sub, leaf = enable(client, automated, db)
    options = client.get(P + '/options', headers=automated['buyer']).json()
    assert options['enabled'] and D(options['fee']) == 2000 and D(options['fee_gst']) == D('305.08')
    names = {c['name']: c for c in options['categories']}
    assert names['Hot cups']['parent_id'] == str(sub.id) and names['Cups']['parent_id'] == str(automated['category'].id)
    automated['_options'] = options

    too_broad = client.post(P + '/requests', headers=automated['buyer'], json=custom(automated, sub))
    assert too_broad.status_code == 422 and 'most specific' in too_broad.text
    created = client.post(P + '/requests', headers=automated['buyer'], json=custom(automated, leaf))
    assert created.status_code == 200, created.text
    row = created.json()
    assert row['status'] == 'awaiting_fee' and row['fee']['status'] == 'created' and row['category_path'][-2:] == ['Cups', 'Hot cups']
    assert D(row['starting_price']) == 60000 and D(row['step']) == 1800 and D(row['floor']) == 30000

    board = client.get('/api/v1/auto-sourcing/board-link', headers=automated['manager']).json()
    listing = client.get('/api/v1/public' + '/auction-board/' + board['slug']).json()['items']
    assert not [i for i in listing if i['code'] == row['code']]                  # unpaid: not public

    paid = client.post(P + f"/requests/{row['id']}/pay", headers=automated['buyer'], json=cmd(version=row['version']))
    assert paid.status_code == 200, paid.text
    row = paid.json()
    assert row['status'] == 'published' and row['fee']['status'] == 'paid' and row['phase'] == 'upcoming' and row['notified_suppliers'] >= 1

    listing = next(i for i in client.get('/api/v1/public/auction-board/' + board['slug']).json()['items'] if i['code'] == row['code'])
    assert listing['source'] == 'customer' and listing['delivery_area'] and listing['lots'][0]['starting_price'] == '60000.00'
    assert automated['customer'].name not in str(listing)
    supplier_notices = db.scalars(select(wm.Notification).where(wm.Notification.event_key.like(f"marketplace:{row['id']}:%")))
    assert any(True for _ in supplier_notices)

    staff = client.get('/api/v1/marketplace/requests', headers=automated['manager']).json()['items']
    assert staff[0]['code'] == row['code'] and staff[0]['customer'] == automated['customer'].name


def test_customer_can_change_step_and_floor_within_limits_and_cancel_unpaid(client, automated, db):
    _, leaf = enable(client, automated, db)
    automated['_options'] = client.get(P + '/options', headers=automated['buyer']).json()
    bad = client.post(P + '/requests', headers=automated['buyer'], json=custom(automated, leaf, floor_percent='5'))
    assert bad.status_code == 422
    row = client.post(P + '/requests', headers=automated['buyer'], json=custom(automated, leaf, step_percent='5', floor_percent='60')).json()
    assert D(row['step']) == 3000 and D(row['floor']) == 36000
    cancelled = client.post(P + f"/requests/{row['id']}/cancel", headers=automated['buyer'], json=cmd(version=row['version'])).json()
    assert cancelled['status'] == 'cancelled' and cancelled['fee']['status'] == 'cancelled'


def test_closed_when_marketplace_is_disabled(client, automated, db):
    approve_policy(client, automated)
    assert client.get(P + '/options', headers=automated['buyer']).json()['enabled'] is False
    leaf = automated['category']
    response = client.post(P + '/requests', headers=automated['buyer'], json=cmd(category_id=str(leaf.id), quantity='1', required_on='2030-01-01', budget='5000', duration_minutes=60))
    assert response.status_code == 409 and 'not open' in response.text
