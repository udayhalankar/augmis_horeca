"""Read-only CRM checks against this project's running local services.

Uses the existing bootstrap credentials in .env without printing them. Login and
logout are the only writes. Business data is not created or modified.
"""
import json
from pathlib import Path
import httpx
from dotenv import dotenv_values

root = Path(__file__).resolve().parents[1]
settings = dotenv_values(root / '.env', encoding='utf-8-sig')
credentials = {'email': settings.get('BOOTSTRAP_ADMIN_EMAIL', 'owner@nexahoreca.com'), 'password': settings['BOOTSTRAP_ADMIN_PASSWORD'], 'client_name': 'Local CRM verification'}
result = {}
with httpx.Client(base_url='http://127.0.0.1:9001', timeout=20) as client:
    ready = client.get('/api/v1/ready'); ready.raise_for_status()
    result['api_ready'] = ready.status_code
    login = client.post('/api/v1/auth/login', json=credentials); login.raise_for_status()
    pair = login.json()
    try:
        headers = {'Authorization': 'Bearer ' + pair['access_token']}
        catalog = client.get('/api/v1/crm/catalog', headers=headers); catalog.raise_for_status()
        dashboard = client.get('/api/v1/crm/dashboard', headers=headers); dashboard.raise_for_status()
        field = client.get('/api/v1/crm/field-state', headers=headers); field.raise_for_status()
        result.update(crm_sections=len(catalog.json()), dashboard=dashboard.status_code, field_state=field.status_code,
                      financial_actuals_unavailable=dashboard.json()['sales'] is None and dashboard.json()['collections'] is None)
    finally:
        client.post('/api/v1/auth/logout', json={'refresh_token': pair['refresh_token']}).raise_for_status()
with httpx.Client(base_url='http://127.0.0.1:4000', timeout=30) as client:
    origin = settings.get('APP_ORIGIN') or 'http://127.0.0.1:4000'
    login = client.post('/api/auth/login', json=credentials, headers={'Origin': origin}); login.raise_for_status()
    try:
        assert 'access_token' not in login.json()
        catalog = client.get('/api/crm/catalog'); catalog.raise_for_status()
        page = client.get('/crm'); page.raise_for_status()
        result.update(browser_crm=page.status_code, browser_proxy=catalog.status_code, http_only_session='HttpOnly' in login.headers.get('set-cookie', ''))
    finally:
        client.post('/api/auth/logout', headers={'Origin': origin}).raise_for_status()
print(json.dumps(result))

