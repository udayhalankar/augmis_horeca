"""RECLAIM Home updates: each side sees what waits for them and recent news; newer items are marked new until Home is seen."""
from test_reclaim_cases import post, respond
from test_reclaim_completion import add_file
from test_reclaim_registration import API, PDF, approved_provider, register, rc  # noqa: F401  (rc is a fixture)


def kinds(client, h):
    body = client.get(f'{API}/portal/updates', headers=h).json()
    return [(x['kind'], x['action'], x['new']) for x in body['items']], body


def test_home_shows_each_step_to_the_right_person(client, rc):
    body, hp, pid = approved_provider(client, rc, cities=('Pune',))
    other, ho, oid = approved_provider(client, rc, n=2, pan='ABCPK1234M', cities=('Pune',))
    requester, hr = register(client, rc, n=9)
    assert kinds(client, hr)[0] == [] and kinds(client, hp)[0] == []
    case = post(client, hr, rc); cid = case['id']
    items, full = kinds(client, hp)
    assert items == [('new_request', True, True)] and full['items'][0]['href'] == f'/reclaim-portal/work/{cid}' and 'Shivaji Road' not in str(full)
    assert client.post(f'{API}/portal/updates/seen', headers=hp).json() == {'ok': True}
    assert kinds(client, hp)[0] == [('new_request', True, False)]                                  # still to do, no longer new
    respond(client, hp, cid, '900'); respond(client, ho, cid, '950')
    assert kinds(client, hp)[0] == []                                                              # answered: nothing waits
    items, full = kinds(client, hr)
    assert items == [('responses', True, True)] and full['items'][0]['title'] == '2 responses to your request' and full['items'][0]['href'].endswith('#responses')
    mine = client.get(f'{API}/portal/requests/{cid}', headers=hr).json()
    chosen = next(r for r in mine['responses'] if r['price'] == '900.00')
    client.post(f'{API}/portal/requests/{cid}/accept', headers=hr, json={'response_id': chosen['id'], 'version': mine['version']})
    assert kinds(client, hp)[0] == [('chosen', False, True)] and kinds(client, ho)[0] == [('not_chosen', False, True)]   # waiting for the deposit
    items, full = kinds(client, hr)
    assert items == [('pay', True, True)] and full['items'][0]['title'] == 'Deposit the payment to go ahead'
    client.post(f'{API}/portal/requests/{cid}/pay', headers=hr)
    assert kinds(client, hp)[0] == [('chosen', True, True)]
    assert kinds(client, hr)[0] == []
    client.post(f'{API}/portal/work/{cid}/start', headers=hp, json={'location': {'lat': 18.52, 'lng': 73.85}})
    add_file(client, hp, cid, content=PDF, name='done.pdf'); client.post(f'{API}/portal/work/{cid}/delivered', headers=hp)
    assert kinds(client, hr)[0] == [('proof', True, True)] and kinds(client, hp)[0] == [('awaiting', False, True)]
    client.post(f'{API}/portal/jobs/{cid}/dispute', headers=hr, json={'reason': 'Only part of the papers reached the bank branch on time.'})
    assert kinds(client, hp)[0] == [('dispute', True, True)] and kinds(client, hr)[0] == [('dispute', False, True)]
    client.post(f'{API}/portal/jobs/{cid}/dispute/reply', headers=hp, json={'reply': 'The bank closed early; the rest went the next morning.'})
    assert kinds(client, hp)[0] == [('dispute', False, True)]


def test_many_new_requests_show_the_newest_three_and_one_line_for_the_rest(client, rc):
    body, hp, pid = approved_provider(client, rc, cities=('Pune',))
    a, ha = register(client, rc, n=11); b, hb = register(client, rc, n=12)
    for h in (ha, ha, ha, hb, hb): post(client, h, rc)
    items, full = kinds(client, hp)
    assert [k for k, *_ in items] == ['new_request'] * 3 + ['more_requests'] and full['items'][3]['title'] == '2 more new requests for you'


def test_an_update_opened_from_home_is_not_shown_again(client, rc):
    body, hp, pid = approved_provider(client, rc, cities=('Pune',))
    a, ha = register(client, rc, n=13)
    cid = post(client, ha, rc)['id']
    full = client.get(f'{API}/portal/updates', headers=hp).json()
    item = next(x for x in full['items'] if x['kind'] == 'new_request' and cid in x['href'])
    assert client.post(f'{API}/portal/updates/opened', headers=hp, json={'key': item['key']}).json() == {'ok': True}
    assert all(x['key'] != item['key'] for x in client.get(f'{API}/portal/updates', headers=hp).json()['items'])
    respond(client, hp, cid, '900')
    assert client.get(f'{API}/portal/updates', headers=ha).json()['items'][0]['kind'] == 'responses'   # new news still shows
