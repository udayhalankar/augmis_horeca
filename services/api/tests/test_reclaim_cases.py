"""RECLAIM cases: posting, automatic checks, who can see a case, responses, acceptance, and when contact details are released."""
from datetime import date, timedelta
from sqlalchemy import update
from app.db.models import utcnow
from app.reclaim import models as m
from test_reclaim_registration import API, approved_provider, register, rc  # noqa: F401  (rc is a fixture)


def case_form(rc, service=None, city='Pune', **kw):
    return {'service_id': service or rc['services'][1], 'city_id': rc['cities'][city], 'title': 'Collect a document from our office',
            'details': 'Please collect a sealed envelope from our office and deliver it to the bank branch nearby.', 'locality': 'Shivajinagar',
            'address': 'Office 4, Shivaji Road, Pune 411005', 'contact_phone': '9820011122', 'preferred_date': str(date.today() + timedelta(days=3)), 'budget': '800', **kw}


def post(client, h, rc, **kw):
    r = client.post(f'{API}/portal/requests', headers=h, json=case_form(rc, **kw)); assert r.status_code == 200, r.text
    return r.json()


def activate(client, rc, code):
    s = rc['all'][code]
    r = client.put(f"{API}/admin/services/{s['id']}", headers=rc['h']['manager'], json={**{k: s[k] for k in ('name', 'description', 'rules', 'category', 'model', 'version')}, 'is_active': True})
    assert r.status_code == 200, r.text
    return r.json()['id']


def respond(client, h, case_id, price='750'):
    return client.post(f'{API}/portal/work/{case_id}/responses', headers=h, json={'price': price, 'message': 'I can collect it on the day you need.', 'available_on': None})


def test_posting_is_free_and_goes_live_unless_a_rule_flags_it(client, rc):
    body, h = register(client, rc)
    live = post(client, h, rc)
    assert live['status'] == 'open' and live['code'].startswith('RQ-') and live['address'] and live['flags'] == []
    flagged = post(client, h, rc, details='Guaranteed results for getting your love back, call 9876543210 today please.')
    assert flagged['status'] == 'in_review' and len(flagged['flags']) == 2
    third = post(client, h, rc); fourth = post(client, h, rc)
    assert third['status'] == 'open' and fourth['status'] == 'in_review' and 'in a day' in fourth['flags'][0]
    assert client.post(f'{API}/portal/requests', headers=h, json=case_form(rc, preferred_date=str(date.today() - timedelta(days=1)))).status_code == 422
    assert client.post(f'{API}/portal/requests', headers=h, json=case_form(rc, service=rc['all']['shraddh']['id'])).json()['error']['code'] == 'service_unavailable'
    queue = client.get(f'{API}/admin/cases', headers=rc['h']['reviewer']).json()
    assert {x['id'] for x in queue['items']} == {flagged['id'], fourth['id']} and 'address' not in str(queue)
    ret = client.post(f"{API}/admin/cases/{flagged['id']}/decision", headers=rc['h']['reviewer'], json={'action': 'return', 'note': 'Please describe the errand without promises.', 'version': flagged['version']}).json()
    assert ret['status'] == 'returned'
    fixed = client.put(f"{API}/portal/requests/{flagged['id']}", headers=h, json={**case_form(rc), 'version': ret['version']}).json()
    assert fixed['status'] == 'open' and fixed['flags'] == []
    ok = client.post(f"{API}/admin/cases/{fourth['id']}/decision", headers=rc['h']['reviewer'], json={'action': 'approve', 'version': fourth['version']}).json()
    assert ok['status'] == 'open'
    assert client.post(f"{API}/admin/cases/{fourth['id']}/decision", headers=rc['h']['field'], json={'action': 'approve', 'version': 1}).status_code == 403


def test_providers_see_only_matching_cases_without_private_details(client, rc, db):
    body, hp, pid = approved_provider(client, rc, cities=('Pune',))
    requester, hr = register(client, rc, n=5)
    pune = post(client, hr, rc)
    mumbai = post(client, hr, rc, city='Mumbai')
    other_service = post(client, hr, rc, service=rc['services'][0])
    work = client.get(f'{API}/portal/work', headers=hp).json()
    assert [x['id'] for x in work['open']] == [pune['id']]
    seen = client.get(f"{API}/portal/work/{pune['id']}", headers=hp).json()
    assert seen['locality'] == 'Shivajinagar' and 'address' not in seen and 'contact_phone' not in seen and 'Kulkarni' not in str(seen)
    for hidden in (mumbai, other_service): assert client.get(f"{API}/portal/work/{hidden['id']}", headers=hp).status_code == 404
    # nobody answers the Mumbai case within the response window: it widens to the nearest city, Pune
    db.execute(update(m.Case).where(m.Case.id == mumbai['id']).values(published_at=utcnow() - timedelta(hours=25))); db.commit()
    assert mumbai['id'] in [x['id'] for x in client.get(f'{API}/portal/work', headers=hp).json()['open']]
    own = post(client, hp, rc)                                                      # a provider can also ask; never sees their own case
    assert own['id'] not in [x['id'] for x in client.get(f'{API}/portal/work', headers=hp).json()['open']]
    assert client.get(f"{API}/portal/requests/{pune['id']}", headers=hp).status_code == 404         # nor anyone else's request as a requester


