"""RECLAIM: sign-in by mobile code, staying signed in, locations, web meetings, each request's history, and Home after completion."""
from datetime import timedelta
from sqlalchemy import select, update
from app.db.models import AuthSession, utcnow
from app.reclaim import models as m
from test_foundation import header
from test_reclaim_completion import add_file, chosen_job, deliver, start
from test_reclaim_registration import API, PDF, PLACE, form, phone_token, rc  # noqa: F401  (rc is a fixture)


def test_mobile_code_registers_then_signs_in_and_stays_signed_in(client, rc, db):
    phone = '+91 98765 43210'
    sent = client.post(f'{API}/public/phone/start', json={'phone': phone}).json()
    assert sent['sent'] and sent['simulated'] and len(sent['test_code']) == 6
    assert client.post(f'{API}/public/phone/start', json={'phone': phone}).json()['error']['code'] == 'code_wait'   # 30 seconds between codes
    wrong = '000000' if sent['test_code'] != '000000' else '111111'
    assert client.post(f'{API}/public/phone/verify', json={'phone': phone, 'code': wrong}).json()['error']['code'] == 'code_wrong'
    v = client.post(f'{API}/public/phone/verify', json={'phone': phone, 'code': sent['test_code']}).json()
    assert v['registered'] is False and 'access_token' not in v
    token = v['phone_token']
    assert client.post(f'{API}/public/phone/registration', json={'phone_token': token}).json() == {'phone': '+919876543210'}
    body = {k: x for k, x in form(rc, n=31).items() if k not in ('email', 'password', 'phone')}
    assert client.post(f'{API}/public/register', json={**body, 'phone_token': token}).status_code == 422          # location is required
    r = client.post(f'{API}/public/register', json={**body, 'phone_token': token, 'location': PLACE}).json()
    assert r['code'].startswith('RCL-') and r['access_token']                                                       # signed in at once
    h = header(r)
    me = client.get(f'{API}/portal/business', headers=h).json()
    assert me['phone'] == '+919876543210' and me['email'] == '' and me['notify_email'] is False
    assert client.post(f'{API}/public/register', json={**body, 'phone_token': token, 'location': PLACE}).json()['error']['code'] == 'phone_unverified'   # used once
    staff = client.get(f"{API}/admin/accounts/{me['id']}", headers=rc['h']['reviewer']).json()
    assert staff['registered_from']['lat'] == '18.938771' and 'openstreetmap' in staff['registered_from']['map']
    assert 'registered_from' not in me                                                                                # the person's own view: not kept there

    db.execute(update(m.PhoneCode).values(created_at=utcnow() - timedelta(minutes=1)))   # past the 30-second gap
    code = client.post(f'{API}/public/phone/start', json={'phone': phone}).json()['test_code']
    again = client.post(f'{API}/public/phone/verify', json={'phone': phone, 'code': code}).json()
    assert again['registered'] is True and again['user']['full_name'] == 'Person 31 Kulkarni'
    session = db.scalars(select(AuthSession).where(AuthSession.client_name == 'RECLAIM app').order_by(AuthSession.created_at.desc())).first()
    assert session.expires_at > utcnow() + timedelta(days=150)                                                     # months, not days
    db.execute(update(AuthSession).where(AuthSession.id == session.id).values(last_seen_at=utcnow() - timedelta(days=20)))
    assert client.get(f'{API}/portal/me', headers=header(again)).status_code == 200                                 # not ended by idleness


def test_codes_are_limited_and_expire(client, rc, db):
    phone = '+91 98765 00001'
    for n in range(5):
        db.execute(update(m.PhoneCode).values(created_at=utcnow() - timedelta(minutes=1 + n)))
        assert client.post(f'{API}/public/phone/start', json={'phone': phone}).status_code == 200
    db.execute(update(m.PhoneCode).values(created_at=utcnow() - timedelta(minutes=10)))
    assert client.post(f'{API}/public/phone/start', json={'phone': phone}).json()['error']['code'] == 'too_many_codes'
    row = db.scalars(select(m.PhoneCode).where(m.PhoneCode.phone == '+919876500001').order_by(m.PhoneCode.created_at.desc())).first()
    for _ in range(5): client.post(f'{API}/public/phone/verify', json={'phone': phone, 'code': '999999'})
    assert client.post(f'{API}/public/phone/verify', json={'phone': phone, 'code': '999999'}).json()['error']['code'] in ('code_locked', 'code_expired')
    assert row.code_hash and len(row.code_hash) == 64                                                               # stored hashed


