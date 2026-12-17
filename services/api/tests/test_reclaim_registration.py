"""RECLAIM accounts: people and businesses register and can ask for services at once; offering services needs an approved application."""
import io
import itertools
from datetime import timedelta
import pytest
from PIL import Image
from sqlalchemy import select, update
from app.db.models import User, utcnow
from app.reclaim.service import CITIES, PLACES
from app.reclaim import models as m
from app.supplier_finder.facts import gstin_check_digit
from test_foundation import header, sign_in
from test_reclaim import close_reclaim_everywhere

API = '/api/v1/reclaim'
PASSWORD = 'A-long-test-password!42'


def gstin(n):
    first = f'27ABCDE{n:04d}F1Z'
    return first + gstin_check_digit(first)


def image(fmt='JPEG'):
    out = io.BytesIO(); Image.new('RGB', (12, 12), 'white').save(out, fmt); return out.getvalue()


PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'


@pytest.fixture
def rc(client, accounts, db):
    """RECLAIM open in the test company, with a manager, a reviewer and a finance person."""
    from app.seed import seed_roles
    roles = seed_roles(db); close_reclaim_everywhere(db); owner = accounts['owner']
    for key, code in (('manager', 'reclaim_manager'), ('reviewer', 'reclaim_reviewer'), ('finance', 'reclaim_finance')):
        accounts[key] = User(company_id=owner.company_id, email=f'{key}@reclaim.example.com', full_name=key.title(), password_hash=owner.password_hash, roles=[roles[code]])
        db.add(accounts[key])
    db.commit()
    h = {k: header(sign_in(client, accounts, k)) for k in ('owner', 'manager', 'reviewer', 'finance', 'field')}
    setup = client.get(f'{API}/admin/setup', headers=h['manager']).json()
    r = client.put(f'{API}/admin/settings', headers=h['manager'], json={**setup['settings'], 'is_open': True}); assert r.status_code == 200, r.text
    services = {s['code']: s for s in setup['services']}
    return {'h': h, 'services': [services['payment-follow-up']['id'], services['errands-inspections']['id']], 'all': services,
            'cities': {x['name']: x['id'] for x in sorted(setup['cities'], key=lambda x: x['state'] == 'Maharashtra')}}   # names repeat across states: Maharashtra's win


def form(rc, holder='individual', n=1, **kw):
    body = {'holder': holder, 'email': f'{holder}{n}@people.example.in', 'password': PASSWORD, 'accept_terms': True, 'legal_name': f'Person {n} Kulkarni',
            'phone': '+91 98200 12345', 'address': '12 Market Road, Fort, Mumbai', 'pincode': '400001', 'city_id': rc['cities']['Mumbai']}
    if holder == 'business': body.update(legal_name=f'Business {n} Pvt Ltd', trade_name=f'Biz {n}', gstin=gstin(n), contact_name=f'Contact {n}')
    return {**body, **kw}


DEFAULT_PHONE, NUMBERS, PLACE = '+91 98200 12345', itertools.count(10000), {'lat': 18.938771, 'lng': 72.835335, 'accuracy': 25}


def phone_token(client, phone):
    """Verify a mobile number with the code the simulated SMS returns outside production."""
    r = client.post(f'{API}/public/phone/start', json={'phone': phone})
    if r.status_code != 200: return None
    return client.post(f'{API}/public/phone/verify', json={'phone': phone, 'code': r.json()['test_code']}).json().get('phone_token')


def post_register(client, body):
    """Register as the app does: verify the number first. The first registration in a test gets the default number; later ones their own."""
    phone = body.get('phone') or DEFAULT_PHONE; token = phone_token(client, phone)
    if phone == DEFAULT_PHONE and not token:   # the default number is taken in this test: use a fresh one
        phone = f'+91 98201 {next(NUMBERS)}'; token = phone_token(client, phone)
    return client.post(f'{API}/public/register', json={'location': PLACE, **body, 'phone': phone, 'phone_token': token or 'x' * 24})


def login(client, email, password=PASSWORD):
    r = client.post('/api/v1/auth/login', json={'email': email, 'password': password, 'client_name': 'RECLAIM test'})
    return r, (header(r.json()) if r.status_code == 200 else None)


