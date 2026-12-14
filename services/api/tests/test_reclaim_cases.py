"""RECLAIM cases: posting, automatic checks, who can see a case, responses, acceptance, and when contact details are released."""
from datetime import date, timedelta
from sqlalchemy import update
from app.db.models import utcnow
from app.reclaim import models as m
from test_reclaim_registration import API, approved_provider, register, rc  # noqa: F401  (rc is a fixture)


def case_form(rc, service=None, city='Pune', **kw):
    return {'service_id': service or rc['services'][1], 'city_id': rc['cities'][city], 'title': 'Collect a document from our office',
            'details': 'Please collect a sealed envelope from our office and deliver it to the bank branch nearby.', 'locality': 'Shivajinagar',
            'address': 'Office 4, Shivaji Road, Pune 411005', 'preferred_date': str(date.today() + timedelta(days=3)), 'budget': '800', **kw}


def post(client, h, rc, **kw):
    r = client.post(f'{API}/portal/requests', headers=h, json=case_form(rc, **kw)); assert r.status_code == 200, r.text
    return r.json()


def activate(client, rc, code):
    s = rc['all'][code]
    r = client.put(f"{API}/admin/services/{s['id']}", headers=rc['h']['manager'], json={**{k: s[k] for k in ('name', 'description', 'rules', 'category', 'model', 'version')}, 'is_active': True})
    assert r.status_code == 200, r.text
    return r.json()['id']


def respond(client, h, case_id, price='750', **kw):
    """Different terms: the provider's own price (and optionally date, inclusions and a short note)."""
    return client.post(f'{API}/portal/work/{case_id}/responses', headers=h, json={'kind': 'counter', 'price': price, 'available_on': None, 'note': 'I can collect it on the day you need.', **kw})


def test_posting_is_free_and_goes_live_unless_a_rule_flags_it(client, rc):
    body, h = register(client, rc)
    live = post(client, h, rc)
    assert live['status'] == 'open' and live['code'].startswith('RQ-') and live['address'] and live['flags'] == []
    assert live['contact_phone'].startswith('+')   # not asked for: the number given at registration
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
    # nobody answers the Mumbai case: each response window it reaches 20 km further (Thane, Navi Mumbai first), and Pune (about 120 km) after six
    db.execute(update(m.Case).where(m.Case.id == mumbai['id']).values(published_at=utcnow() - timedelta(hours=25))); db.commit()
    assert mumbai['id'] not in [x['id'] for x in client.get(f'{API}/portal/work', headers=hp).json()['open']]
    db.execute(update(m.Case).where(m.Case.id == mumbai['id']).values(published_at=utcnow() - timedelta(hours=24 * 7 + 1))); db.commit()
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
                locality='Trimbakeshwar', address='Family stays at Hotel Sai, Trimbak Road', budget='5100')
    work = client.get(f'{API}/portal/work', headers=hp).json()
    assert work['open'] == [] and work['subscription']['needed'] and work['subscription']['until'] is None
    client.post(f'{API}/admin/accounts/{pid}/subscriptions', headers=rc['h']['finance'], json={'months': 1, 'reference': 'UPI 9001'})
    assert [x['id'] for x in client.get(f'{API}/portal/work', headers=hp).json()['open']] == [case['id']]
    other, ho, oid = approved_provider(client, rc, n=3, pan='ABCPK1234N', cities=('Nashik',), services=[shraddh], qualification='Trained at the Nashik Veda Pathshala for ten years.',
                                       documents=('pan', 'id_proof', 'qualification'))
    assert client.get(f'{API}/portal/work', headers=ho).json()['open'] == []                          # no subscription: hidden
    setup = client.get(f'{API}/admin/setup', headers=rc['h']['manager']).json()['settings']
    client.put(f'{API}/admin/settings', headers=rc['h']['manager'], json={**setup, 'subscription_fee': '0'})
    free = client.get(f'{API}/portal/work', headers=ho).json()
    assert [x['id'] for x in free['open']] == [case['id']] and not free['subscription']['needed']       # a fee of zero: nobody needs to subscribe
    sent = respond(client, hp, case['id'], price='5100').json()
    assert sent['my_response']['status'] == 'sent' and respond(client, hp, case['id']).json()['error']['code'] == 'already_responded'
    mine = client.get(f"{API}/portal/requests/{case['id']}", headers=hr).json()
    response = mine['responses'][0]
    assert response['price'] == '5100.00' and 'contact' not in response
    accepted = client.post(f"{API}/portal/requests/{case['id']}/accept", headers=hr, json={'response_id': response['id'], 'version': mine['version']}).json()
    assert accepted['status'] == 'accepted' and accepted['payment_pending'] and 'contact' not in accepted['responses'][0]   # nothing shared before the deposit
    assert client.get(f"{API}/portal/work/{case['id']}", headers=hp).json().get('requester') is None
    accepted = client.post(f"{API}/portal/requests/{case['id']}/pay", headers=hr).json()
    assert not accepted['payment_pending'] and accepted['responses'][0]['contact']['phone'] == '+919820012345'
    seen = client.get(f"{API}/portal/work/{case['id']}", headers=hp).json()
    assert seen['requester']['name'] == 'Person 6 Kulkarni' and seen['requester']['address'] == 'Family stays at Hotel Sai, Trimbak Road'
    assert seen['requester']['phone'].startswith('+91')   # the number they registered with
    assert accepted['job']['payment']['status'] == 'held' and accepted['job']['payment']['commission_percent'] == '0.00'   # rites: the provider gets it all


