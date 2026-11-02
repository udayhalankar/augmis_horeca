"""Read-only procurement verification for this project's API9001/web4000."""
import json
from pathlib import Path
import httpx
from dotenv import dotenv_values

root=Path(__file__).resolve().parents[1]
values=dotenv_values(root/'.env',encoding='utf-8-sig')
credentials={'email':values.get('BOOTSTRAP_ADMIN_EMAIL','owner@nexahoreca.com'),'password':values['BOOTSTRAP_ADMIN_PASSWORD'],'client_name':'Local procurement verification'}
result={}
with httpx.Client(base_url='http://127.0.0.1:9001',timeout=45) as client:
    client.get('/api/v1/ready').raise_for_status()
    response=client.post('/api/v1/auth/login',json=credentials);response.raise_for_status();pair=response.json()
    try:
        headers={'Authorization':'Bearer '+pair['access_token']}
        for path in ('catalog','requirements','documents/requisitions','documents/rfqs','documents/purchase-orders','documents/invoices','documents/payments','receipts','performance','access'):
            response=client.get('/api/v1/srm/'+path,headers=headers);response.raise_for_status();result[path]=response.status_code
        result['owner_not_supplier']=client.get('/api/v1/supplier/me',headers=headers).status_code==403
    finally:client.post('/api/v1/auth/logout',json={'refresh_token':pair['refresh_token']}).raise_for_status()
with httpx.Client(base_url='http://127.0.0.1:4000',timeout=60) as client:
    headers={'Origin':values.get('APP_ORIGIN') or 'http://127.0.0.1:4000'}
    response=client.post('/api/auth/login',headers=headers,json=credentials);response.raise_for_status()
    try:
        assert 'access_token' not in response.json()
        for path in ('/procurement','/supplier','/api/srm/catalog','/api/srm/requirements','/api/srm/documents/purchase-orders'):
            response=client.get(path);response.raise_for_status();result[path]=response.status_code
    finally:client.post('/api/auth/logout',headers=headers).raise_for_status()
assert result['owner_not_supplier']
print(json.dumps(result))