def register(client, rc, photo=True, **kw):
    """A new account, signed in; with its live photo taken unless photo=False."""
    body = form(rc, **kw); r = post_register(client, body)
    assert r.status_code == 200, r.text
    h = login(client, body['email'])[1]
    if photo: assert upload(client, h, 'selfie').status_code == 200
    return body, h


def upload(client, h, kind, content=None, name='doc.png'):
    return client.post(f'{API}/portal/documents?kind={kind}', headers=h, files={'file': (name, content if content is not None else image(), 'application/octet-stream')})


def apply_as_provider(client, rc, h, pan='ABCPK1234L', services=None, cities=('Mumbai', 'Pune'), qualification='', documents=('pan', 'id_proof')):
    for kind in documents: assert upload(client, h, kind).status_code == 200
    me = client.get(f'{API}/portal/business', headers=h).json()
    return client.put(f'{API}/portal/provider', headers=h, json={'pan': pan, 'service_ids': rc['services'][1:] if services is None else services, 'city_ids': [rc['cities'][c] for c in cities],
                                                                 'experience': 'Ten years of document pickup and site inspections.', 'qualification': qualification, 'version': me['version']})


def decide(client, rc, ident, action, **kw):
    a = client.get(f'{API}/admin/accounts/{ident}', headers=rc['h']['reviewer']).json()
    return client.post(f'{API}/admin/accounts/{ident}/decision', headers=rc['h']['reviewer'], json={'action': action, 'version': a['version'], **kw})


def approved_provider(client, rc, n=1, **kw):
    body, h = register(client, rc, n=n, email=f'provider{n}@people.example.in')
    assert apply_as_provider(client, rc, h, **kw).status_code == 200
    ident = client.get(f'{API}/portal/business', headers=h).json()['id']
    assert decide(client, rc, ident, 'approve').json()['provider_status'] == 'approved'
    return body, h, ident


def test_registration_is_closed_until_reclaim_opens(client, accounts, db):
    close_reclaim_everywhere(db)
    assert client.get(f'{API}/public/options').json()['error']['code'] == 'reclaim_closed'
    assert client.post(f'{API}/public/register', json={}).status_code == 422


def test_people_and_businesses_register_and_can_ask_at_once(client, rc):
    options = client.get(f'{API}/public/options').json()
    assert len(options['services']) == 2 and options['categories']['ancestral'] == 'Pitru Seva (Ancestral Rites)'
    places = client.get(f'{API}/public/places').json()
    assert len(places['places']) >= len(CITIES) + len(PLACES) and 'Maharashtra' in places['states']
    bad = lambda **kw: post_register(client, form(rc, **kw))
    assert bad(phone='12345').status_code == 422 and bad(pincode='0123').status_code == 422
    assert bad(holder='business', gstin='').status_code == 422                                  # a business needs its GSTIN
    assert bad(holder='business', gstin='27ABCDE0001F1ZA').status_code == 422                   # wrong check digit
    assert bad(accept_terms=False).json()['error']['code'] == 'terms_required'
    assert bad(password='short').json()['error']['code'] == 'password_policy'
    assert bad(email='owner@example.com').json()['error']['code'] == 'email_in_use'
    assert bad(city_id='00000000-0000-0000-0000-000000000000').json()['error']['code'] == 'city_not_served'
    body, h = register(client, rc)                                                               # a person, no GSTIN
    me = client.get(f'{API}/portal/me', headers=h).json()
    assert me['account']['holder'] == 'individual' and me['account']['status'] == 'active' and me['account']['provider_status'] == 'none'
    assert me['can_request'] and not me['can_offer'] and me['can_apply'] and 'commission_percent' not in str(me)
    business, hb = register(client, rc, holder='business')
    assert client.get(f'{API}/portal/business', headers=hb).json()['gstin'] == gstin(1)
    assert bad(holder='business', n=1, email='second@people.example.in').json()['error']['code'] == 'gstin_registered'
    for path in ('portal/work', 'portal/team'): assert client.get(f'{API}/{path}', headers=h).json()['error']['code'] == 'provider_not_approved'


