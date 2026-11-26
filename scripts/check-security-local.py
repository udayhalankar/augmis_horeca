"""Local Step 18 verification; only its own short-lived sessions are changed."""
from pathlib import Path
import httpx
from dotenv import dotenv_values
root=Path(__file__).resolve().parents[1]
config=dotenv_values(root/'.env',encoding='utf-8-sig')
credentials={'email':config.get('BOOTSTRAP_ADMIN_EMAIL','owner@nexahoreca.com'),'password':config['BOOTSTRAP_ADMIN_PASSWORD'],'client_name':'Step 18 security verification'}
with httpx.Client(base_url='http://127.0.0.1:9001',timeout=30) as client:
    client.get('/api/v1/ready').raise_for_status()
    response=client.post('/api/v1/auth/login',json=credentials);response.raise_for_status();pair=response.json()
    try:
        headers={'Authorization':'Bearer '+pair['access_token']}
        policy=client.get('/api/v1/security/policy',headers=headers);policy.raise_for_status();assert policy.json()['password_min_length']==15
        controls=client.get('/api/v1/security/controls',headers=headers);controls.raise_for_status();data=controls.json();assert data['audit_immutable'] and 'sales_orders' in data['retained_tables'] and data['latest_backup_at']
        sessions=client.get('/api/v1/security/sessions',headers=headers);sessions.raise_for_status();own=next(s for s in sessions.json() if s['client_name']==credentials['client_name'])
        audit=client.get('/api/v1/admin/audit?q=auth.login',headers=headers);audit.raise_for_status();assert any(e.get('actor_name') and 'owner' in e['actor_roles'] and e['ip_address'] for e in audit.json()['items'])
        client.post('/api/v1/security/sessions/'+own['id']+'/revoke',headers=headers,json={}).raise_for_status()
        assert client.get('/api/v1/auth/me',headers=headers).status_code==401
        print(f"Live API: {len(data['audited_tables'])} audited tables, {len(data['retained_tables'])} retained tables, immutable audit and immediate session revocation verified.")
    finally:client.post('/api/v1/auth/logout',json={'refresh_token':pair['refresh_token']}).raise_for_status()
with httpx.Client(base_url='http://127.0.0.1:4000',timeout=60) as client:
    headers={'Origin':config.get('APP_ORIGIN') or 'http://127.0.0.1:4000'}
    client.post('/api/auth/login',headers=headers,json=credentials).raise_for_status()
    try:
        for path in ('/admin/security','/api/security/policy','/api/security/sessions','/api/security/controls','/api/admin/audit'):
            response=client.get(path);response.raise_for_status()
    finally:client.post('/api/auth/logout',headers=headers,json={}).raise_for_status()
print('Web4000 security proxy and audit checks passed; verification sessions signed out.')
