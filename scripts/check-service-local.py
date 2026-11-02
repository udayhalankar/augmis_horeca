"""Read-only Step 12 API/web smoke check. Login credentials never leave local configuration."""
import json
from pathlib import Path
import httpx
from dotenv import dotenv_values

root=Path(__file__).resolve().parents[1]
settings=dotenv_values(root/'.env',encoding='utf-8-sig')
credentials={'email':settings.get('BOOTSTRAP_ADMIN_EMAIL','owner@nexahoreca.com'),'password':settings['BOOTSTRAP_ADMIN_PASSWORD'],'client_name':'Local customer service verification'}
result={}
with httpx.Client(base_url='http://127.0.0.1:9001',timeout=30) as client:
    client.get('/api/v1/ready').raise_for_status()
    response=client.post('/api/v1/auth/login',json=credentials);response.raise_for_status();pair=response.json()
    try:
        headers={'Authorization':'Bearer '+pair['access_token']}
        for path in ('catalog','cases','dashboard','policy','lookups/orders'):
            response=client.get('/api/v1/service/'+path,headers=headers);response.raise_for_status();result['api_'+path]=response.status_code
    finally:client.post('/api/v1/auth/logout',json={'refresh_token':pair['refresh_token']}).raise_for_status()
with httpx.Client(base_url='http://127.0.0.1:4000',timeout=60) as client:
    headers={'Origin':settings.get('APP_ORIGIN') or 'http://127.0.0.1:4000'}
    response=client.post('/api/auth/login',headers=headers,json=credentials);response.raise_for_status()
    try:
        for path in ('/service','/api/service/catalog','/api/service/dashboard','/support/track'):
            response=client.get(path);response.raise_for_status();result['web_'+path]=response.status_code
    finally:client.post('/api/auth/logout',headers=headers,json={}).raise_for_status()
(root/'artifacts/step12-live-check.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print('Customer service API9001 and web4000 checks passed; verification sessions signed out.')