def test_offering_services_needs_pan_documents_and_staff_approval(client, rc, db):
    body, h = register(client, rc)
    me = client.get(f'{API}/portal/business', headers=h).json()
    send = lambda **kw: client.put(f'{API}/portal/provider', headers=h, json={'pan': 'ABCPK1234L', 'service_ids': rc['services'][1:], 'city_ids': [rc['cities']['Mumbai']],
                                                                             'experience': 'Ten years of document pickup and site inspections.', 'version': me['version'], **kw})
    assert send(pan='12345').status_code == 422
    assert send(pan='ABCFK1234L').json()['error']['code'] == 'pan_not_personal'               # a firm's PAN for a person
    assert send().json()['error']['code'] == 'documents_missing'
    assert upload(client, h, 'pan', b'not an image', 'x.txt').json()['error']['code'] == 'document_type'
    for fmt in ('PNG', 'GIF', 'WEBP', 'BMP'): assert upload(client, h, 'other', image(fmt), f'x.{fmt.lower()}').status_code == 200, fmt
    for d in client.get(f'{API}/portal/business', headers=h).json()['documents']:
        if d['kind'] == 'other': assert client.delete(f"{API}/portal/documents/{d['id']}", headers=h).status_code == 200
    assert upload(client, h, 'pan', PDF, 'pan.pdf').json()['content_type'] == 'application/pdf'
    assert send().json()['error']['code'] == 'documents_missing'                                # a person also needs photo ID
    assert upload(client, h, 'id_proof').status_code == 200
    sent = send(); assert sent.status_code == 200 and sent.json()['provider_status'] == 'pending' and sent.json()['pan_last4'] == '234L'
    row = db.scalar(select(m.Account).where(m.Account.email == body['email']))
    assert b'ABCPK1234L' not in row.pan_encrypted and 'ABCPK1234L' not in str(sent.json())     # kept encrypted, shown only as the last four
    assert upload(client, h, 'other').json()['error']['code'] == 'application_locked'
    assert client.get(f'{API}/portal/work', headers=h).json()['error']['code'] == 'provider_not_approved'
    ident = sent.json()['id']
    detail = client.get(f'{API}/admin/accounts/{ident}', headers=rc['h']['reviewer']).json()
    assert [d['kind'] for d in detail['documents']] == ['selfie', 'pan', 'id_proof'] and detail['documents_missing'] is None and detail['has_selfie']
    assert client.get(f"{API}/admin/accounts/{ident}/documents/{detail['documents'][1]['id']}", headers=rc['h']['reviewer']).content == PDF
    assert client.get(f'{API}/admin/accounts/{ident}/pan', headers=rc['h']['reviewer']).json()['pan'] == 'ABCPK1234L'
    assert client.get(f'{API}/admin/accounts/{ident}/pan', headers=rc['h']['field']).status_code == 403
    assert decide(client, rc, ident, 'return', note='Please upload a clearer photo of your ID').json()['provider_status'] == 'returned'
    mine = client.get(f'{API}/portal/me', headers=h).json()
    assert mine['account']['review_note'] == 'Please upload a clearer photo of your ID' and mine['can_apply'] and mine['can_request']
    assert send(version=client.get(f'{API}/portal/business', headers=h).json()['version']).json()['provider_status'] == 'pending'
    after = decide(client, rc, ident, 'approve').json()
    assert after['provider_status'] == 'approved' and [x['action'] for x in after['history']][-1] == 'account.decision.approve'
    assert client.get(f'{API}/portal/work', headers=h).status_code == 200
    assert decide(client, rc, ident, 'suspend', note='Complaint under investigation').json()['status'] == 'suspended'
    for path in ('portal/work', 'portal/requests'): assert client.get(f'{API}/{path}', headers=h).json()['error']['code'] == 'account_suspended'
    assert decide(client, rc, ident, 'reinstate', note='Investigation closed, no fault').json()['status'] == 'active'
    assert decide(client, rc, ident, 'approve').json()['error']['code'] == 'invalid_status'


def test_priests_need_a_qualification(client, rc):
    body, h = register(client, rc)
    shraddh = rc['all']['shraddh']
    client.put(f"{API}/admin/services/{shraddh['id']}", headers=rc['h']['manager'], json={**{k: shraddh[k] for k in ('name', 'description', 'rules', 'category', 'model', 'version')}, 'is_active': True})
    r = apply_as_provider(client, rc, h, services=[shraddh['id']])
    assert r.json()['error']['code'] == 'documents_missing' and 'priest' in r.json()['error']['message']
    assert upload(client, h, 'qualification', PDF, 'certificate.pdf').status_code == 200
    me = client.get(f'{API}/portal/business', headers=h).json()
    send = lambda q: client.put(f'{API}/portal/provider', headers=h, json={'pan': 'ABCPK1234L', 'service_ids': [shraddh['id']], 'city_ids': [rc['cities']['Nashik']],
                                                                          'experience': 'Twelve years performing rites at Trimbakeshwar.', 'qualification': q, 'version': me['version']})
    assert send('').json()['error']['code'] == 'qualification_required'
    assert send('Trained at the Trimbakeshwar Veda Pathshala; serve families from Nashik.').json()['provider_status'] == 'pending'


