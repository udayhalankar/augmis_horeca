"""RECLAIM places down to temples, provider suggestions, provider profiles and reviews."""
from test_reclaim_cases import post, respond
from test_reclaim_completion import chosen_job, deliver
from test_reclaim_registration import API, apply_as_provider, approved_provider, register, rc  # noqa: F401  (rc is a fixture)


def places(client, h):
    r = client.get(f'{API}/portal/places', headers=h).json()
    return [{'id': p[0], 'name': p[1], 'kind': p[2], 'district': p[3], 'state': r['states'][p[4]], 'parent': p[5], 'aliases': p[6]} for p in r['places']]


def served(client, h):
    me = client.get(f'{API}/portal/me', headers=h).json()
    return {x['name'] for x in places(client, h) if x['id'] in me['served']}


def test_requesters_see_only_places_someone_serves_down_to_temples(client, rc):
    body, hp, pid = approved_provider(client, rc, cities=('Vengurla', 'Redi', 'Aravali'))
    requester, hr = register(client, rc, n=21)
    assert {'Vengurla', 'Redi', 'Aravali'} <= served(client, hr) and 'Malvan' not in served(client, hr)
    me = client.get(f'{API}/portal/me', headers=hr).json()
    redi = next(x for x in places(client, h=hr) if x['name'] == 'Redi')
    assert redi['kind'] == 'area' and redi['parent'] == 'Vengurla' and redi['district'] == 'Sindhudurg'
    assert set(me['served'][redi['id']]) == set(rc['services'][1:])                    # with the services offered there
    case = post(client, hr, rc, city='Redi', locality='Redi Ganpati temple')
    assert case['city'] == 'Redi (Vengurla)' and case['id'] in [x['id'] for x in client.get(f'{API}/portal/work', headers=hp).json()['open']]


def test_staff_import_places_and_areas_belong_to_a_town_in_the_same_state(client, rc):
    h = rc['h']['manager']
    rows = [{'name': 'Sateli', 'kind': 'area', 'district': 'Sindhudurg', 'state': 'Maharashtra', 'parent_id': rc['cities']['Sawantwadi'], 'latitude': '15.88000', 'longitude': '73.80000'},
            {'name': 'Vengurla', 'kind': 'town', 'district': 'Sindhudurg', 'state': 'Maharashtra', 'latitude': '15.86140', 'longitude': '73.63400'}]
    assert client.post(f'{API}/admin/cities/import', headers=h, json={'rows': rows}).json() == {'added': 1, 'skipped': ['Vengurla']}
    wrong = {**rows[0], 'name': 'Elsewhere', 'state': 'Karnataka'}
    assert client.post(f'{API}/admin/cities/import', headers=h, json={'rows': [wrong]}).json()['error']['code'] == 'parent_invalid'
    pali = {'name': 'Pali', 'kind': 'area', 'district': 'Ratnagiri', 'state': 'Maharashtra', 'latitude': '16.98000', 'longitude': '73.50000'}
    assert client.post(f'{API}/admin/cities', headers=h, json=pali).status_code == 200            # another Pali, in another district
    assert client.post(f'{API}/admin/cities', headers=h, json={**pali, 'district': 'Raigad'}).json()['error']['code'] == 'city_exists'


def test_providers_suggest_services_and_places_that_staff_approve_for_everyone(client, rc):
    requester, h = register(client, rc, n=22)
    near = rc['cities']['Vengurla']
    s = client.post(f'{API}/portal/suggestions/service', headers=h, json={'name': 'Sateri devi oti bharane', 'category': 'temple',
                                                                         'description': 'Offering a sari and coconut to Sateri devi at Aravali on your behalf.'}).json()
    p = client.post(f'{API}/portal/suggestions/place', headers=h, json={'name': 'Mochemad', 'kind': 'area', 'near_id': near, 'note': 'Village south of Vengurla'}).json()
    assert [x['status'] for x in p['items']] == ['pending', 'pending']
    assert client.post(f'{API}/portal/suggestions/place', headers=h, json={'name': 'Redi Ganpati', 'near_id': near}).json()['error']['code'] == 'city_exists'
    assert client.post(f'{API}/portal/suggestions/service', headers=h, json={'name': 'Call me', 'category': 'other',
                                                                            'description': 'Call me on 98200 11122 for anything at all.'}).status_code == 422
    # applying with only a suggested service is fine; places must come from the list
    assert apply_as_provider(client, rc, h, services=[], cities=('Vengurla',), qualification='Trained at the Vengurla pathshala for six years.',
                             documents=('pan', 'id_proof', 'qualification')).status_code == 200
    setup = client.get(f'{API}/admin/setup', headers=rc['h']['manager']).json()
    service = next(x for x in setup['services'] if x['name'] == 'Sateri devi oti bharane')
    place = next(x for x in setup['cities'] if x['name'] == 'Mochemad')
    assert service['proposal'] == 'pending' and not service['is_active'] and service['proposed_by'] == 'Person 22 Kulkarni' and place['parent'] == 'Vengurla'
    assert client.post(f"{API}/admin/cities/{place['id']}/proposal", headers=rc['h']['manager'], json={'action': 'decline', 'version': place['version']}).status_code == 422
    assert client.post(f"{API}/admin/services/{service['id']}/proposal", headers=rc['h']['manager'],
                       json={'action': 'approve', 'model': 'subscription', 'version': service['version']}).json()['is_active']
    assert client.post(f"{API}/admin/cities/{place['id']}/proposal", headers=rc['h']['manager'], json={'action': 'approve', 'version': place['version']}).json()['proposal'] == 'approved'
    mine = client.get(f'{API}/portal/business', headers=h).json()
    assert service['id'] in mine['service_ids'] and place['id'] in mine['city_ids']                   # in their own lists
    other = register(client, rc, n=23)[1]
    assert 'Sateri devi oti bharane' in [x['name'] for x in client.get(f'{API}/portal/me', headers=other).json()['services']]   # and everyone's


