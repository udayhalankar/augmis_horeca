import uuid
from datetime import timedelta
import pytest
from sqlalchemy import select,text
from sqlalchemy.exc import DBAPIError
from app.db.models import AuditEvent,AuthSession,utcnow
from app.core.config import get_settings
from app.core.audit_context import identify
from app.masters.models import Uom
from app.masters.service import seed_company
from test_foundation import sign_in,header
from test_sales import sales


def test_database_audit_tracks_changes_actor_roles_ip_and_deactivation(client,accounts,db):
    owner=header(sign_in(client,accounts));company=accounts['owner'].company_id
    seed_company(db,company);db.commit()
    created=client.post('/api/v1/masters/uoms',headers=owner,json={'code':'AUD','name':'Audit unit'});assert created.status_code==200
    row=created.json();updated=client.put('/api/v1/masters/uoms/'+row['id'],headers=owner,json={**row['values'],'name':'Audited unit','is_active':False});assert updated.status_code==200
    events=client.get('/api/v1/admin/audit?entity_type=uoms&entity_id='+row['id'],headers=owner).json()['items']
    assert {e['action'] for e in events}>={'record.created','record.deactivated'}
    event=next(e for e in events if e['action']=='record.deactivated')
    assert event['actor_id']==str(accounts['owner'].id) and 'owner' in event['actor_roles']
    assert event['ip_address']=='testclient' and event['request_id']==updated.headers['x-request-id']
    assert event['before_data']['name']=='Audit unit' and event['after_data']['name']=='Audited unit'
    other=header(sign_in(client,accounts,'other'))
    assert client.get('/api/v1/admin/audit?entity_type=uoms&entity_id='+row['id'],headers=other).json()['total']==0
    assert client.get('/api/v1/admin/audit',headers=header(sign_in(client,accounts,'field'))).status_code==403


def test_audit_and_business_records_cannot_be_deleted_even_by_bulk_sql(client,accounts,db):
    owner=header(sign_in(client,accounts));seed_company(db,accounts['owner'].company_id);db.commit()
    unit=db.scalar(select(Uom).where(Uom.company_id==accounts['owner'].company_id));event=db.scalar(select(AuditEvent).where(AuditEvent.company_id==accounts['owner'].company_id))
    for sql,ident in [('DELETE FROM uoms WHERE id=:id',unit.id),('DELETE FROM audit_events WHERE id=:id',event.id),("UPDATE audit_events SET action='tampered' WHERE id=:id",event.id)]:
        with pytest.raises(DBAPIError):
            with db.begin_nested():db.execute(text(sql),{'id':ident})
    result=client.get('/api/v1/security/controls',headers=owner).json()
    assert result['audit_immutable'] and 'sales_orders' in result['retained_tables'] and 'procurement_documents' in result['audited_tables']


def test_nested_credentials_and_bank_data_are_redacted(client,accounts,db):
    owner=header(sign_in(client,accounts))
    db.add(AuditEvent(company_id=accounts['owner'].company_id,actor_id=accounts['owner'].id,action='test.redaction',request_id=str(uuid.uuid4()),after_data={'nested':[{'password':'NEVER-STORE','refresh_token':'SECRET','bank_account':'123456','name':'Visible'}]}));db.commit()
    value=client.get('/api/v1/admin/audit?q=test.redaction',headers=owner).json()['items'][0]['after_data']['nested'][0]
    assert value=={'password':'[redacted]','refresh_token':'[redacted]','bank_account':'[redacted]','name':'Visible'}


def test_session_ownership_company_boundaries_and_immediate_revocation(client,accounts):
    first=sign_in(client,accounts);second=sign_in(client,accounts)
    rows=client.get('/api/v1/security/sessions',headers=header(first));assert rows.status_code==200 and len(rows.json())==2
    assert 'token' not in rows.text
    import jwt
    sid=jwt.decode(second['access_token'],options={'verify_signature':False})['sid']
    field=header(sign_in(client,accounts,'field'));other=header(sign_in(client,accounts,'other'))
    assert client.get('/api/v1/security/sessions?user_id='+str(accounts['owner'].id),headers=field).status_code==403
    assert client.post('/api/v1/security/sessions/'+sid+'/revoke',headers=field,json={}).status_code==403
    assert client.post('/api/v1/security/sessions/'+sid+'/revoke',headers=other,json={}).status_code==404
    assert client.post('/api/v1/security/sessions/'+sid+'/revoke',headers=header(first),json={}).status_code==200
    assert client.get('/api/v1/auth/me',headers=header(second)).status_code==401
    assert client.post('/api/v1/auth/refresh',json={'refresh_token':second['refresh_token']}).status_code==401
    assert client.get('/api/v1/auth/me',headers=header(first)).status_code==200