def test_approved_providers_change_what_they_offer(client, rc):
    """Removing, adding cities and adding services in an approved group: at once. A new group: waits for staff."""
    body, h, ident = approved_provider(client, rc)                      # approved for business errands, in Mumbai and Pune
    errands, follow_up = rc['services'][1], rc['services'][0]
    shraddh = rc['all']['shraddh']
    client.put(f"{API}/admin/services/{shraddh['id']}", headers=rc['h']['manager'], json={**{k: shraddh[k] for k in ('name', 'description', 'rules', 'category', 'model', 'version')}, 'is_active': True})
    offer = lambda services, cities=('Mumbai',): client.put(f'{API}/portal/offer', headers=h, json={'service_ids': services, 'city_ids': [rc['cities'][c] for c in cities],
                                                                                                  'version': client.get(f'{API}/portal/business', headers=h).json()['version']})
    same_group = offer([errands, follow_up], ('Mumbai', 'Nashik')).json()
    assert same_group['services'] == ['Business errands and inspections', 'Business payment follow-up'] and same_group['work_cities'] == ['Mumbai', 'Nashik']
    assert offer([errands, shraddh['id']]).json()['error']['code'] == 'documents_missing'         # a priest's proof first
    assert upload(client, h, 'qualification', PDF, 'certificate.pdf').status_code == 200          # allowed while approved
    asked = offer([errands, shraddh['id']]).json()
    assert asked['services'] == ['Business errands and inspections'] and asked['requested_services'] == ['Shraddh']    # follow-up removed at once
    assert offer([shraddh['id']]).json()['error']['code'] == 'keep_one'
    queue = client.get(f'{API}/admin/accounts', headers=rc['h']['reviewer']).json()
    assert ident in [x['id'] for x in queue['items']]                                              # waits in "Applications to check"
    a = client.get(f'{API}/admin/accounts/{ident}', headers=rc['h']['reviewer']).json()
    path = f'{API}/admin/accounts/{ident}/requested-services'
    assert client.post(path, headers=rc['h']['reviewer'], json={'action': 'decline', 'note': 'no', 'version': a['version']}).status_code == 422
    done = client.post(path, headers=rc['h']['reviewer'], json={'action': 'approve', 'version': a['version']}).json()
    assert done['services'] == ['Business errands and inspections', 'Shraddh'] and done['requested_services'] == []
    assert upload(client, h, 'pan').json()['error']['code'] == 'application_locked'                 # approved PAN and ID cannot be swapped


def test_people_abroad_register_with_their_own_phone_and_address(client, rc):
    nri = form(rc, n=8, phone='+966 53 181 5726', country='SA', city_id=None, city_name='Riyadh', pincode='12211', address='Villa 4, King Fahd Road, Olaya')
    r = post_register(client, nri); assert r.status_code == 200, r.text
    h = login(client, nri['email'])[1]
    me = client.get(f'{API}/portal/business', headers=h).json()
    assert me['phone'] == '+966531815726' and me['country'] == 'SA' and me['city'] == 'Riyadh, SA' and me['city_id'] is None
    bad = lambda **kw: post_register(client, form(rc, n=9, **kw))
    assert bad(country='SA', city_id=None, city_name='', pincode='').status_code == 422                 # a city is needed
    assert bad(country='AE', city_id=None, city_name='Dubai', pincode='', holder='business').status_code == 422   # businesses register from India
    assert bad(phone='12345').status_code == 422
    assert upload(client, h, 'selfie').status_code == 200
    assert apply_as_provider(client, rc, h, documents=('pan', 'id_proof')).json()['error']['code'] == 'provider_in_india'


