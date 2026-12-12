"""RECLAIM after a provider is chosen: payment held, proof of completion, acceptance (by the requester or automatically),
removal of old files, and disputes decided by an arbitrator."""
from datetime import timedelta
from sqlalchemy import select, update
from app.db.models import User, utcnow
from app.reclaim import models as m
from app.reclaim.completion import tick
from test_foundation import header, sign_in
from test_reclaim_cases import post, respond
from test_reclaim_notify import told
from test_reclaim_registration import API, PDF, approved_provider, image, register, rc  # noqa: F401  (rc is a fixture)


def chosen_job(client, rc, price='1000'):
    """A Pune errand with a chosen (and paid) provider. Returns (case, requester headers, provider headers, provider body)."""
    body, hp, pid = approved_provider(client, rc, cities=('Pune',))
    requester, hr = register(client, rc, n=8)
    case = post(client, hr, rc)
    respond(client, hp, case['id'], price)
    mine = client.get(f"{API}/portal/requests/{case['id']}", headers=hr).json()
    r = client.post(f"{API}/portal/requests/{case['id']}/accept", headers=hr, json={'response_id': mine['responses'][0]['id'], 'version': mine['version']})
    assert r.status_code == 200, r.text
    r = client.post(f"{API}/portal/requests/{case['id']}/pay", headers=hr)          # the deposit RECLAIM holds
    assert r.status_code == 200, r.text
    return r.json(), hr, hp, body


def add_file(client, h, case_id, kind='proof', content=None, name='work.jpg'):
    return client.post(f'{API}/portal/jobs/{case_id}/files?kind={kind}', headers=h, files={'file': (name, content if content is not None else image(), 'application/octet-stream')})


def start(client, hp, case_id):
    r = client.post(f'{API}/portal/work/{case_id}/start', headers=hp, json={'location': {'lat': 18.52, 'lng': 73.85, 'accuracy': 15}})
    assert r.status_code == 200, r.text
    return r.json()


def deliver(client, hr, hp, case_id):
    if not client.get(f'{API}/portal/work/{case_id}', headers=hp).json()['job']['service_started_at']: start(client, hp, case_id)
    assert add_file(client, hp, case_id, content=PDF, name='report.pdf').status_code == 200
    done = client.post(f'{API}/portal/work/{case_id}/delivered', headers=hp).json()
    assert done['status'] == 'delivered', done
    return done


def test_provider_sends_proof_and_requester_accepts_after_downloading(client, rc, db):
    case, hr, hp, body = chosen_job(client, rc)
    cid = case['id']
    assert case['job']['payment']['status'] == 'held' and case['job']['payment']['amount'] == '1000.00' and case['job']['payment']['method'] == 'simulated'
    assert client.post(f'{API}/portal/work/{cid}/delivered', headers=hp).json()['error']['code'] == 'start_first'
    start(client, hp, cid)
    assert client.post(f'{API}/portal/work/{cid}/delivered', headers=hp).json()['error']['code'] == 'proof_required'
    assert add_file(client, hr, cid).json()['error']['code'] == 'proof_locked'                         # the requester does not add proof
    assert add_file(client, hp, cid, content=b'not a picture').json()['error']['code'] == 'file_type'
    first = add_file(client, hp, cid).json()
    assert first['job']['can']['deliver'] and len(first['job']['files']) == 1
    assert client.delete(f"{API}/portal/jobs/{cid}/files/{first['job']['files'][0]['id']}", headers=hp).json()['job']['files'] == []   # removable until marked complete
    add_file(client, hp, cid)
    done = deliver(client, hr, hp, cid)
    assert len(done['job']['files']) == 2 and not done['job']['can']['upload_proof']
    assert [n.recipient for n in told(db, 'delivered', cid)] == [f'individual8@people.example.in']
    mine = client.get(f'{API}/portal/requests/{cid}', headers=hr).json()
    assert mine['status_text'] == 'Completed: waiting for approval' and len(mine['job']['not_downloaded']) == 2 and not mine['job']['can']['complete']
    assert client.post(f'{API}/portal/requests/{cid}/complete', headers=hr).json()['error']['code'] == 'download_first'
    for f in mine['job']['files']:
        got = client.get(f"{API}/portal/jobs/{cid}/files/{f['id']}", headers=hr)
        assert got.status_code == 200 and 'attachment' in got.headers['content-disposition']
    closed = client.post(f'{API}/portal/requests/{cid}/complete', headers=hr).json()
    pay = closed['job']['payment']
    assert closed['status'] == 'closed' and closed['job']['completed_how'] == 'accepted'
    assert (pay['status'], pay['provider_amount'], pay['commission'], pay['refund_amount']) == ('released', '900.00', '100.00', '0.00')
    assert '₹900' in told(db, 'completed', cid)[0].body
    assert client.post(f"{API}/portal/jobs/{cid}/dispute", headers=hr, json={'reason': 'Too late to raise a problem about this job now.'}).json()['error']['code'] == 'case_locked'
    assert client.get(f"{API}/portal/jobs/{cid}/files/{f['id']}", headers=rc['h']['manager']).status_code in (403, 404)   # staff use their own path
    assert client.get(f"{API}/admin/cases/{cid}/files/{f['id']}", headers=rc['h']['reviewer']).status_code == 200


