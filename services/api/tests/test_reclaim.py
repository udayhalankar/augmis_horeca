import re
import uuid
import pytest
from sqlalchemy import select
from app.api.dependencies import current_user
from app.db.models import AuditEvent, User
from app.main import app
from app.seed import seed_roles
from app.reclaim.service import CITIES, PLACES
from test_foundation import header, sign_in

ADMIN = '/api/v1/reclaim/admin'


def close_reclaim_everywhere(db):
    """Browser tests share the test database; inside this rolled-back test no other company has RECLAIM open."""
    from sqlalchemy import update
    from app.reclaim.models import Settings
    db.execute(update(Settings).values(is_open=False)); db.flush()


def attach(db, user, kind, status='approved'):
    """An account for a test user; kind 'provider' gives an approved provider application."""
    """An already-registered business for a test user."""
    from app.db.models import utcnow
    from app.reclaim import models as m
    from app.reclaim.service import ensure_setup
    ensure_setup(db, user.company_id)
    city = db.scalar(select(m.City).where(m.City.company_id == user.company_id).order_by(m.City.name))
    account = m.Account(company_id=user.company_id, code=f'T-{uuid.uuid4().hex[:8]}', holder='business', status='active', provider_status=status if kind == 'provider' else 'none', legal_name=f'{user.full_name} Pvt Ltd',
                        gstin='27AAPFU0939F1ZV', contact_name=user.full_name, phone='9820012345', email=user.email, address='12 Market Road, Fort', pincode='400001',
                        city_id=city.id, terms_version='test', terms_accepted_at=utcnow(), version=1)
    db.add(account); db.flush()
    db.add(m.Member(company_id=user.company_id, account_id=account.id, user_id=user.id, email=user.email, full_name=user.full_name, role='owner', status='active')); db.commit()
    return account
OPEN_TO_PORTAL = ('/api/v1/auth/', '/api/v1/reclaim/portal/')


@pytest.fixture
def reclaim(client, accounts, db):
    roles = seed_roles(db); owner = accounts['owner']; out = {'owner': header(sign_in(client, accounts))}
    close_reclaim_everywhere(db)
    for key, codes in {'manager': ['reclaim_manager'], 'reviewer': ['reclaim_reviewer'], 'requester': ['reclaim_requester'], 'provider': ['reclaim_provider'],
                       'mixed': ['reclaim_provider', 'owner']}.items():
        user = User(company_id=owner.company_id, email=f'{key}@reclaim.example.com', full_name=f'{key.title()} Person', password_hash=owner.password_hash, roles=[roles[r] for r in codes])
        db.add(user); db.commit(); accounts[key] = user; out[key] = header(sign_in(client, accounts, key))
        if 'reclaim_manager' not in codes and 'reclaim_reviewer' not in codes: attach(db, user, codes[0].removeprefix('reclaim_'))
    out['field'] = header(sign_in(client, accounts, 'field'))
    return out


def protected_addresses():
    """Every signed-in API address in the application, taken from the published API description so future modules are included."""
    return [(method.upper(), path) for path, item in app.openapi()['paths'].items() for method, op in item.items()
            if op.get('security') and not path.startswith(OPEN_TO_PORTAL)]


def test_portal_users_are_refused_on_every_horeca_address(client, reclaim):
    addresses = protected_addresses()
    assert len(addresses) > 300, f'only {len(addresses)} protected addresses found'
    leaks = []
    for who in ('requester', 'provider', 'mixed'):   # 'mixed' also holds the Owner role: the fence still applies
        for method, path in addresses:
            url = re.sub(r'\{[^}]+\}', '00000000-0000-0000-0000-000000000000', path)
            r = client.request(method, url, headers=reclaim[who], json={} if method in ('POST', 'PUT', 'PATCH') else None)
            if r.status_code != 403 or r.json()['error']['code'] != 'reclaim_portal_only': leaks.append((who, method, path, r.status_code))
    assert not leaks, (len(leaks), leaks[:10])