def test_choosing_a_provider_takes_the_payment_then_shares_contacts(client, rc):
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
    assert accepted['payment_pending'] and accepted['job']['payment'] is None and not accepted['job']['can']['meeting']        # the requester deposits next
    waiting = client.get(f"{API}/portal/work/{case['id']}", headers=hp).json()
    assert waiting['payment_pending'] and 'requester' not in waiting and not waiting['job']['can']['start'] and not waiting['job']['can']['upload_proof']
    assert client.post(f"{API}/portal/work/{case['id']}/start", headers=hp, json={'location': {'lat': 18.52, 'lng': 73.85}}).json()['error']['code'] == 'case_locked'
    accepted = client.post(f"{API}/portal/requests/{case['id']}/pay", headers=hr).json()
    assert client.post(f"{API}/portal/requests/{case['id']}/pay", headers=hr).json()['error']['code'] == 'nothing_to_pay'
    assert not accepted['payment_pending'] and accepted['job']['payment']['amount'] == '700.00' and accepted['job']['payment']['status'] == 'held'
    assert [r['contact']['name'] for r in accepted['responses'] if r['status'] == 'accepted'] and {r['status'] for r in accepted['responses']} == {'accepted', 'declined'}
    assert all('contact' not in r for r in accepted['responses'] if r['status'] != 'accepted')
    seen = client.get(f"{API}/portal/work/{case['id']}", headers=hp).json()
    assert seen['requester']['name'] and not seen['payment_pending'] and seen['job']['payment']['provider_expected'] == '630.00'   # less 10% commission
    loser = client.get(f"{API}/portal/work/{case['id']}", headers=hp2).json()
    assert loser['my_response']['status'] == 'declined' and loser['details'] == ''                 # someone else's job now
    assert client.post(f"{API}/portal/requests/{case['id']}/cancel", headers=hr).json()['error']['code'] == 'case_locked'
    other = post(client, hr, rc)
    assert client.post(f"{API}/portal/requests/{other['id']}/accept", headers=hr, json={'response_id': chosen['id'], 'version': other['version']}).status_code == 404
    assert client.post(f"{API}/portal/requests/{other['id']}/cancel", headers=hr).json()['status'] == 'cancelled'


def test_a_chosen_request_cannot_be_cancelled_and_a_cancelled_one_can_be_removed(client, rc):
    body, hp, pid = approved_provider(client, rc, cities=('Pune',))
    requester, hr = register(client, rc, n=9)
    case = post(client, hr, rc); respond(client, hp, case['id'], '800')
    mine = client.get(f"{API}/portal/requests/{case['id']}", headers=hr).json()
    assert mine['can_cancel'] and not mine['can_remove']
    assert client.post(f"{API}/portal/requests/{case['id']}/remove", headers=hr).json()['error']['code'] == 'case_not_removable'
    chosen = client.post(f"{API}/portal/requests/{case['id']}/accept", headers=hr, json={'response_id': mine['responses'][0]['id'], 'version': mine['version']}).json()
    assert not chosen['can_cancel']   # chosen, even before the deposit
    assert client.post(f"{API}/portal/requests/{case['id']}/cancel", headers=hr).json()['error']['code'] == 'case_locked'
    other = post(client, hr, rc)
    done = client.post(f"{API}/portal/requests/{other['id']}/cancel", headers=hr).json()
    assert done['status'] == 'cancelled' and done['can_remove'] and not done['can_cancel']
    listed = lambda: [x['id'] for x in client.get(f"{API}/portal/requests", headers=hr).json()['items']]
    assert other['id'] in listed()
    assert client.post(f"{API}/portal/requests/{other['id']}/remove", headers=hr).json() == {'ok': True}
    assert other['id'] not in listed() and case['id'] in listed()
    staff = client.get(f"{API}/admin/cases/{other['id']}", headers=rc['h']['reviewer']).json()   # RECLAIM keeps the record
    assert staff['status'] == 'cancelled' and any(e['kind'] == 'removed' for e in staff['history'])


