"""Family care: a police verification that SevaSutra checks, and requests that say the place, the hours and the person's needs."""
from datetime import date, datetime, timedelta, timezone
from test_reclaim_cases import activate, case_form
from test_reclaim_registration import API, apply_as_provider, decide, register, upload, rc  # noqa: F401  (rc is a fixture)

IST = timezone(timedelta(hours=5, minutes=30))


def care(start_days=3, hours=6, **kw):
    start = datetime.combine(date.today() + timedelta(days=start_days), datetime.min.time(), IST).replace(hour=9)
    return {'place_type': 'hospital', 'starts_at': start.isoformat(), 'ends_at': (start + timedelta(hours=hours)).isoformat(),
            'needs': ['wheelchair', 'hearing'], 'person_age': 78, 'attendant': 'female', 'needs_note': 'Speaks only Marathi; medicine at 2 pm.', 'locality': 'Ruby Hall Clinic, Sassoon Road', **kw}


def test_family_care_needs_a_police_verification_that_staff_check(client, rc):
    escort = activate(client, rc, 'elder-escort')
    body, h = register(client, rc, n=41, email='attendant41@people.example.in')
    r = apply_as_provider(client, rc, h, services=[escort])
    assert r.status_code == 422 and 'police verification' in r.json()['error']['message']        # the certificate is needed to apply
    assert upload(client, h, 'police').status_code == 200
    assert apply_as_provider(client, rc, h, services=[escort], documents=()).status_code == 200
    ident = client.get(f'{API}/portal/business', headers=h).json()['id']
    staff = client.get(f'{API}/admin/accounts/{ident}', headers=rc['h']['reviewer']).json()
    assert staff['needs_police'] and not staff['police_checked_at']
    assert decide(client, rc, ident, 'approve').json()['error']['code'] == 'police_not_confirmed'    # the reviewer confirms they checked it
    approved = decide(client, rc, ident, 'approve', police_confirmed=True).json()
    assert approved['provider_status'] == 'approved' and approved['police_checked_at']
    profile = client.get(f'{API}/portal/providers/{ident}', headers=h).json()
    assert profile['police_checked']


def test_family_care_requests_say_place_hours_and_needs_and_reach_only_police_checked_attendants(client, rc, db):
    from app.reclaim import models as m
    escort = activate(client, rc, 'elder-escort')
    _, hp = register(client, rc, n=42, email='attendant42@people.example.in')
    assert upload(client, hp, 'police').status_code == 200
    assert apply_as_provider(client, rc, hp, services=[escort]).status_code == 200
    pid = client.get(f'{API}/portal/business', headers=hp).json()['id']
    assert decide(client, rc, pid, 'approve', police_confirmed=True).status_code == 200
    paid = client.post(f'{API}/admin/accounts/{pid}/subscriptions', headers=rc['h']['finance'], json={'months': 1, 'reference': 'UPI 4455667788'})
    assert paid.status_code == 200, paid.text                                                          # family care is a subscription service
    _, hr = register(client, rc, n=43)
    send = lambda **kw: client.post(f'{API}/portal/requests', headers=hr, json=case_form(rc, service=escort, **kw))
    assert send(**care(place_type='')).json()['error']['code'] == 'place_type_required'
    assert send(**care(person_age=None)).json()['error']['code'] == 'age_required'
    assert send(**care(person_age=130)).status_code == 422
    assert send(**care(attendant='either')).status_code == 422
    assert send(**care(starts_at=None)).json()['error']['code'] == 'times_required'
    assert send(**care(hours=-1)).json()['error']['code'] == 'end_before_start'
    assert send(**care(hours=24 * 40)).json()['error']['code'] == 'care_too_long'
    assert send(**care(needs_note='Call me on 9820012345')).json()['error']['code'] == 'contact_in_needs'
    r = send(**care()); assert r.status_code == 200, r.text
    case = r.json()
    assert case['place_type_text'] == 'Hospital or clinic' and case['needs_text'] == ['Uses a wheelchair', 'Hard of hearing or deaf']
    assert case['person_age'] == 78 and case['attendant_text'] == 'A woman'
    assert case['preferred_date'] == str(date.today() + timedelta(days=3))                           # the day care starts
    work = client.get(f'{API}/portal/work', headers=hp).json()['open']
    seen = next(x for x in work if x['id'] == case['id'])
    assert seen['starts_at'] and seen['ends_at'] and seen['needs_note'] == 'Speaks only Marathi; medicine at 2 pm.'
    # until staff check the police verification again, family care requests are hidden from them
    a = db.get(m.Account, __import__('uuid').UUID(pid)); a.police_checked_at = None; db.commit()
    assert case['id'] not in [x['id'] for x in client.get(f'{API}/portal/work', headers=hp).json()['open']]
    assert client.get(f'{API}/portal/work/{case["id"]}', headers=hp).status_code == 404
    assert client.post(f'{API}/admin/accounts/{pid}/police-checked', headers=rc['h']['reviewer']).status_code == 200
    assert case['id'] in [x['id'] for x in client.get(f'{API}/portal/work', headers=hp).json()['open']]
    # other services do not keep care details
    plain = client.post(f'{API}/portal/requests', headers=hr, json=case_form(rc, **care())).json()
    assert plain['starts_at'] is None and plain['needs'] == [] and plain['place_type'] == '' and plain['person_age'] is None and plain['attendant'] == 'any'