def test_a_live_photo_is_needed_and_iphone_photos_are_converted(client, rc):
    import pillow_heif
    body, h = register(client, rc, photo=False)
    assert client.get(f'{API}/portal/me', headers=h).json()['has_photo'] is False
    assert client.post(f'{API}/portal/requests', headers=h, json={}).status_code == 422                 # shape first
    from test_reclaim_cases import case_form
    assert client.post(f'{API}/portal/requests', headers=h, json=case_form(rc)).json()['error']['code'] == 'photo_required'
    assert upload(client, h, 'selfie', PDF, 'me.pdf').json()['error']['code'] == 'document_type'        # a photo, not a document
    pillow_heif.register_heif_opener(); out = io.BytesIO(); Image.new('RGB', (40, 30), 'orange').save(out, 'HEIF')
    heic = upload(client, h, 'selfie', out.getvalue(), 'IMG_0001.HEIC').json()
    assert heic['content_type'] == 'image/jpeg' and heic['filename'].endswith('.jpg')                    # converted, so every browser can show it
    again = upload(client, h, 'selfie').json()
    docs = client.get(f'{API}/portal/business', headers=h).json()['documents']
    assert [d['id'] for d in docs if d['kind'] == 'selfie'] == [again['id']]                            # a new photo replaces the old one
    assert client.post(f'{API}/portal/requests', headers=h, json=case_form(rc)).json()['status'] == 'open'


def test_offers_give_free_months_to_the_first_providers(client, rc):
    from datetime import date
    r = client.post(f'{API}/admin/offers', headers=rc['h']['manager'], json={'name': 'Launch: first 2 providers free for a year', 'free_months': 12, 'max_providers': 2,
                                                                              'starts_on': str(date.today())})
    assert r.status_code == 200 and r.json()['used'] == 0
    assert client.post(f'{API}/admin/offers', headers=rc['h']['reviewer'], json={'name': 'x', 'free_months': 1, 'starts_on': str(date.today())}).status_code == 403
    firsts = [approved_provider(client, rc, n=n, pan=f'ABCPK123{n}L') for n in (1, 2, 3)]
    detail = [client.get(f'{API}/admin/accounts/{ident}', headers=rc['h']['reviewer']).json() for _, _, ident in firsts]
    assert [d['subscriptions'][0]['amount'] if d['subscriptions'] else None for d in detail] == ['0.00', '0.00', None]   # only the first two
    assert detail[0]['subscriptions'][0]['reference'].startswith('Offer: Launch') and detail[0]['subscribed_until'] > str(date.today().replace(year=date.today().year + 1, day=1))[:7]
    offers = client.get(f'{API}/admin/setup', headers=rc['h']['manager']).json()['offers']
    assert offers[0]['used'] == 2
    paid = client.post(f"{API}/admin/accounts/{firsts[0][2]}/subscriptions", headers=rc['h']['finance'], json={'months': 1, 'reference': 'UPI 1'}).json()
    assert paid['subscriptions'][0]['starts_on'] > detail[0]['subscribed_until']                        # a payment starts after the free year


def test_subscriptions_are_recorded_by_finance(client, rc):
    body, h, ident = approved_provider(client, rc)
    path = f'{API}/admin/accounts/{ident}/subscriptions'
    assert client.post(path, headers=rc['h']['reviewer'], json={'months': 1, 'reference': 'UPI 123'}).status_code == 403
    first = client.post(path, headers=rc['h']['finance'], json={'months': 1, 'reference': 'UPI 4411'}).json()
    assert first['subscribed_until'] and first['subscriptions'][0]['amount'] == '500.00'
    second = client.post(path, headers=rc['h']['manager'], json={'months': 2, 'reference': 'UPI 4412'}).json()
    assert second['subscriptions'][0]['starts_on'] > first['subscribed_until'] and second['subscriptions'][0]['amount'] == '1000.00'   # extends, never overlaps
    assert client.get(f'{API}/portal/work', headers=h).json()['subscription']['until'] == first['subscribed_until']   # the period paid for today
    other, ho = register(client, rc, n=2)
    other_id = client.get(f'{API}/portal/business', headers=ho).json()['id']
    assert client.post(f'{API}/admin/accounts/{other_id}/subscriptions', headers=rc['h']['finance'], json={'months': 1, 'reference': 'UPI 1'}).json()['error']['code'] == 'provider_not_approved'


