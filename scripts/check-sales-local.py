"""Read-only Step 5 checks on this project's existing API9001/web4000 services."""
import json
from pathlib import Path
import httpx
from dotenv import dotenv_values
root = Path(__file__).resolve().parents[1]
settings = dotenv_values(root / '.env', encoding='utf-8-sig')
credentials = {'email':settings.get('BOOTSTRAP_ADMIN_EMAIL', 'owner@nexahoreca.com'), 'password':settings['BOOTSTRAP_ADMIN_PASSWORD'], 'client_name':'Local sales verification'}
result = {}
with httpx.Client(base_url='http://127.0.0.1:9001', timeout=30) as client:
    ready = client.get('/api/v1/ready'); ready.raise_for_status(); result['api_ready'] = ready.status_code
    response = client.post('/api/v1/auth/login', json=credentials); response.raise_for_status(); pair = response.json()
    try:
        headers = {'Authorization':'Bearer '+pair['access_token']}
        for path in ('catalog','overview','quotations','orders','approvals','credit-positions','repeat-profiles','repeat/reminders'):
            response = client.get('/api/v1/sales/'+path, headers=headers); response.raise_for_status(); result[path] = response.status_code
    finally: client.post('/api/v1/auth/logout', json={'refresh_token':pair['refresh_token']}).raise_for_status()
with httpx.Client(base_url='http://127.0.0.1:4000', timeout=60) as client:
    headers = {'Origin':settings.get('APP_ORIGIN') or 'http://127.0.0.1:4000'}
    response = client.post('/api/auth/login', json=credentials, headers=headers); response.raise_for_status()
    try:
        assert 'access_token' not in response.json()
        for path in ('/sales','/api/sales/catalog','/api/sales/overview'):
            response = client.get(path); response.raise_for_status(); result['browser'+path] = response.status_code
    finally: client.post('/api/auth/logout', headers=headers).raise_for_status()
print(json.dumps(result))
