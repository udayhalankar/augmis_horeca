"""Read-only local Step 17 smoke test; credentials and tokens never leave configuration."""
import json,io,zipfile
from pathlib import Path
import httpx
from dotenv import dotenv_values

root=Path(__file__).resolve().parents[1]
config=dotenv_values(root/'.env',encoding='utf-8-sig')
credentials={'email':config.get('BOOTSTRAP_ADMIN_EMAIL','owner@nexahoreca.com'),'password':config['BOOTSTRAP_ADMIN_PASSWORD'],'client_name':'Local reporting verification'}
result={}
with httpx.Client(base_url='http://127.0.0.1:9001',timeout=30) as client:
    client.get('/api/v1/ready').raise_for_status()
    response=client.post('/api/v1/auth/login',json=credentials);response.raise_for_status();pair=response.json()
    try:
        headers={'Authorization':'Bearer '+pair['access_token']}
        for path in ('catalog','run/sales-orders','run/stock-ledger','export/sales-orders/csv','export/sales-orders/xlsx'):
            response=client.get('/api/v1/reports/'+path,headers=headers);response.raise_for_status();result['api_'+path]=response.status_code
    finally:client.post('/api/v1/auth/logout',json={'refresh_token':pair['refresh_token']}).raise_for_status()
with httpx.Client(base_url='http://127.0.0.1:4000',timeout=60) as client:
    headers={'Origin':config.get('APP_ORIGIN') or 'http://127.0.0.1:4000'}
    response=client.post('/api/auth/login',headers=headers,json=credentials);response.raise_for_status()
    try:
        for path in ('/reports','/api/reports/catalog','/api/reports/run/sales-orders','/api/reports/export/sales-orders/csv','/api/reports/export/sales-orders/xlsx'):
            response=client.get(path);response.raise_for_status();result['web_'+path]=response.status_code
            if path.endswith('/xlsx'):
                with zipfile.ZipFile(io.BytesIO(response.content)) as book:assert 'xl/worksheets/sheet2.xml' in book.namelist()
    finally:client.post('/api/auth/logout',headers=headers,json={}).raise_for_status()
(root/'artifacts/step17-live-check.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print('Reporting API9001 and web4000 checks passed; verification sessions signed out.')
