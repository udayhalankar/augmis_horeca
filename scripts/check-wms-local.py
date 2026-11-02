"""Read-only WMS checks on project API9001/web4000; credentials never printed."""
import json
from pathlib import Path
import httpx
from dotenv import dotenv_values

root = Path(__file__).resolve().parents[1]
settings = dotenv_values(root/'.env',encoding='utf-8-sig')
credentials = {'email':settings.get('BOOTSTRAP_ADMIN_EMAIL','owner@nexahoreca.com'),
    'password':settings['BOOTSTRAP_ADMIN_PASSWORD'],'client_name':'Local WMS verification'}
result = {}
with httpx.Client(base_url='http://127.0.0.1:9001',timeout=30) as client:
    client.get('/api/v1/ready').raise_for_status()
    response = client.post('/api/v1/auth/login',json=credentials); response.raise_for_status(); pair = response.json()
    try:
        headers = {'Authorization':'Bearer '+pair['access_token']}
        for path in ('catalog','balances','ledger','operations','orders','requirements','lookups/bins'):
            response = client.get('/api/v1/wms/'+path,headers=headers); response.raise_for_status(); result[path] = response.status_code
        result['permissions_ready'] = any(row['can_manage'] for row in client.get('/api/v1/wms/catalog',headers=headers).json())
    finally: client.post('/api/v1/auth/logout',json={'refresh_token':pair['refresh_token']}).raise_for_status()
with httpx.Client(base_url='http://127.0.0.1:4000',timeout=60) as client:
    headers = {'Origin':settings.get('APP_ORIGIN') or 'http://127.0.0.1:4000'}
    response = client.post('/api/auth/login',json=credentials,headers=headers); response.raise_for_status()
    try:
        assert 'access_token' not in response.json()
        for path in ('/wms','/api/wms/catalog','/api/wms/balances','/api/wms/ledger'):
            response = client.get(path); response.raise_for_status(); result[path] = response.status_code
    finally: client.post('/api/auth/logout',headers=headers).raise_for_status()
assert result['permissions_ready']
print(json.dumps(result))