def test_password_change_enforces_policy_and_revokes_all_devices(client,accounts):
    first=sign_in(client,accounts);second=sign_in(client,accounts);h=header(first)
    assert client.post('/api/v1/security/password',headers=h,json={'current_password':'wrong','new_password':'A changed secure password 2026!'}).status_code==400
    assert client.post('/api/v1/security/password',headers=h,json={'current_password':accounts['password'],'new_password':'aaaaaaaaaaaaaaaaaaaa'}).status_code==422
    changed='A changed secure password 2026!'
    result=client.post('/api/v1/security/password',headers=h,json={'current_password':accounts['password'],'new_password':changed});assert result.status_code==200
    assert client.get('/api/v1/auth/me',headers=header(second)).status_code==401
    assert client.get('/api/v1/auth/me',headers=h).status_code==401
    assert client.post('/api/v1/auth/login',json={'email':accounts['owner'].email,'password':changed}).status_code==200
    assert changed not in result.text


def test_idle_and_absolute_expiry_are_enforced_for_access_and_refresh(client,accounts,db):
    pair=sign_in(client,accounts);session=db.scalar(select(AuthSession).where(AuthSession.user_id==accounts['owner'].id))
    session.last_seen_at=utcnow()-timedelta(minutes=get_settings().session_idle_minutes+1);db.commit()
    assert client.get('/api/v1/auth/me',headers=header(pair)).status_code==401
    assert client.post('/api/v1/auth/refresh',json={'refresh_token':pair['refresh_token']}).status_code==401
    pair=sign_in(client,accounts);session=db.scalar(select(AuthSession).where(AuthSession.user_id==accounts['owner'].id).order_by(AuthSession.created_at.desc()))
    session.expires_at=utcnow()-timedelta(seconds=1);db.commit()
    assert client.get('/api/v1/auth/me',headers=header(pair)).status_code==401


def test_sensitive_endpoint_rate_limit_returns_retry_header(client,accounts,monkeypatch):
    from app.business_controls import limits
    monkeypatch.setattr(limits,'consume',lambda *args:False)
    result=client.post('/api/v1/auth/login',json={'email':accounts['owner'].email,'password':accounts['password']})
    assert result.status_code==429 and result.headers['retry-after']=='60'
    assert 'password' not in result.text and result.json()['error']['code']=='rate_limited'


def test_rate_limit_is_shared_and_atomic(engine):
    from app.business_controls.limits import consume
    identity='rate-test-'+str(uuid.uuid4())
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=6) as pool:results=list(pool.map(lambda _:consume(identity,3),range(8)))
    assert sum(results)==3


def test_read_activity_extends_idle_window_without_extending_absolute_expiry(client,accounts,db):
    pair=sign_in(client,accounts);session=db.scalar(select(AuthSession).where(AuthSession.user_id==accounts['owner'].id));expiry=session.expires_at
    session.last_seen_at=utcnow()-timedelta(minutes=2);db.commit()
    assert client.get('/api/v1/security/policy',headers=header(pair)).status_code==200
    db.refresh(session);assert session.last_seen_at>utcnow()-timedelta(seconds=10) and session.expires_at==expiry


def test_passive_auth_and_token_refresh_do_not_keep_abandoned_sessions_alive(client,accounts,db):
    pair=sign_in(client,accounts);session=db.scalar(select(AuthSession).where(AuthSession.user_id==accounts['owner'].id));seen=utcnow()-timedelta(minutes=2)
    session.last_seen_at=seen;db.commit()
    assert client.get('/api/v1/auth/me',headers=header(pair)).status_code==200
    assert client.post('/api/v1/auth/refresh',json={'refresh_token':pair['refresh_token']}).status_code==200
    db.refresh(session);assert session.last_seen_at==seen


def test_confirmed_order_lines_cannot_be_deleted_even_with_bulk_sql(client,sales,db):
    from test_sales import body,action
    result=client.post('/api/v1/sales/orders',headers=sales['owner'],json=body(sales));assert result.status_code==200
    order=action(client,sales,result.json(),'confirm',actor='owner')
    with pytest.raises(DBAPIError):
        with db.begin_nested():db.execute(text('DELETE FROM sales_order_lines WHERE order_id=:id'),{'id':uuid.UUID(order['id'])})


def test_audit_display_names_are_resolved_without_cross_company_lookup(client,accounts,db):
    owner=header(sign_in(client,accounts))
    own=Uom(company_id=accounts['owner'].company_id,code='REF-OWN',name='Own unit')
    other=Uom(company_id=accounts['other'].company_id,code='REF-OTHER',name='Private other-company unit')
    db.add_all([own,other]);db.flush()
    row=AuditEvent(company_id=accounts['owner'].company_id,actor_id=accounts['owner'].id,action='test.readable',request_id=str(uuid.uuid4()),before_data={'uom_id':str(other.id)},after_data={'uom_id':str(own.id),'role_ids':[str(accounts['owner'].roles[0].id)],'permissions':['masters.products.view']})
    db.add(row);db.commit()
    result=client.get('/api/v1/admin/audit?q=test.readable',headers=owner);assert result.status_code==200
    event=result.json()['items'][0]
    assert event['actor_name']=='Test Owner' and event['reference_labels'][str(own.id)]=='REF-OWN — Own unit'
    assert str(other.id) not in event['reference_labels'] and 'Private other-company unit' not in result.text
    assert event['before_data']['uom_id']==str(other.id) and event['after_data']['uom_id']==str(own.id)
    assert event['reference_labels']['masters.products.view']