def test_provider_team_is_limited_to_five_and_removal_ends_access(client, rc, db):
    body, h, ident = approved_provider(client, rc)
    invite = lambda i: client.post(f'{API}/portal/team', headers=h, json={'email': f'crew{i}@people.example.in', 'full_name': f'Crew Member {i}'})
    links = [invite(i).json()['invite_path'] for i in range(5)]
    r = invite(6); assert r.status_code == 409 and r.json()['error']['code'] == 'team_full'
    token = links[0].rsplit('/', 1)[1]
    assert client.get(f'{API}/public/invitations/{token}').json()['email'] == 'crew0@people.example.in'
    assert client.post(f'{API}/public/invitations/{token}/accept', json={'full_name': 'Crew Zero', 'password': PASSWORD}).status_code == 200
    assert client.post(f'{API}/public/invitations/{token}/accept', json={'full_name': 'Crew Zero', 'password': PASSWORD}).json()['error']['code'] == 'invitation_invalid'
    _, crew = login(client, 'crew0@people.example.in')
    assert client.get(f'{API}/portal/work', headers=crew).status_code == 200
    assert client.get(f'{API}/portal/me', headers=crew).json()['account']['role'] == 'member'
    for path in ('portal/business', 'portal/team'): assert client.get(f'{API}/{path}', headers=crew).json()['error']['code'] == 'owner_only'
    assert client.get('/api/v1/masters/products', headers=crew).json()['error']['code'] == 'reclaim_portal_only'
    team = client.get(f'{API}/portal/team', headers=h).json(); assert team['used'] == 5
    joined = next(x for x in team['members'] if x['email'] == 'crew0@people.example.in')
    assert client.delete(f'{API}/portal/team/{joined["id"]}', headers=h).status_code == 200
    assert client.get(f'{API}/portal/work', headers=crew).status_code == 401 and login(client, 'crew0@people.example.in')[0].status_code == 401
    assert invite(7).status_code == 200
    db.execute(update(m.Member).where(m.Member.email == 'crew1@people.example.in').values(invite_expires_at=utcnow() - timedelta(minutes=1))); db.commit()
    assert client.get(f'{API}/public/invitations/{links[1].rsplit("/", 1)[1]}').status_code == 404
    assert invite(8).status_code == 200


def test_portal_accounts_stay_out_of_horeca_user_administration(client, rc, accounts):
    body, h = register(client, rc)
    role_ids = [str(r.id) for r in accounts['field'].roles]
    assert client.get('/api/v1/admin/users?q=people.example.in', headers=rc['h']['owner']).json()['items'] == []
    portal_user = client.get('/api/v1/auth/me', headers=h).json()
    r = client.put(f"/api/v1/admin/users/{portal_user['id']}", headers=rc['h']['owner'], json={'email': body['email'], 'full_name': 'Taken Over', 'is_active': True, 'role_ids': role_ids, 'version': 1})
    assert r.status_code == 409 and r.json()['error']['code'] == 'reclaim_account'
    assert client.get(f'{API}/admin/accounts', headers=h).json()['error']['code'] == 'reclaim_portal_only'


def test_one_company_runs_reclaim_and_companies_do_not_see_each_other(client, rc, accounts):
    body, h = register(client, rc)
    ident = client.get(f'{API}/portal/business', headers=h).json()['id']
    other = header(sign_in(client, accounts, 'other'))
    assert client.get(f'{API}/admin/accounts/{ident}', headers=other).status_code == 404
    settings = client.get(f'{API}/admin/setup', headers=other).json()['settings']
    assert client.put(f'{API}/admin/settings', headers=other, json={**settings, 'is_open': True}).json()['error']['code'] == 'reclaim_open_elsewhere'


@pytest.mark.parametrize('password, ok', [('Tango@202', True), ('Tango@20', False), ('tango@2026', False), ('Tango2026x', False), ('Tango@abcd', False), ('TANGO@2026', True)])
def test_password_rule_needs_letters_numbers_a_capital_and_a_special_character(monkeypatch, password, ok):
    from fastapi import HTTPException
    from app.core.config import get_settings
    from app.core.security import validate_password
    monkeypatch.setattr(get_settings(), 'password_min_length', 9)
    if ok: validate_password(password)
    else:
        with pytest.raises(HTTPException): validate_password(password)
