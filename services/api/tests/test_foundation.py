import uuid
from datetime import timedelta

import jwt
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import AuditEvent, AuthSession, RefreshToken, Role, SyncOperation, utcnow


def sign_in(client, accounts, key='owner'):
    response = client.post('/api/v1/auth/login', json={'email': accounts[key].email, 'password': accounts['password'], 'client_name': 'Foundation test'})
    assert response.status_code == 200, response.text
    return response.json()


def header(pair):
    return {'Authorization': f"Bearer {pair['access_token']}"}


def note(actor, text='Test work note', client_id=None):
    return {'client_id': client_id or str(uuid.uuid4()), 'user_id': str(actor.id), 'company_id': str(actor.company_id), 'operation_type': 'platform.note',
            'client_created_at': '2026-10-28T12:00:00Z', 'payload': {'text': text}}


def test_liveness_readiness_and_request_id(client):
    response = client.get('/api/v1/health')
    assert response.json()['status'] == 'ok'
    uuid.UUID(response.headers['x-request-id'])
    assert client.get('/api/v1/ready').json()['database'] == 'connected'
    assert client.get('/docs').status_code == 200


def test_login_and_database_permissions(client, accounts):
    pair = sign_in(client, accounts)
    response = client.get('/api/v1/auth/me', headers=header(pair))
    assert response.status_code == 200
    assert response.json()['roles'] == ['owner']
    assert 'platform.users.view' in response.json()['permissions']
    assert 'password_hash' not in response.text
    assert 'no-store' in response.headers['cache-control']


def test_wrong_credentials_and_validation_do_not_echo_password(client, accounts):
    secret = 'NEVER-ECHO-THIS-PASSWORD'
    response = client.post('/api/v1/auth/login', json={'email': accounts['owner'].email, 'password': secret})
    assert response.status_code == 401
    assert response.json()['error']['code'] == 'invalid_credentials'
    assert secret not in response.text
    response = client.post('/api/v1/auth/login', json={'email': 'invalid', 'password': secret})
    assert response.status_code == 422
    assert secret not in response.text


def test_login_throttle_survives_separate_requests(client, accounts):
    data = {'email': accounts['field'].email, 'password': 'incorrect-password'}
    for _ in range(5):
        assert client.post('/api/v1/auth/login', json=data).status_code == 401
    assert client.post('/api/v1/auth/login', json={**data, 'password': accounts['password']}).status_code == 429


def test_unauthenticated_and_forged_jwt_are_rejected(client):
    assert client.get('/api/v1/platform/users').status_code == 401
    assert client.get('/api/v1/auth/me', headers={'Authorization': 'Bearer invalid'}).status_code == 401


def test_backend_denies_module_and_admin_access(client, accounts):
    pair = sign_in(client, accounts, 'field')
    assert client.get('/api/v1/platform/users', headers=header(pair)).status_code == 403
    assert client.get('/api/v1/platform/roles', headers=header(pair)).status_code == 403
    assert client.get('/api/v1/platform/modules/finance', headers=header(pair)).status_code == 403
    assert client.get('/api/v1/platform/modules/crm', headers=header(pair)).status_code == 200
    overview = client.get('/api/v1/platform/overview', headers=header(pair)).json()
    assert {module['id'] for module in overview['modules']} == {'crm', 'sales', 'masters', 'approvals', 'work', 'documents', 'reports'}


def test_company_user_lists_are_isolated(client, accounts):
    pair = sign_in(client, accounts)
    result = client.get('/api/v1/platform/users', headers=header(pair)).json()
    assert {user['email'] for user in result} == {accounts['owner'].email, accounts['field'].email}


def test_refresh_rotation_and_reuse_revoke_family(client, accounts, db):
    pair = sign_in(client, accounts)
    rotated = client.post('/api/v1/auth/refresh', json={'refresh_token': pair['refresh_token']})
    assert rotated.status_code == 200
    assert rotated.json()['refresh_token'] != pair['refresh_token']
    assert client.post('/api/v1/auth/refresh', json={'refresh_token': pair['refresh_token']}).status_code == 401
    assert client.get('/api/v1/auth/me', headers=header(rotated.json())).status_code == 401
    assert client.post('/api/v1/auth/refresh', json={'refresh_token': rotated.json()['refresh_token']}).status_code == 401
    hashes = db.scalars(select(RefreshToken.token_hash)).all()
    assert pair['refresh_token'] not in hashes
    assert all(len(value) == 64 for value in hashes)
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == 'auth.refresh_reuse')) is not None


def test_logout_revokes_access_and_refresh(client, accounts):
    pair = sign_in(client, accounts)
    assert client.post('/api/v1/auth/logout', json={'refresh_token': pair['refresh_token']}).status_code == 204
    assert client.get('/api/v1/auth/me', headers=header(pair)).status_code == 401
    assert client.post('/api/v1/auth/refresh', json={'refresh_token': pair['refresh_token']}).status_code == 401