def test_requesters_see_the_profile_of_providers_who_responded_without_private_details(client, rc):
    body, hp, pid = approved_provider(client, rc, cities=('Pune',))
    requester, hr = register(client, rc, n=24)
    assert client.get(f'{API}/portal/providers/{pid}', headers=hr).status_code == 404               # not before they respond
    case = post(client, hr, rc)
    respond(client, hp, case['id'], '900')
    mine = client.get(f"{API}/portal/requests/{case['id']}", headers=hr).json()
    assert mine['responses'][0]['provider_id'] == pid and mine['responses'][0]['rating'] == {'average': None, 'count': 0}
    profile = client.get(f'{API}/portal/providers/{pid}', headers=hr).json()
    assert profile['name'] and profile['native_place'] == 'Mumbai' and profile['places'] == ['Pune'] and profile['qualification_checked']
    assert not {'phone', 'email', 'address', 'pan_last4', 'documents'} & set(profile) and '98200' not in str(profile)
    assert client.get(f'{API}/portal/providers/{pid}/photo', headers=hr).status_code == 200
    own = client.get(f'{API}/portal/providers/{pid}', headers=hp).json()
    assert own['mine']
    r = client.put(f'{API}/portal/profile', headers=hp, json={'about': 'I help families and businesses across Pune.', 'languages': ['marathi', 'Hindi'],
                                                                  'experience': own['experience'], 'qualification': 'B.Com, ten years of office errands.', 'version': own['version']}); edited = r.json(); assert r.status_code == 200, r.text
    assert edited['languages'] == ['Marathi', 'Hindi'] and not edited['qualification_checked']      # a changed qualification waits for a check
    assert client.post(f'{API}/admin/accounts/{pid}/qualification-checked', headers=rc['h']['reviewer']).status_code == 200
    assert client.get(f'{API}/portal/providers/{pid}', headers=hr).json()['qualification_checked']


def test_the_requester_rates_once_after_completion_and_the_provider_replies_once(client, rc):
    case, hr, hp, body = chosen_job(client, rc)
    cid = case['id']
    pid = client.get(f'{API}/portal/business', headers=hp).json()['id']
    assert client.post(f'{API}/portal/requests/{cid}/review', headers=hr, json={'stars': 5}).json()['error']['code'] == 'review_closed'
    deliver(client, hr, hp, cid)
    for f in client.get(f'{API}/portal/requests/{cid}', headers=hr).json()['job']['files']: client.get(f"{API}/portal/jobs/{cid}/files/{f['id']}", headers=hr)
    done = client.post(f'{API}/portal/requests/{cid}/complete', headers=hr).json()
    assert done['can_review'] and done['review'] is None
    assert client.post(f'{API}/portal/requests/{cid}/review', headers=hr, json={'stars': 2, 'comment': 'late'}).status_code == 422    # low marks need a reason
    assert client.post(f'{API}/portal/requests/{cid}/review', headers=hr, json={'stars': 4, 'comment': 'Good, call 98200 11122'}).status_code == 422
    rated = client.post(f'{API}/portal/requests/{cid}/review', headers=hr, json={'stars': 4, 'comment': 'Collected every paper on time.'}).json()
    assert rated['review']['stars'] == 4 and not rated['can_review']
    assert client.post(f'{API}/portal/requests/{cid}/review', headers=hr, json={'stars': 5}).json()['error']['code'] == 'already_reviewed'
    assert [x['kind'] for x in client.get(f'{API}/portal/updates', headers=hp).json()['items']][0] == 'reviewed'
    work = client.post(f'{API}/portal/work/{cid}/review/reply', headers=hp, json={'reply': 'Thank you, glad to help.'}).json()
    assert work['review']['reply'] == 'Thank you, glad to help.' and not work['can_reply']
    assert client.post(f'{API}/portal/work/{cid}/review/reply', headers=hp, json={'reply': 'Again'}).json()['error']['code'] == 'already_replied'
    profile = client.get(f'{API}/portal/providers/{pid}', headers=hr).json()
    assert profile['rating'] == {'average': 4.0, 'count': 1} and profile['reviews'][0]['comment'] == 'Collected every paper on time.' and profile['jobs_completed'] == 1
    staff = client.get(f'{API}/admin/accounts/{pid}', headers=rc['h']['reviewer']).json()
    review_id = staff['reviews'][0]['id']
    assert client.post(f'{API}/admin/reviews/{review_id}', headers=rc['h']['reviewer'], json={'hidden': True, 'note': 'short'}).status_code == 422
    assert client.post(f'{API}/admin/reviews/{review_id}', headers=rc['h']['reviewer'], json={'hidden': True, 'note': 'Names a third party.'}).json()['hidden']
    assert client.get(f'{API}/portal/providers/{pid}', headers=hr).json()['rating'] == {'average': None, 'count': 0}
    assert client.get(f'{API}/portal/requests/{cid}', headers=hr).json()['review']['hidden']           # the two sides still see it, marked hidden


