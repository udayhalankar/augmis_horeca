"""RECLAIM notifications: who is told what, that nothing private leaks, and how email and WhatsApp are sent. Nothing real is sent."""
import json
import httpx
from sqlalchemy import select
from app.core.config import get_settings
from app.reclaim import models as m, notify
from test_reclaim_cases import case_form, post, respond
from test_reclaim_registration import API, approved_provider, register, rc  # noqa: F401  (rc is a fixture)


def told(db, event=None, case_id=None):
    q = select(m.Notification).order_by(m.Notification.created_at)
    if event: q = q.where(m.Notification.event == event)
    if case_id: q = q.where(m.Notification.case_id == case_id)
    return list(db.scalars(q))


def test_the_right_people_are_told_without_private_details(client, rc, db):
    body, hp, pid = approved_provider(client, rc, cities=('Pune',))
    far, hf, fid = approved_provider(client, rc, n=2, pan='ABCPK1234M', cities=('Nagpur',))
    requester, hr = register(client, rc, n=5)
    case = post(client, hr, rc)
    news = told(db, 'new_request', case['id'])
    assert [(n.recipient, n.channel) for n in news] == [(body['email'], 'email')]                 # Pune's provider; not Nagpur's, not the requester
    assert 'Shivaji Road' not in news[0].body and '9820011122' not in news[0].body and f"/reclaim-portal/work/{case['id']}" in news[0].body
    version = client.get(f"{API}/portal/requests/{case['id']}", headers=hr).json()['version']
    client.put(f"{API}/portal/requests/{case['id']}", headers=hr, json={**case_form(rc), 'version': version})
    assert len(told(db, 'new_request', case['id'])) == 1                                                # told once, even after a change
    respond(client, hp, case['id'], '750')
    [answer] = told(db, 'response', case['id'])
    assert answer.recipient == requester['email'] and '₹750' in answer.body and '#responses' in answer.body
    second, hs, sid = approved_provider(client, rc, n=3, pan='ABCPK1234N', cities=('Pune',))
    respond(client, hs, case['id'], '700')
    mine = client.get(f"{API}/portal/requests/{case['id']}", headers=hr).json()
    chosen = next(r for r in mine['responses'] if r['price'] == '750.00')
    client.post(f"{API}/portal/requests/{case['id']}/accept", headers=hr, json={'response_id': chosen['id'], 'version': mine['version']})
    client.post(f"{API}/portal/requests/{case['id']}/pay", headers=hr)
    assert [n.recipient for n in told(db, 'chosen', case['id'])] == [body['email']]
    assert [n.recipient for n in told(db, 'not_chosen', case['id'])] == [second['email']]


def test_whatsapp_only_for_people_who_opted_in_and_preferences_are_kept(client, rc, db):
    body, hp, pid = approved_provider(client, rc, cities=('Pune',))
    me = client.put(f'{API}/portal/notifications', headers=hp, json={'email': False, 'whatsapp': True}).json()
    assert me['notify_email'] is False and me['notify_whatsapp'] is True
    requester, hr = register(client, rc, n=6, notify_whatsapp=True)
    assert client.get(f'{API}/portal/business', headers=hr).json()['notify_whatsapp'] is True          # opted in when registering
    case = post(client, hr, rc)
    assert [(n.channel, n.recipient) for n in told(db, 'new_request', case['id'])] == [('whatsapp', '+919820012345')]


def test_sending_email_and_whatsapp(client, rc, db, monkeypatch):
    s = get_settings(); sent = []
    monkeypatch.setattr(s, 'mail_enabled', True); monkeypatch.setattr(s, 'mail_from_email', 'reclaim@nexa.example.in')
    monkeypatch.setattr(notify, 'submit', lambda message, settings: sent.append(message))
    body, hp, pid = approved_provider(client, rc, cities=('Pune',))
    client.put(f'{API}/portal/notifications', headers=hp, json={'email': True, 'whatsapp': True})
    requester, hr = register(client, rc, n=7)
    case = post(client, hr, rc)
    notify.send_pending(limit=10000, db=db)                                                                           # WhatsApp not set up: skipped, email sent
    rows = {n.channel: n for n in told(db, 'new_request', case['id'])}
    assert rows['email'].status == 'sent', rows['email'].last_error
    assert sent[0]['To'] == body['email'] and sent[0]['Subject'].startswith('New request')
    assert rows['whatsapp'].status == 'skipped' and 'not set up' in rows['whatsapp'].last_error
    calls = []
    def meta(request):
        calls.append(request); return httpx.Response(200, json={'messaging_product': 'whatsapp', 'messages': [{'id': 'wamid.TEST'}]})
    monkeypatch.setattr(s, 'whatsapp_access_token', 'test-token'); monkeypatch.setattr(s, 'whatsapp_phone_number_id', '1234567890')
    rows['whatsapp'].status = 'pending'; db.commit()
    notify.send_pending(limit=10000, db=db, transport=httpx.MockTransport(meta))
    payload = json.loads(calls[0].content)
    assert str(calls[0].url) == 'https://graph.facebook.com/v27.0/1234567890/messages' and calls[0].headers['Authorization'] == 'Bearer test-token'
    assert payload['to'] == '+919820012345' and payload['template']['name'] == 'reclaim_new_request'
    assert {p['parameter_name'] for p in payload['template']['components'][0]['parameters']} == {'service', 'city', 'date', 'budget', 'link'}
    def refused(request): return httpx.Response(400, json={'error': {'message': 'Template name does not exist in the translation'}})
    rows['whatsapp'].status = 'pending'; db.commit()
    for _ in range(notify.MAX_ATTEMPTS): notify.send_pending(limit=10000, db=db, transport=httpx.MockTransport(refused))
    db.refresh(rows['whatsapp'])
    assert rows['whatsapp'].status == 'failed' and 'Template name does not exist' in rows['whatsapp'].last_error   # retried, then given up and recorded
