"""Read-only local Step 16 smoke test; credentials and tokens never leave configuration."""
import json
from pathlib import Path
import httpx
from dotenv import dotenv_values

root=Path(__file__).resolve().parents[1]
config=dotenv_values(root/'.env',encoding='utf-8-sig')
credentials={'email':config.get('BOOTSTRAP_ADMIN_EMAIL','owner@nexahoreca.com'),'password':config['BOOTSTRAP_ADMIN_PASSWORD'],'client_name':'Local control tower verification'}
result={}
with httpx.Client(base_url='http://127.0.0.1:9001',timeout=30) as client:
    client.get('/api/v1/ready').raise_for_status()
    response=client.post('/api/v1/auth/login',json=credentials);response.raise_for_status();pair=response.json()
    try:
        headers={'Authorization':'Bearer '+pair['access_token']}
        for path in ('report','evidence/revenue','evidence/orders'):
            response=client.get('/api/v1/control-tower/'+path,headers=headers);response.raise_for_status();result['api_'+path]=response.status_code
    finally:client.post('/api/v1/auth/logout',json={'refresh_token':pair['refresh_token']}).raise_for_status()
with httpx.Client(base_url='http://127.0.0.1:4000',timeout=60) as client:
    headers={'Origin':config.get('APP_ORIGIN') or 'http://127.0.0.1:4000'}
    response=client.post('/api/auth/login',headers=headers,json=credentials);response.raise_for_status()
    try:
        for path in ('/control-tower','/api/control-tower/report','/api/control-tower/evidence/revenue'):
            response=client.get(path);response.raise_for_status();result['web_'+path]=response.status_code
    finally:client.post('/api/auth/logout',headers=headers,json={}).raise_for_status()
(root/'artifacts/step16-live-check.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print('Control Tower API9001 and web4000 checks passed; verification sessions signed out.')