def test_a_place_is_found_on_the_map_and_suggested_with_its_own_position(client, rc, monkeypatch):
    from app.reclaim import profiles
    sent = {}

    class Answer:
        def raise_for_status(self): pass
        def json(self): return [
            {'name': 'Mochemad', 'lat': '15.8291', 'lon': '73.6712', 'addresstype': 'village', 'osm_type': 'node', 'osm_id': 4455667,
             'address': {'state_district': 'Sindhudurg', 'state': 'Maharashtra'}},
            {'name': 'Redi', 'lat': '15.7440', 'lon': '73.6700', 'addresstype': 'village', 'osm_type': 'node', 'osm_id': 1, 'address': {'state': 'Maharashtra'}},
            {'name': 'Redi', 'lat': '25.4200', 'lon': '77.6600', 'addresstype': 'city_district', 'osm_type': 'node', 'osm_id': 2,
             'address': {'state_district': 'Shivpuri', 'state': 'Madhya Pradesh'}},
            {'name': 'Broken', 'lat': 'x', 'lon': '1'}]

    def fake_get(url, params, headers, timeout):
        sent.update(params=params, headers=headers); return Answer()
    monkeypatch.setattr(profiles.httpx, 'get', fake_get)
    requester, h = register(client, rc, n=23)
    found = client.get(f'{API}/portal/places/lookup', headers=h, params={'q': 'Mochemad'}).json()['items']
    assert sent['params']['countrycodes'] == 'in' and sent['params']['q'] == 'Mochemad' and 'RECLAIM' in sent['headers']['User-Agent']
    assert [x['name'] for x in found] == ['Mochemad', 'Redi', 'Redi']
    m0 = found[0]
    assert m0['kind'] == 'area' and m0['district'] == 'Sindhudurg' and m0['near'] == 'Vengurla' and m0['near_id'] == rc['cities']['Vengurla'] and m0['map_ref'] == 'N4455667'
    assert not m0['listed'] and found[1]['listed']   # Redi is listed already
    assert found[1]['listed_id'] == rc['cities']['Redi'] and found[1]['listed_name'] == 'Redi (Vengurla)'   # so it can be added to one's places
    assert not found[2]['listed'] and found[2]['listed_id'] is None   # another Redi, in Madhya Pradesh, is not the listed one
    far = {'name': 'Mochemad', 'near_id': rc['cities']['Pune'], 'latitude': m0['latitude'], 'longitude': m0['longitude'], 'map_ref': m0['map_ref']}
    assert client.post(f'{API}/portal/suggestions/place', headers=h, json=far).json()['error']['code'] == 'place_far'
    assert client.post(f'{API}/portal/suggestions/place', headers=h, json={**far, 'near_id': m0['near_id'], 'longitude': None}).status_code == 422
    ok = client.post(f'{API}/portal/suggestions/place', headers=h, json={**far, 'near_id': m0['near_id']}).json()
    assert ok['items'][0]['name'] == 'Mochemad'
    place = next(x for x in client.get(f'{API}/admin/setup', headers=rc['h']['manager']).json()['cities'] if x['name'] == 'Mochemad')
    assert float(place['latitude']) == 15.8291 and place['map_ref'] == 'N4455667' and place['proposal'] == 'pending'
    assert client.get(f'{API}/portal/places/lookup', headers=h, params={'q': 'ab'}).status_code == 422