def test_every_sign_in_check_uses_the_fenced_function():
    """Nothing in the application reads an access token except current_user, so the fence cannot be bypassed."""
    from pathlib import Path
    root = Path(current_user.__code__.co_filename).parents[1]
    users = [p.relative_to(root).as_posix() for p in root.rglob('*.py') if 'decode_access(' in p.read_text(encoding='utf-8')]
    assert sorted(users) == ['api/dependencies.py', 'core/security.py']


def test_horeca_staff_cannot_open_reclaim_and_reclaim_staff_cannot_open_horeca(client, reclaim):
    for path in (f'{ADMIN}/setup', '/api/v1/reclaim/portal/me'): assert client.get(path, headers=reclaim['field']).status_code == 403
    assert client.get('/api/v1/reclaim/portal/me', headers=reclaim['owner']).status_code == 403   # staff are not portal users
    for path in ('masters/products', 'sales/orders', 'finance/documents', 'wms/balances', 'crm/prospects', 'admin/users', 'competitor-watch/sites', 'supplier-finder/leads'):
        assert client.get(f'/api/v1/{path}', headers=reclaim['manager']).status_code == 403, path
    assert client.get('/api/v1/insights/overview', headers=reclaim['manager']).json() == {}


def test_setup_starts_closed_with_pilot_defaults_and_every_indian_city_and_town(client, reclaim):
    from app.reclaim.service import india_places
    data = client.get(f'{ADMIN}/setup', headers=reclaim['manager']).json()
    assert data['settings']['is_open'] is False and data['settings']['commission_percent'] == '10.00' and data['settings']['provider_response_hours'] == 24
    assert {s['code'] for s in data['services'] if s['is_active']} == {'errands-inspections', 'payment-follow-up'}
    built_in = list(india_places())
    assert len(CITIES) + len(PLACES) < len(data['cities']) <= len(CITIES) + len(PLACES) + len(built_in) and len(built_in) > 7000
    suggested = {s['code']: s for s in data['services'] if not s['is_active']}
    assert {'temple-abhishek', 'shraddh', 'asthi-visarjan', 'elder-visit'} <= set(suggested) and suggested['shraddh']['model'] == 'subscription' and suggested['shraddh']['category'] == 'ancestral'
    named = {}
    for x in data['cities']: named.setdefault(x['name'], []).append(x)
    one = lambda name, state='Maharashtra': next(x for x in named[name] if x['state'] == state)
    assert one('Bengaluru', 'Karnataka')['aliases'] == ['Bangalore'] and one('Ahilyanagar')['aliases'] == ['Ahmednagar']   # our own entries keep their names
    assert one('Bengaluru', 'Karnataka')['geonames_id'] and len(named['Bengaluru']) == 1                                    # matched, not added twice
    assert one('Vengurla')['kind'] == 'town' and one('Vengurla')['district'] == 'Sindhudurg' and one('Redi')['parent'] == 'Vengurla' and 'Redi Ganpati' in one('Redi')['aliases']
    assert one('Panaji', 'Goa')['district'] == 'North Goa' and 'Panjim' in one('Panaji', 'Goa')['aliases'] and one('Leh', 'Ladakh')['kind'] == 'town'
    assert {x['state'] for x in data['cities']} >= {'Goa', 'Telangana', 'Ladakh', 'Tamil Nadu', 'Kerala', 'Assam', 'Andaman and Nicobar'}
    assert len(client.get(f'{ADMIN}/setup', headers=reclaim['manager']).json()['cities']) == len(data['cities'])   # opening again adds nothing