def test_subscription_services_need_an_active_subscription_and_release_contacts_on_acceptance(client, rc):
    shraddh = activate(client, rc, 'shraddh')
    from test_reclaim_registration import upload, PDF
    body, hp, pid = approved_provider(client, rc, cities=('Nashik',), services=[shraddh], qualification='Trained at the Trimbakeshwar Veda Pathshala for twelve years.',
                                      documents=('pan', 'id_proof', 'qualification'))
    requester, hr = register(client, rc, n=6)
    case = post(client, hr, rc, service=shraddh, city='Nashik', title='Shraddh for my father', details='Shraddh for my late father at Trimbakeshwar next month, with tarpan.',
                locality='Trimbakeshwar', address='Family stays at Hotel Sai, Trimbak Road', budget=None)
    work = client.get(f'{API}/portal/work', headers=hp).json()
    assert work['open'] == [] and work['subscription']['needed'] and work['subscription']['until'] is None
    client.post(f'{API}/admin/accounts/{pid}/subscriptions', headers=rc['h']['finance'], json={'months': 1, 'reference': 'UPI 9001'})
    assert [x['id'] for x in client.get(f'{API}/portal/work', headers=hp).json()['open']] == [case['id']]
    sent = respond(client, hp, case['id'], price='5100').json()
    assert sent['my_response']['status'] == 'sent' and respond(client, hp, case['id']).json()['error']['code'] == 'already_responded'
    mine = client.get(f"{API}/portal/requests/{case['id']}", headers=hr).json()
    response = mine['responses'][0]
    assert response['price'] == '5100.00' and 'contact' not in response
    accepted = client.post(f"{API}/portal/requests/{case['id']}/accept", headers=hr, json={'response_id': response['id'], 'version': mine['version']}).json()
    assert accepted['status'] == 'accepted' and accepted['responses'][0]['contact']['phone'] == '9820012345'
    seen = client.get(f"{API}/portal/work/{case['id']}", headers=hp).json()
    assert seen['requester'] == {'name': 'Person 6 Kulkarni', 'phone': '9820011122', 'address': 'Family stays at Hotel Sai, Trimbak Road'}
    assert client.post(f"{API}/portal/requests/{case['id']}/close", headers=hr).json()['status'] == 'closed'


def test_commission_services_keep_contacts_hidden_until_secured_payment(client, rc):
    body, hp, pid = approved_provider(client, rc, cities=('Pune',))
    second, hp2, pid2 = approved_provider(client, rc, n=2, pan='ABCPK1234M', cities=('Pune',))
    requester, hr = register(client, rc, n=7)
    case = post(client, hr, rc)
    respond(client, hp, case['id'], '700'); respond(client, hp2, case['id'], '650')
    assert client.post(f"{API}/portal/work/{case['id']}/withdraw", headers=hp2).json()['my_response']['status'] == 'withdrawn'
    respond(client, hp2, case['id'], '600')                                                         # a new offer after withdrawing
    mine = client.get(f"{API}/portal/requests/{case['id']}", headers=hr).json()
    assert [r['price'] for r in mine['responses']] == ['600.00', '700.00']                          # cheapest first, withdrawn hidden
    chosen = mine['responses'][1]
    accepted = client.post(f"{API}/portal/requests/{case['id']}/accept", headers=hr, json={'response_id': chosen['id'], 'version': mine['version']}).json()
    assert accepted['payment_pending'] and all('contact' not in r for r in accepted['responses'])
    assert {r['status'] for r in accepted['responses']} == {'accepted', 'declined'}
    seen = client.get(f"{API}/portal/work/{case['id']}", headers=hp).json()
    assert 'requester' not in seen and seen['payment_pending']
    loser = client.get(f"{API}/portal/work/{case['id']}", headers=hp2).json()
    assert loser['my_response']['status'] == 'declined' and loser['details'] == ''                 # someone else's job now
    assert client.post(f"{API}/portal/requests/{case['id']}/cancel", headers=hr).json()['error']['code'] == 'case_locked'
    other = post(client, hr, rc)
    assert client.post(f"{API}/portal/requests/{other['id']}/accept", headers=hr, json={'response_id': chosen['id'], 'version': other['version']}).status_code == 404
    assert client.post(f"{API}/portal/requests/{other['id']}/cancel", headers=hr).json()['status'] == 'cancelled'


def test_staff_and_horeca_users_cannot_use_the_portal_case_pages(client, rc):
    body, h = register(client, rc)
    case = post(client, h, rc)
    for who in ('reviewer', 'owner', 'field'): assert client.get(f'{API}/portal/requests', headers=rc['h'][who]).status_code == 403
    assert client.get(f"{API}/admin/cases/{case['id']}", headers=h).json()['error']['code'] == 'reclaim_portal_only'
    staff = client.get(f"{API}/admin/cases/{case['id']}", headers=rc['h']['reviewer']).json()
    assert staff['requester']['name'] == 'Person 1 Kulkarni' and staff['address']                    # staff see everything, for disputes