def test_meeting_location_during_service_and_history_for_each_side(client, rc, db):
    case, hr, hp, body = chosen_job(client, rc)
    cid = case['id']
    meet = lambda h, **kw: client.put(f'{API}/portal/jobs/{cid}/meeting', headers=h, json={'kind': 'link', 'at': (utcnow() + timedelta(days=1)).isoformat(), **kw})
    assert meet(hp, url='http://meet.example.com/x').status_code == 422                                              # https only
    r = meet(hp, url='https://meet.google.com/abc-defg-hij').json()
    assert r['job']['meeting']['url'] == 'https://meet.google.com/abc-defg-hij'
    seen = client.get(f'{API}/portal/requests/{cid}', headers=hr).json()
    assert seen['job']['meeting']['url'].startswith('https://meet.google.com') and seen['job']['can']['meeting']
    jitsi = meet(hr, kind='jitsi').json()                                                                           # the requester may set one too
    assert jitsi['job']['meeting']['url'].startswith('https://meet.jit.si/RECLAIM-') and jitsi['job']['meeting']['kind'] == 'jitsi'
    home = client.get(f'{API}/portal/updates', headers=hr).json()['items']
    assert [x['kind'] for x in home if x['kind'] == 'meeting'] == ['meeting']

    loc = {'lat': 18.52, 'lng': 73.85, 'accuracy': 12}
    assert client.post(f'{API}/portal/work/{cid}/location', headers=hp, json=loc).json() == {'sharing': False}       # not started: nothing kept
    assert client.post(f'{API}/portal/work/{cid}/start', headers=hr, json={'location': loc}).status_code == 409       # only the provider
    started = start(client, hp, cid)
    assert started['job']['sharing_location'] and 'provider_location' not in started['job']                         # the provider does not need their own
    req = client.get(f'{API}/portal/requests/{cid}', headers=hr).json()
    assert req['job']['provider_location']['lat'] == '18.520000' and 'openstreetmap' in req['job']['provider_location']['map']
    db.execute(update(m.CaseLocation).values(created_at=utcnow() - timedelta(minutes=1)))
    assert client.post(f'{API}/portal/work/{cid}/location', headers=hp, json={'lat': 18.53, 'lng': 73.86}).json() == {'sharing': True}
    assert client.get(f'{API}/portal/requests/{cid}', headers=hr).json()['job']['provider_location']['lat'] == '18.530000'

    done = deliver(client, hr, hp, cid)
    assert done['job']['sharing_location'] is False
    req = client.get(f'{API}/portal/requests/{cid}', headers=hr).json()
    assert req['job']['provider_location'] is None                                                                  # sharing ends at completion
    staff = client.get(f'{API}/admin/cases/{cid}', headers=rc['h']['reviewer']).json()
    assert staff['places']['provider_points'] == 2 and staff['places']['provider_last']['lat'] == '18.530000'
    assert staff['job']['provider_location']['lat'] == '18.530000'                                                    # staff keep the trail

    kinds = lambda rows: [x['kind'] for x in rows]
    requester_history, staff_history = kinds(req['history']), kinds(staff['history'])
    for k in ('posted', 'published', 'response', 'chosen', 'paid', 'meeting', 'started', 'file_proof', 'delivered'): assert k in requester_history, k
    assert 'not_chosen' not in requester_history and set(requester_history) <= set(staff_history)                 # staff see everything
    provider_history = kinds(client.get(f'{API}/portal/work/{cid}', headers=hp).json()['history'])
    assert 'delivered' in provider_history and 'not_chosen' not in provider_history
    assert all('Shivaji' not in x['text'] and '+91' not in x['text'] for x in staff['history'])                      # no contact details or address


def test_home_drops_a_completed_request_once_the_requester_opens_it(client, rc, db):
    case, hr, hp, body = chosen_job(client, rc)
    cid = case['id']
    deliver(client, hr, hp, cid)
    proof = client.get(f'{API}/portal/requests/{cid}', headers=hr).json()['job']['files']
    for f in proof: client.get(f"{API}/portal/jobs/{cid}/files/{f['id']}", headers=hr)
    client.post(f'{API}/portal/requests/{cid}/complete', headers=hr)
    home = lambda: [x['kind'] for x in client.get(f'{API}/portal/updates', headers=hr).json()['items']]
    assert 'rate' in home() and 'completed' not in home()     # first: rate the provider
    assert client.post(f'{API}/portal/requests/{cid}/review', headers=hr, json={'stars': 5, 'comment': 'On time and careful with the papers.'}).status_code == 200
    assert 'rate' not in home() and 'completed' in home()     # the request page returned by "review" does not count as opening it later
    client.get(f'{API}/portal/requests/{cid}', headers=hr)
    assert 'completed' not in home()