def test_settings_services_and_cities_are_controlled_and_audited(client, reclaim, db, accounts):
    data = client.get(f'{ADMIN}/setup', headers=reclaim['manager']).json()
    body = {**data['settings'], 'commission_percent': '12.5', 'is_open': True}
    assert client.put(f'{ADMIN}/settings', headers=reclaim['reviewer'], json=body).status_code == 403
    assert client.put(f'{ADMIN}/settings', headers=reclaim['manager'], json={**body, 'reminder_days': [3, 9]}).status_code == 422
    saved = client.put(f'{ADMIN}/settings', headers=reclaim['manager'], json=body)
    assert saved.status_code == 200 and saved.json()['commission_percent'] == '12.50'
    assert client.put(f'{ADMIN}/settings', headers=reclaim['manager'], json=body).status_code == 409   # an older copy cannot overwrite
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == 'reclaim.settings.updated', AuditEvent.actor_id == accounts['manager'].id))
    assert event.before_data['commission_percent'] == '10.00' and event.after_data['commission_percent'] == '12.50' and event.actor_id == accounts['manager'].id
    first, second = [x for x in data['services'] if x['is_active']]
    edit = lambda s, **kw: client.put(f"{ADMIN}/services/{s['id']}", headers=reclaim['manager'], json={**{k: s[k] for k in ('name', 'description', 'rules', 'version')}, 'is_active': True, **kw})
    assert edit(first, rules=[' ']).status_code == 422
    assert edit(first, is_active=False).json()['is_active'] is False
    assert edit(second, is_active=False).json()['error']['code'] == 'reclaim_not_ready'   # an open RECLAIM always offers something
    assert client.post(f'{ADMIN}/cities', headers=reclaim['manager'], json={'name': 'Solapur', 'state': 'Maharashtra', 'latitude': '17.65990', 'longitude': '75.90640'}).json()['error']['code'] == 'city_exists'
    city = {'name': 'Sateli Bhedshi', 'state': 'Maharashtra', 'latitude': '15.74000', 'longitude': '73.98000'}
    assert client.post(f'{ADMIN}/cities', headers=reclaim['manager'], json=city).status_code == 200
    assert client.post(f'{ADMIN}/cities', headers=reclaim['manager'], json={**city, 'name': 'bangalore', 'state': 'Karnataka'}).json()['error']['code'] == 'city_exists'
    me = client.get('/api/v1/reclaim/portal/me', headers=reclaim['requester']).json()
    assert me['account']['provider_status'] == 'none' and me['can_request'] and not me['can_offer'] and me['is_open'] and len(me['services']) == 1 and 'cities' not in me
    assert 'commission_percent' not in str(me) and '10.00' not in str(me)
    places = client.get('/api/v1/reclaim/portal/places', headers=reclaim['requester']).json()   # compact: [id, name, kind, district, state index, parent, aliases]
    added = [p for p in places['places'] if p[1] == 'Sateli Bhedshi' and places['states'][p[4]] == 'Maharashtra']
    assert len(added) == 1 and len(places['places']) > 7000 and 'GeoNames' in places['source']


def test_companies_do_not_share_reclaim_setup(client, reclaim, accounts, db):
    city = client.get(f'{ADMIN}/setup', headers=reclaim['owner']).json()['cities'][0]
    key, other = next((k, u) for k, u in accounts.items() if isinstance(u, User) and u.company_id != accounts['owner'].company_id)
    other.roles = [seed_roles(db)['owner']]; db.commit()
    body = {k: city[k] for k in ('name', 'state', 'aliases', 'latitude', 'longitude', 'is_active', 'version')}
    assert client.put(f"{ADMIN}/cities/{city['id']}", headers=header(sign_in(client, accounts, key)), json=body).status_code == 404


def test_portal_roles_cannot_be_given_from_user_administration(client, reclaim, db):
    role = seed_roles(db)['reclaim_provider']
    r = client.post('/api/v1/admin/users', headers=reclaim['owner'], json={'email': 'x@example.com', 'full_name': 'X Y', 'password': 'A-long-test-password!42', 'is_active': True, 'role_ids': [str(role.id)]})
    assert r.status_code == 403 and r.json()['error']['code'] == 'permission_escalation'