def test_reminders_then_automatic_acceptance_and_files_removed(client, rc, db):
    case, hr, hp, body = chosen_job(client, rc)
    cid = case['id']; deliver(client, hr, hp, cid)
    db.execute(update(m.Case).where(m.Case.id == cid).values(delivered_at=utcnow() - timedelta(days=4))); db.commit()
    tick(db); tick(db)
    assert len(told(db, 'reminder', cid)) == 1                                                       # day 3, once
    db.execute(update(m.Case).where(m.Case.id == cid).values(review_until=utcnow() - timedelta(minutes=1)))
    db.execute(update(m.CaseFile).where(m.CaseFile.case_id == cid).values(expires_at=utcnow() - timedelta(minutes=1))); db.commit()
    tick(db); db.expire_all()
    row = db.get(m.Case, cid); pay = db.scalar(select(m.Payment).where(m.Payment.case_id == cid))
    assert row.status == 'closed' and row.completed_how == 'automatic' and pay.status == 'released' and pay.provider_amount == 900
    f = db.scalar(select(m.CaseFile).where(m.CaseFile.case_id == cid))
    assert f.encrypted is None and f.removed_at
    assert client.get(f'{API}/portal/jobs/{cid}/files/{f.id}', headers=hr).json()['error']['code'] == 'file_removed'
    assert {n.recipient for n in told(db, 'completed', cid)} == {body['email'], 'individual8@people.example.in'}


