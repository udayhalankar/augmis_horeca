"""Password reset links: asked for by email, or made by RECLAIM staff."""
import re
import pytest
from datetime import timedelta
from sqlalchemy import select, update
from app.db.models import AuditEvent, PasswordReset, utcnow
from test_reclaim_registration import API, PASSWORD, decide, login, rc, register  # noqa: F401  (rc is a fixture)

RESET = '/api/v1/auth/password-reset'
NEW = 'Tango@2027x'


@pytest.fixture(autouse=True)
def reset_log(monkeypatch):
    """The migration run in conftest switches off loggers that already exist; this module's must be on to read the link."""
    from app.services import password_reset
    monkeypatch.setattr(password_reset.logger, 'disabled', False)


def token_from_log(caplog):
    lines = [r.getMessage() for r in caplog.records if 'Password reset link' in r.getMessage()]
    return re.search(r'/reset-password/([A-Za-z0-9_-]+)', lines[-1]).group(1) if lines else None


def test_asking_never_reveals_an_account_and_the_link_works_once(client, accounts, caplog, db):
    caplog.set_level('WARNING')
    known = client.post(f'{RESET}/request', json={'email': accounts['field'].email})
    unknown = client.post(f'{RESET}/request', json={'email': 'nobody-here@example.in'})
    assert known.status_code == unknown.status_code == 200 and known.json() == unknown.json()
    token = token_from_log(caplog); assert token
    _, old = login(client, accounts['field'].email, accounts['password'])
    assert client.get(f'{RESET}/{token}').json()['portal'] == 'horeca'
    assert client.post(f'{RESET}/complete', json={'token': token, 'password': 'weakpass'}).json()['error']['code'] == 'password_policy'
    assert client.post(f'{RESET}/complete', json={'token': token, 'password': NEW}).status_code == 200
    assert client.get('/api/v1/auth/me', headers=old).status_code == 401                      # signed out everywhere
    assert login(client, accounts['field'].email, accounts['password'])[0].status_code == 401
    assert login(client, accounts['field'].email, NEW)[0].status_code == 200
    assert client.post(f'{RESET}/complete', json={'token': token, 'password': 'Tango@2028x'}).json()['error']['code'] == 'reset_link_invalid'
    assert db.scalar(select(AuditEvent.id).where(AuditEvent.action == 'auth.password_reset', AuditEvent.actor_id == accounts['field'].id))
    assert db.scalar(select(PasswordReset.token_hash).where(PasswordReset.user_id == accounts['field'].id)) != token   # only the hash is kept


def test_links_expire_a_new_link_replaces_the_old_and_requests_are_limited(client, accounts, caplog, db):
    caplog.set_level('WARNING'); email = accounts['field'].email
    client.post(f'{RESET}/request', json={'email': email}); first = token_from_log(caplog)
    client.post(f'{RESET}/request', json={'email': email}); second = token_from_log(caplog)
    assert client.get(f'{RESET}/{first}').status_code == 404 and client.get(f'{RESET}/{second}').status_code == 200
    client.post(f'{RESET}/request', json={'email': email}); third = token_from_log(caplog)
    client.post(f'{RESET}/request', json={'email': email}); assert token_from_log(caplog) == third   # a fourth within the hour is not sent
    db.execute(update(PasswordReset).where(PasswordReset.user_id == accounts['field'].id).values(expires_at=utcnow() - timedelta(minutes=1))); db.commit()
    assert client.get(f'{RESET}/{third}').status_code == 404


def test_reclaim_staff_make_a_link_for_a_member(client, rc, accounts):
    body, h = register(client, rc)
    ident = client.get(f'{API}/portal/business', headers=h).json()['id']
    owner = next(x for x in client.get(f'{API}/admin/accounts/{ident}', headers=rc['h']['reviewer']).json()['members'] if x['role'] == 'owner')
    path = f'{API}/admin/accounts/{ident}/members/{owner["id"]}/reset-link'
    assert client.post(path, headers=rc['h']['field']).status_code == 403                       # not RECLAIM staff
    assert client.post(path, headers=h).json()['error']['code'] == 'reclaim_portal_only'       # nor the business itself
    made = client.post(path, headers=rc['h']['reviewer']).json()
    assert made['email'] == body['email'] and made['url'].endswith('?for=reclaim')
    token = made['url'].split('/reset-password/')[1].split('?')[0]
    assert client.get(f'{RESET}/{token}').json()['portal'] == 'reclaim'
    assert client.post(f'{RESET}/complete', json={'token': token, 'password': NEW}).json()['portal'] == 'reclaim'
    assert login(client, body['email'], NEW)[0].status_code == 200