def test_removing_a_service_or_city_leaves_existing_work_alone(client, rc):
    body, hp, pid = approved_provider(client, rc, cities=('Pune', 'Mumbai'), services=rc['services'])
    requester, hr = register(client, rc, n=8)
    waiting = post(client, hr, rc); chosen = post(client, hr, rc)
    respond(client, hp, waiting['id']); respond(client, hp, chosen['id'])
    mine = client.get(f"{API}/portal/requests/{chosen['id']}", headers=hr).json()
    client.post(f"{API}/portal/requests/{chosen['id']}/accept", headers=hr, json={'response_id': mine['responses'][0]['id'], 'version': mine['version']})
    version = client.get(f'{API}/portal/business', headers=hp).json()['version']
    changed = client.put(f'{API}/portal/offer', headers=hp, json={'service_ids': [rc['services'][0]], 'city_ids': [rc['cities']['Mumbai']], 'version': version}).json()
    assert changed['services'] == ['Business payment follow-up'] and changed['work_cities'] == ['Mumbai']   # errands and Pune removed
    assert client.get(f"{API}/portal/work/{chosen['id']}", headers=hp).json()['my_response']['status'] == 'accepted'   # chosen work stays
    assert client.get(f"{API}/portal/work/{waiting['id']}", headers=hp).json()['my_response']['status'] == 'sent'      # a waiting offer stays
    later = client.get(f"{API}/portal/requests/{waiting['id']}", headers=hr).json()
    assert client.post(f"{API}/portal/requests/{waiting['id']}/accept", headers=hr, json={'response_id': later['responses'][0]['id'], 'version': later['version']}).json()['status'] == 'accepted'
    assert {x['id'] for x in client.get(f'{API}/portal/work', headers=hp).json()['answered']} == {waiting['id'], chosen['id']}
    assert post(client, hr, rc)['id'] not in [x['id'] for x in client.get(f'{API}/portal/work', headers=hp).json()['open']]   # new errands in Pune: no longer offered


def test_providers_accept_as_posted_or_offer_terms_without_contact_details(client, rc):
    body, hp, pid = approved_provider(client, rc, cities=('Pune',))
    second, hp2, pid2 = approved_provider(client, rc, n=2, pan='ABCPK1234M', cities=('Pune',))
    requester, hr = register(client, rc, n=9)
    assert client.post(f'{API}/portal/requests', headers=hr, json={**case_form(rc), 'budget': None}).status_code == 422     # a budget is required
    case = post(client, hr, rc, budget='800')
    accepted = client.post(f"{API}/portal/work/{case['id']}/responses", headers=hp, json={'kind': 'accept'}).json()['my_response']
    assert accepted['kind'] == 'accept' and accepted['price'] == '800.00' and accepted['available_on'] == case['preferred_date'] and accepted['note'] == ''
    send = lambda **kw: client.post(f"{API}/portal/work/{case['id']}/responses", headers=hp2, json={'kind': 'counter', **kw})
    assert send().status_code == 422                                                                    # a price is needed
    assert send(price='800', available_on=case['preferred_date']).json()['error']['code'] == 'same_terms'
    for sneaky in ('Call 98200 12345', 'mail ravi@gmail.com', 'nine eight two zero zero one two', 'WhatsApp me', 'see www.ravi.in',
                   '+9 1 9 8 6 some text and then  9 4     ahhsh 6 1 4 1 3...', '९८२०० १२३४५', 'nine 8 two zero then 0 1 and later 2 three 4 5'):   # split up, other scripts, mixed
        r = send(price='950', note=sneaky); assert r.status_code == 422 and 'contact' in str(r.json()).lower(), sneaky
    ok = send(price='950', included=['travel', 'report'], note='Pickup by 11:30 am on 13/12/2026; ₹950 covers both trips.').json()['my_response']
    assert ok['kind'] == 'counter' and ok['included'] == ['A written or photo report', 'Travel to the place']
    seen = client.get(f"{API}/portal/requests/{case['id']}", headers=hr).json()['responses']
    assert [(r['kind'], r['price']) for r in seen] == [('accept', '800.00'), ('counter', '950.00')]


def test_staff_and_horeca_users_cannot_use_the_portal_case_pages(client, rc):
    body, h = register(client, rc)
    case = post(client, h, rc)
    for who in ('reviewer', 'owner', 'field'): assert client.get(f'{API}/portal/requests', headers=rc['h'][who]).status_code == 403
    assert client.get(f"{API}/admin/cases/{case['id']}", headers=h).json()['error']['code'] == 'reclaim_portal_only'
    staff = client.get(f"{API}/admin/cases/{case['id']}", headers=rc['h']['reviewer']).json()
    assert staff['requester']['name'] == 'Person 1 Kulkarni' and staff['address']                    # staff see everything, for disputes