def test_areas_by_post_office_are_found_by_name_or_pin_and_join_the_list_when_chosen(client, rc):
    requester, h = register(client, rc, n=24)
    found = client.get(f'{API}/portal/places/search', headers=h, params={'q': 'ghatkopar'}).json()['items']
    west = next(x for x in found if x['name'] == 'Ghatkopar West')
    assert west['pincode'] == '400086' and west['district'] == 'Mumbai' and west['state'] == 'Maharashtra'
    assert any(x['name'] == 'Andheri East' for x in client.get(f'{API}/portal/places/search', headers=h, params={'q': '400069'}).json()['items'])
    assert not any(x['name'] == 'Vengurla' for x in client.get(f'{API}/portal/places/search', headers=h, params={'q': 'vengurla'}).json()['items'])   # listed already
    place = client.post(f'{API}/portal/places/adopt', headers=h, json={'locality_id': west['id']}).json()
    assert place['kind'] == 'area' and place['parent'] == 'Mumbai' and '400086' in place['aliases']
    assert client.post(f'{API}/portal/places/adopt', headers=h, json={'locality_id': west['id']}).json()['id'] == place['id']   # once only
    assert any(p['id'] == place['id'] for p in places(client, h))
    assert not any(x['id'] == west['id'] for x in client.get(f'{API}/portal/places/search', headers=h, params={'q': 'ghatkopar'}).json()['items'])
    assert any(x['pincode'] == '400093' for x in client.get(f'{API}/public/places/search', params={'q': 'chakala'}).json()['items'])
    assert client.post(f'{API}/portal/places/adopt', headers=h, json={'locality_id': 999999999}).status_code == 404


def test_temples_are_found_by_name_other_name_or_town_and_join_the_list_under_their_town(client, rc):
    requester, h = register(client, rc, n=25)
    found = client.get(f'{API}/portal/places/search', headers=h, params={'q': 'ambabai'}).json()['items']
    kolhapur = next(x for x in found if x['type'] == 'temple')
    assert kolhapur['name'] == 'Mahalaxmi Temple, Kolhapur' and kolhapur['group'] == 'Shakti Peeth' and kolhapur['state'] == 'Maharashtra'
    trimbak = next(x for x in client.get(f'{API}/portal/places/search', headers=h, params={'q': 'trimbakeshwar'}).json()['items'] if x['type'] == 'temple')
    assert trimbak['name'] == 'Trimbakeshwar Jyotirlinga'
    assert all(x['type'] == 'area' for x in client.get(f'{API}/portal/places/search', headers=h, params={'q': '400069'}).json()['items'])   # a PIN finds areas only
    place = client.post(f'{API}/portal/places/adopt', headers=h, json={'temple_id': trimbak['id']}).json()
    assert place['kind'] == 'temple' and place['district'] == 'Nashik' and place['parent']
    assert client.post(f'{API}/portal/places/adopt', headers=h, json={'temple_id': trimbak['id']}).json()['id'] == place['id']   # once only
    assert not any(x.get('id') == trimbak['id'] and x['type'] == 'temple' for x in client.get(f'{API}/portal/places/search', headers=h, params={'q': 'trimbakeshwar'}).json()['items'])
    assert client.post(f'{API}/portal/places/adopt', headers=h, json={}).status_code == 422
    assert client.post(f'{API}/portal/places/adopt', headers=h, json={'temple_id': 1, 'locality_id': 1}).status_code == 422
    near = client.get(f'{API}/portal/places/{place["id"]}/temples', headers=h).json()['items']
    assert near[0]['name'] == 'Trimbakeshwar Jyotirlinga' and len(near) > 1
    assert client.get(f'{API}/public/places/search', params={'q': 'golden temple'}).json()['items'][0]['name'] == 'Golden Temple, Amritsar'


def test_a_request_at_a_temple_reaches_providers_of_its_town_at_once(client, rc):
    requester, hr = register(client, rc, n=26)
    trimbak = next(x for x in client.get(f'{API}/portal/places/search', headers=hr, params={'q': 'trimbakeshwar'}).json()['items'] if x['type'] == 'temple')
    temple = client.post(f'{API}/portal/places/adopt', headers=hr, json={'temple_id': trimbak['id']}).json()
    town = next(x for x in places(client, hr) if x['id'] == temple['parent_id'])
    row = client.get(f'{API}/portal/places', headers=hr).json()['places']
    assert next(p for p in row if p[0] == temple['id'])[7] == temple['parent_id']                 # the list carries the town's id
    body, hp, pid = approved_provider(client, rc, n=27, cities=(town['name'],))
    case = post(client, hr, rc, city_id=temple['id'], locality='Kushavarta')
    assert case['city'] == f"{temple['name']} ({town['name']})"
    assert case['id'] in [x['id'] for x in client.get(f'{API}/portal/work', headers=hp).json()['open']]