def test_expired_or_wrong_audience_jwt_rejected(client, accounts):
    pair = sign_in(client, accounts)
    settings = get_settings()
    claims = jwt.decode(pair['access_token'], settings.jwt_secret, algorithms=['HS256'], audience=settings.jwt_audience, issuer=settings.jwt_issuer)
    expired = jwt.encode({**claims, 'exp': utcnow() - timedelta(seconds=10)}, settings.jwt_secret, algorithm='HS256')
    wrong_audience = jwt.encode({**claims, 'aud': 'another-app'}, settings.jwt_secret, algorithm='HS256')
    for token in (expired, wrong_audience):
        assert client.get('/api/v1/auth/me', headers={'Authorization': f'Bearer {token}'}).status_code == 401


def test_disabled_user_and_live_role_changes_take_effect(client, accounts, db):
    pair = sign_in(client, accounts)
    accounts['owner'].roles = [db.scalar(select(Role).where(Role.code == 'sales_executive'))]
    db.commit()
    assert client.get('/api/v1/platform/users', headers=header(pair)).status_code == 403
    accounts['owner'].is_active = False
    db.commit()
    assert client.get('/api/v1/auth/me', headers=header(pair)).status_code == 401
    assert client.post('/api/v1/auth/refresh', json={'refresh_token': pair['refresh_token']}).status_code == 401


def test_expired_session_rejected(client, accounts, db):
    pair = sign_in(client, accounts)
    session = db.scalar(select(AuthSession).where(AuthSession.user_id == accounts['owner'].id))
    session.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    assert client.get('/api/v1/auth/me', headers=header(pair)).status_code == 401


def test_sync_retry_is_idempotent_and_conflicts_are_explicit(client, accounts, db):
    pair = sign_in(client, accounts)
    operation = note(accounts['owner'])
    first = client.post('/api/v1/sync/operations', json=operation, headers=header(pair))
    assert first.status_code == 200, first.text
    again = client.post('/api/v1/sync/operations', json=operation, headers=header(pair))
    assert again.json()['status'] == 'duplicate'
    assert first.json()['id'] == again.json()['id']
    changed = {**operation, 'payload': {'text': 'Changed content'}}
    assert client.post('/api/v1/sync/operations', json=changed, headers=header(pair)).status_code == 409
    assert len(db.scalars(select(SyncOperation).where(SyncOperation.company_id == accounts['owner'].company_id)).all()) == 1


def test_sync_notes_are_user_and_company_scoped(client, accounts):
    pair = sign_in(client, accounts)
    assert client.post('/api/v1/sync/operations', json=note(accounts['owner']), headers=header(pair)).status_code == 200
    assert len(client.get('/api/v1/sync/notes', headers=header(pair)).json()) == 1
    for key in ('field', 'other'):
        another = sign_in(client, accounts, key)
        assert client.get('/api/v1/sync/notes', headers=header(another)).json() == []


def test_sync_validates_payload_type_size_and_timezone(client, accounts):
    pair = sign_in(client, accounts)
    for operation in [note(accounts['owner'], ' '), note(accounts['owner'], 'x' * 2001), {**note(accounts['owner']), 'operation_type': 'sales_order.confirm'},
                      {**note(accounts['owner']), 'client_created_at': '2026-10-28T12:00:00'}]:
        assert client.post('/api/v1/sync/operations', json=operation, headers=header(pair)).status_code == 422


def test_read_only_role_cannot_sync(client, accounts, db):
    accounts['field'].roles = [db.scalar(select(Role).where(Role.code == 'auditor'))]
    db.commit()
    pair = sign_in(client, accounts, 'field')
    assert client.post('/api/v1/sync/operations', json=note(accounts['field']), headers=header(pair)).status_code == 403


def test_stale_queue_cannot_be_submitted_under_another_account(client, accounts):
    pair = sign_in(client, accounts, 'field')
    response = client.post('/api/v1/sync/operations', json=note(accounts['owner']), headers=header(pair))
    assert response.status_code == 409
    assert response.json()['error']['code'] == 'sync_account_changed'
    assert client.get('/api/v1/sync/notes', headers=header(pair)).json() == []


def test_cors_allows_only_configured_browser_origins(client):
    allowed = client.options('/api/v1/auth/login', headers={'Origin': 'http://127.0.0.1:4000', 'Access-Control-Request-Method': 'POST'})
    assert allowed.headers['access-control-allow-origin'] == 'http://127.0.0.1:4000'
    denied = client.get('/api/v1/health', headers={'Origin': 'https://untrusted.example'})
    assert 'access-control-allow-origin' not in denied.headers