def test_disputes_go_to_an_assigned_arbitrator_who_divides_the_payment(client, rc, db, accounts):
    from app.seed import seed_roles
    roles = seed_roles(db)
    for key in ('arbitrator', 'arbitrator2'):
        accounts[key] = User(company_id=accounts['owner'].company_id, email=f'{key}@reclaim.example.com', full_name=key.title(), password_hash=accounts['owner'].password_hash,
                             roles=[roles['reclaim_arbitrator']]); db.add(accounts[key])
    db.commit()
    ha, ha2 = header(sign_in(client, accounts, 'arbitrator')), header(sign_in(client, accounts, 'arbitrator2'))
    case, hr, hp, body = chosen_job(client, rc)
    cid = case['id']; deliver(client, hr, hp, cid)
    bad = client.post(f'{API}/portal/jobs/{cid}/dispute', headers=hr, json={'reason': 'The work was not done, call me on 98200 12345 to discuss it.'})
    assert bad.status_code == 422
    disputed = client.post(f'{API}/portal/jobs/{cid}/dispute', headers=hr, json={'reason': 'Only half of the papers were collected and the bank never received them.'}).json()
    assert disputed['status'] == 'disputed' and disputed['job']['dispute']['status'] == 'waiting' and disputed['job']['can']['evidence']
    assert told(db, 'disputed', cid)[0].recipient == body['email']
    assert client.post(f'{API}/portal/requests/{cid}/complete', headers=hr).json()['error']['code'] == 'case_locked'
    assert client.post(f'{API}/portal/jobs/{cid}/dispute/reply', headers=hr, json={'reply': 'Replying to my own dispute here.'}).json()['error']['code'] == 'no_reply'
    replied = client.post(f'{API}/portal/jobs/{cid}/dispute/reply', headers=hp, json={'reply': 'The bank closed early; I delivered the rest the next morning.'}).json()
    assert replied['job']['dispute']['reply'].startswith('The bank')
    assert add_file(client, hr, cid, kind='evidence').status_code == 200
    db.execute(update(m.CaseFile).where(m.CaseFile.case_id == cid).values(expires_at=utcnow() - timedelta(minutes=1))); db.commit()
    tick(db)
    assert all(f.encrypted is not None for f in db.scalars(select(m.CaseFile).where(m.CaseFile.case_id == cid)))   # kept while in dispute

    staff = client.get(f'{API}/admin/disputes', headers=rc['h']['reviewer']).json()
    [d] = staff['items']
    assert d['case_id'] == cid and d['amount'] == '1000.00' and {a['name'] for a in staff['arbitrators']} >= {'Arbitrator', 'Arbitrator2'}
    arb_id = next(a['id'] for a in staff['arbitrators'] if a['name'] == 'Arbitrator')
    assert client.post(f"{API}/admin/disputes/{d['id']}/assign", headers=rc['h']['field'], json={'arbitrator_id': arb_id, 'version': d['version']}).status_code == 403
    assert client.post(f"{API}/admin/disputes/{d['id']}/assign", headers=rc['h']['reviewer'], json={'arbitrator_id': str(accounts['reviewer'].id), 'version': d['version']}).json()['error']['code'] == 'not_arbitrator'
    assigned = client.post(f"{API}/admin/disputes/{d['id']}/assign", headers=rc['h']['reviewer'], json={'arbitrator_id': arb_id, 'version': d['version']}).json()
    assert assigned['status'] == 'assigned' and told(db, 'assigned', cid)[0].recipient == 'arbitrator@reclaim.example.com'

    assert client.get(f'{API}/arbitration/disputes', headers=ha2).json()['items'] == []
    assert client.get(f"{API}/arbitration/disputes/{d['id']}", headers=ha2).status_code == 404
    assert client.get(f'{API}/admin/cases', headers=ha).status_code == 403                          # an arbitrator sees only their disputes
    seen = client.get(f"{API}/arbitration/disputes/{d['id']}", headers=ha).json()
    assert seen['reason'].startswith('Only half') and seen['reply'].startswith('The bank') and seen['agreed']['price'] == '1000.00'
    assert {f['kind'] for f in seen['job']['files']} == {'proof', 'evidence'} and '9820' not in str(seen['provider_account'])
    assert client.get(f"{API}/arbitration/disputes/{d['id']}/files/{seen['job']['files'][0]['id']}", headers=ha).status_code == 200
    too_much = client.post(f"{API}/arbitration/disputes/{d['id']}/decision", headers=ha, json={'provider_amount': '1500', 'decision': 'The provider did part of the work only.', 'version': seen['version']})
    assert too_much.json()['error']['code'] == 'amount_too_high'
    done = client.post(f"{API}/arbitration/disputes/{d['id']}/decision", headers=ha, json={'provider_amount': '400', 'decision': 'Part of the papers reached the bank; the provider is paid for that part.', 'version': seen['version']}).json()
    pay = done['job']['payment']
    assert done['status'] == 'decided' and (pay['status'], pay['provider_amount'], pay['commission'], pay['refund_amount']) == ('split', '360.00', '40.00', '600.00')
    after = client.get(f'{API}/portal/requests/{cid}', headers=hr).json()
    assert after['status'] == 'closed' and after['job']['completed_how'] == 'arbitration' and after['job']['dispute']['decision'].startswith('Part of')
    assert {n.recipient for n in told(db, 'decided', cid)} == {body['email'], 'individual8@people.example.in'}
    assert client.post(f"{API}/arbitration/disputes/{d['id']}/decision", headers=ha, json={'provider_amount': '0', 'decision': 'Trying to decide the same dispute again.', 'version': done['version']}).json()['error']['code'] == 'invalid_status'
