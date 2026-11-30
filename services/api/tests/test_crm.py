import uuid
from datetime import timedelta
from decimal import Decimal
import pytest
from sqlalchemy import select
from app.crm import models as m
from app.db.models import User, utcnow
from app.masters import models as masters
from app.masters.service import seed_company
from test_foundation import sign_in, header

@pytest.fixture
def crm(client, accounts, db):
    seed_company(db, accounts['owner'].company_id)
    db.commit()
    owner, field, other = [header(sign_in(client, accounts, key)) for key in ('owner', 'field', 'other')]
    territory = client.post('/api/v1/masters/territories', headers=owner, json={'name': 'Central'}).json()
    client.post('/api/v1/crm/allocations', headers=owner, json={'territory_id': territory['id'], 'executive_id': str(accounts['field'].id)})
    today = client.get('/api/v1/crm/field-state', headers=field).json()['today']
    return dict(owner=owner, field=field, other=other, today=today, territory=territory['id'], executive=str(accounts['field'].id))


def create(client, crm, resource='prospects', **values):
    defaults = {'name': 'Test Restaurant', 'latitude': 12.9716, 'longitude': 77.5946} if resource == 'prospects' else {}
    response = client.post('/api/v1/crm/'+resource, headers=crm['owner'], json={**defaults, 'executive_id': crm['executive'], **values})
    assert response.status_code == 200, response.text
    return response.json()


def position(**values):
    return {'latitude': 12.9716, 'longitude': 77.5946, 'accuracy_metres': 8, 'captured_at': utcnow().isoformat(), **values}


def command(**values):
    return {'command_id': str(uuid.uuid4()), **values}


def start(client, crm):
    response = client.post('/api/v1/crm/attendance/start', headers=crm['field'], json=command(position=position()))
    assert response.status_code == 200, response.text
    return response.json()


def visit(client, crm, prospect):
    response = client.post('/api/v1/crm/visits/start', headers=crm['field'], json=command(prospect_id=prospect['id'], position=position()))
    assert response.status_code == 200, response.text
    return response.json()


def test_prospect_dedup_score_and_company_assignment_scope(client, crm):
    lead = create(client, crm, phone='+91 98765 43210', email='buyer@example.com', contact_name='Buyer', address='Main Street', territory_id=crm['territory'], interest='high', monthly_potential='100000')
    assert lead['facts']['score'] == 100
    duplicate = client.post('/api/v1/crm/prospects', headers=crm['owner'], json={'name': 'Different name', 'phone': '919876543210'})
    assert duplicate.status_code == 409
    assert client.get('/api/v1/crm/prospects/'+lead['id'], headers=crm['field']).status_code == 200
    assert client.get('/api/v1/crm/prospects/'+lead['id'], headers=crm['other']).status_code == 404
    own = create(client, crm, name='Owner private lead', executive_id=client.get('/api/v1/auth/me', headers=crm['owner']).json()['id'])
    assert client.get('/api/v1/crm/prospects/'+own['id'], headers=crm['field']).status_code == 404
    assert client.get('/api/v1/crm/lookups/prospects', headers=crm['field']).json()[0]['id'] == lead['id']


def test_field_cannot_forge_assignment_coordinates_or_manage_policy(client, crm):
    response = client.post('/api/v1/crm/prospects', headers=crm['field'], json={'name': 'Field lead', 'latitude': 0, 'longitude': 0})
    assert response.status_code == 403
    assert client.put('/api/v1/crm/policy', headers=crm['field'], json={}).status_code == 403
    assert client.post('/api/v1/crm/targets', headers=crm['field'], json={'starts_on': crm['today'], 'ends_on': crm['today']}).status_code == 403
    lead = create(client, crm)
    assert client.put('/api/v1/crm/prospects/'+lead['id'], headers=crm['owner'], json={**lead['values'], 'version': 999}).status_code == 409


def test_csv_preview_import_idempotency_and_in_batch_duplicates(client, crm):
    raw = 'name,phone,classification\nCafe One,9876543210,cafe\nCafe Duplicate,9876543210,cafe\nBad Entry,,invalid\n'
    response = client.post('/api/v1/crm/prospects/import-preview', headers=crm['owner'], files={'file': ('directory.csv', raw, 'text/csv')})
    assert response.status_code == 200, response.text
    rows = response.json()['rows']; assert rows[2]['error']
    payload = command(rows=[{**r['values'], 'executive_id': crm['executive']} for r in rows if r['values']])
    first = client.post('/api/v1/crm/prospects/import', headers=crm['owner'], json=payload)
    assert first.status_code == 200, first.text
    assert first.json()['created'] == 1 and first.json()['skipped_duplicates'] == 1
    assert client.post('/api/v1/crm/prospects/import', headers=crm['owner'], json=payload).json() == first.json()
    payload['rows'][0]['name'] = 'Changed replay'
    assert client.post('/api/v1/crm/prospects/import', headers=crm['owner'], json=payload).status_code == 409
    assert client.post('/api/v1/crm/prospects/import-preview', headers=crm['field'], files={'file': ('a.csv', raw)}).status_code == 403


def test_attendance_commands_use_server_clock_and_replay_safe(client, crm):
    payload = command(position=position())
    first = client.post('/api/v1/crm/attendance/start', headers=crm['field'], json=payload)
    assert first.status_code == 200, first.text
    assert client.post('/api/v1/crm/attendance/start', headers=crm['field'], json=payload).json() == first.json()
    assert client.post('/api/v1/crm/attendance/start', headers=crm['field'], json=command(position=position())).status_code == 409
    end = client.post('/api/v1/crm/attendance/end', headers=crm['field'], json=command(position=position()))
    assert end.status_code == 200 and end.json()['facts']['working_hours'] >= 0
    assert client.post('/api/v1/crm/attendance/start', headers=crm['field'], json=command(position=position())).status_code == 409

@pytest.mark.parametrize('fix,code', [({'captured_at': (utcnow()-timedelta(minutes=10)).isoformat()}, 'stale_position'),
    ({'captured_at': (utcnow()+timedelta(minutes=10)).isoformat()}, 'stale_position'), ({'accuracy_metres': 1000}, 'inaccurate_position')])
def test_bad_gps_rejected(client, crm, fix, code):
    response = client.post('/api/v1/crm/attendance/start', headers=crm['field'], json=command(position=position(**fix)))
    assert response.status_code == 422 and response.json()['error']['code'] == code


def test_visit_requires_day_reference_radius_and_finishes_with_followup(client, crm):
    lead = create(client, crm)
    payload = command(prospect_id=lead['id'], position=position())
    assert client.post('/api/v1/crm/visits/start', headers=crm['field'], json=payload).status_code == 409
    start(client, crm)
    missing = create(client, crm, name='Missing coordinates', latitude=None, longitude=None)
    assert client.post('/api/v1/crm/visits/start', headers=crm['field'], json=command(prospect_id=missing['id'], position=position())).status_code == 422
    far = client.post('/api/v1/crm/visits/start', headers=crm['field'], json=command(prospect_id=lead['id'], position=position(latitude=13.0)))
    assert far.status_code == 422 and far.json()['error']['code'] == 'outside_visit_radius'
    plan = create(client, crm, 'work-plans', prospect_id=lead['id'], title='First meeting', work_date=crm['today'], route_sequence=1)
    checked = client.post('/api/v1/crm/visits/start', headers=crm['field'], json=command(prospect_id=lead['id'], work_plan_id=plan['id'], position=position())).json()
    assert checked['facts']['distance_metres'] == 0
    assert client.post('/api/v1/crm/attendance/end', headers=crm['field'], json=command(position=position())).status_code == 409
    payload = command(version=checked['values']['version'], notes='Discussed supplies', outcome='interested', next_action='Call buyer', follow_up_date=crm['today'])
    finished = client.post('/api/v1/crm/visits/'+checked['id']+'/finish', headers=crm['field'], json=payload)
    assert finished.status_code == 200, finished.text
    assert finished.json()['facts']['ended_at']
    assert client.post('/api/v1/crm/visits/'+checked['id']+'/finish', headers=crm['field'], json=payload).json() == finished.json()
    plans = client.get('/api/v1/crm/work-plans', headers=crm['field']).json()['items']
    assert {p['values']['status'] for p in plans} == {'planned', 'completed'}
    response = client.post('/api/v1/crm/opportunities', headers=crm['field'], json={'prospect_id': lead['id'], 'visit_id': checked['id'], 'title': 'Monthly supplies', 'expected_value': '25000'})
    assert response.status_code == 200, response.text
    opportunity = response.json()
    assert Decimal(opportunity['values']['expected_value']) == 25000
    assert client.get('/api/v1/crm/visits?q=Test%20Restaurant', headers=crm['field']).json()['total'] == 1
    assert client.get('/api/v1/crm/work-plans?q=Test%20Restaurant', headers=crm['field']).json()['total'] == 2


def test_offline_note_replay_and_version_conflict(client, crm):
    lead = create(client, crm); start(client, crm); checked = visit(client, crm, lead)
    payload = command(version=1, notes='Saved from queued draft')
    url = '/api/v1/crm/visits/'+checked['id']+'/notes'
    saved = client.post(url, headers=crm['field'], json=payload)
    assert saved.status_code == 200
    assert client.post(url, headers=crm['field'], json=payload).json() == saved.json()
    assert client.post(url, headers=crm['field'], json=command(version=1, notes='Stale draft')).status_code == 409


def test_expense_submit_manager_approval_attachments_and_no_self_approval(client, crm, tmp_path, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), 'upload_dir', tmp_path)
    expense = create(client, crm, 'expenses', expense_date=crm['today'], amount='125.50', description='Taxi to customer')
    ident = expense['id']; url = '/api/v1/crm/expenses/'+ident
    uploaded = client.post(url+'/files', headers=crm['field'], files={'file': ('receipt.pdf', b'%PDF-1.4 test', 'application/pdf')})
    assert uploaded.status_code == 200, uploaded.text
    assert client.get(url+'/files/'+uploaded.json()['id'], headers=crm['other']).status_code == 404
    assert client.get(url+'/files/'+uploaded.json()['id'], headers=crm['owner']).content == b'%PDF-1.4 test'
    result = client.post(url+'/decision', headers=crm['field'], json=command(version=2, action='submit'))
    assert result.status_code == 200, result.text
    assert client.put(url, headers=crm['field'], json={**expense['values'], 'version': 3}).status_code == 409
    assert client.post(url+'/decision', headers=crm['field'], json=command(version=3, action='approve')).status_code == 403
    approved = client.post(url+'/decision', headers=crm['owner'], json=command(version=3, action='approve'))
    assert approved.status_code == 200 and approved.json()['facts']['status'] == 'approved'
    own = create(client, crm, 'expenses', executive_id=client.get('/api/v1/auth/me', headers=crm['owner']).json()['id'], expense_date=crm['today'], amount=1, description='Own expense')
    ownurl = '/api/v1/crm/expenses/'+own['id']+'/decision'
    assert client.post(ownurl, headers=crm['owner'], json=command(version=1, action='submit')).status_code == 200
    assert client.post(ownurl, headers=crm['owner'], json=command(version=2, action='approve')).json()['error']['code'] == 'self_approval'


def test_sampling_cost_snapshot_target_overlap_dashboard_and_conversion(client, crm, db):
    lead = create(client, crm, territory_id=crm['territory']); start(client, crm); checked = visit(client, crm, lead)
    assert client.post('/api/v1/crm/visits/'+checked['id']+'/finish', headers=crm['field'], json=command(version=1, notes='Qualified', outcome='interested')).status_code == 200
    uom = db.scalar(select(masters.Uom).where(masters.Uom.company_id == uuid.UUID(client.get('/api/v1/auth/me', headers=crm['owner']).json()['company_id'])))
    product = client.post('/api/v1/masters/products', headers=crm['owner'], json={'name': 'Sample product', 'uom_id': str(uom.id), 'purchase_uom_id': str(uom.id), 'sales_uom_id': str(uom.id), 'standard_cost': '12.50'}).json()
    opportunity = create(client, crm, 'opportunities', prospect_id=lead['id'], title='Monthly supplies', expected_value='10000', probability=60)
    sample = create(client, crm, 'samples', prospect_id=lead['id'], product_id=product['id'], quantity=2, outcome='converted', opportunity_id=opportunity['id'])
    assert Decimal(sample['facts']['sample_cost']) == 25 and sample['facts']['inventory_posted'] is False
    target = create(client, crm, 'targets', starts_on=crm['today'], ends_on=crm['today'], visit_target=2, new_account_target=1)
    assert target['facts']['visits_achieved'] == 1 and target['facts']['sales_achieved'] is None
    assert client.post('/api/v1/crm/targets', headers=crm['owner'], json=target['values']).status_code == 409
    customer = client.post('/api/v1/masters/customers', headers=crm['owner'], json={'name': 'Canonical Restaurant', 'legal_name': 'Canonical Restaurant', 'sales_executive_id': crm['executive'], 'territory_id': crm['territory']}).json()
    current = client.get('/api/v1/crm/prospects/'+lead['id'], headers=crm['field']).json()
    converted = client.post('/api/v1/crm/prospects/'+lead['id']+'/convert', headers=crm['field'], json=command(version=current['values']['version'], customer_id=customer['id']))
    assert converted.status_code == 200, converted.text
    assert converted.json()['facts']['customer_id'] == customer['id']
    updated_opportunity = client.get('/api/v1/crm/opportunities/'+opportunity['id'], headers=crm['field']).json()
    assert updated_opportunity['values']['customer_id'] == customer['id'] and updated_opportunity['values']['prospect_id'] is None
    dashboard = client.get('/api/v1/crm/dashboard', headers=crm['owner']).json()
    assert dashboard['completed_visits'] == 1 and dashboard['new_accounts'] == 1 and Decimal(dashboard['pipeline_value']) == 10000
    assert dashboard['sales'] is None and dashboard['collections'] is None
    assert client.get('/api/v1/crm/targets/'+target['id'], headers=crm['field']).json()['facts']['new_accounts_achieved'] == 1
    updated_sample = client.put('/api/v1/crm/samples/'+sample['id'], headers=crm['field'], json={**sample['values'], 'notes': 'Conversion confirmed after account creation'})
    assert updated_sample.status_code == 200, updated_sample.text
    assert Decimal(updated_sample.json()['facts']['sample_cost']) == 25
    other_uom = db.scalar(select(masters.Uom).where(masters.Uom.company_id == uom.company_id, masters.Uom.id != uom.id))
    product_change = {**product['values'], 'uom_id': str(other_uom.id)}
    assert client.put('/api/v1/masters/products/'+product['id'], headers=crm['owner'], json=product_change).status_code == 409


def test_reassignment_moves_open_pipeline_and_plans_without_changing_visit_history(client, crm, accounts, db):
    person = User(company_id=accounts['owner'].company_id, email='second@example.com', full_name='Second executive',
                  password_hash=accounts['field'].password_hash, roles=accounts['field'].roles)
    db.add(person); db.commit(); accounts['second'] = person
    second = header(sign_in(client, accounts, 'second'))
    lead = create(client, crm)
    plan = create(client, crm, 'work-plans', prospect_id=lead['id'], title='Future visit', work_date=crm['today'], route_sequence=1)
    opportunity = create(client, crm, 'opportunities', prospect_id=lead['id'], title='Pipeline')
    start(client, crm); checked = visit(client, crm, lead)
    payload = {'version': 1, 'executive_id': str(person.id), 'reason': 'Territory handover'}
    url = '/api/v1/crm/prospects/'+lead['id']+'/reassign'
    assert client.post(url, headers=crm['field'], json=payload).status_code == 403
    assert client.post(url, headers=crm['owner'], json=payload).status_code == 409
    assert client.post('/api/v1/crm/visits/'+checked['id']+'/finish', headers=crm['field'], json=command(version=1, notes='Completed handover visit', outcome='interested')).status_code == 200
    lead = client.get('/api/v1/crm/prospects/'+lead['id'], headers=crm['owner']).json(); payload['version'] = lead['values']['version']
    assert client.post(url, headers=crm['owner'], json=payload).status_code == 200
    assert client.get('/api/v1/crm/prospects/'+lead['id'], headers=crm['field']).status_code == 404
    for resource, ident in [('prospects', lead['id']), ('work-plans', plan['id']), ('opportunities', opportunity['id'])]:
        assert client.get('/api/v1/crm/'+resource+'/'+ident, headers=second).status_code == 200
    assert client.get('/api/v1/crm/visits/'+checked['id'], headers=crm['field']).status_code == 200
    assert client.get('/api/v1/crm/visits/'+checked['id'], headers=second).status_code == 404


def test_foreign_references_atomic_csv_and_customer_assignment_guard(client, crm, accounts, db):
    foreign = masters.Territory(company_id=accounts['other'].company_id, code='FOREIGN', name='Foreign territory')
    db.add(foreign); db.commit()
    payload = command(rows=[{'name': 'Valid row'}, {'name': 'Foreign reference row', 'territory_id': str(foreign.id)}])
    assert client.post('/api/v1/crm/prospects/import', headers=crm['owner'], json=payload).status_code == 404
    assert client.get('/api/v1/crm/prospects', headers=crm['owner']).json()['total'] == 0
    assert client.post('/api/v1/crm/prospects', headers=crm['owner'], json={'name': 'Wrong company executive', 'executive_id': str(accounts['other'].id)}).status_code == 404
    customer = client.post('/api/v1/masters/customers', headers=crm['owner'], json={'name': 'Owner customer', 'legal_name': 'Owner legal', 'sales_executive_id': str(accounts['owner'].id)}).json()
    assert client.put('/api/v1/masters/customers/'+customer['id'], headers=crm['field'], json={**customer['values'], 'sales_executive_id': crm['executive']}).status_code == 403
    assert client.post('/api/v1/crm/visits/start', headers=crm['field'], json=command(customer_id=customer['id'], position=position())).status_code == 409


def test_customer_visit_uses_manager_location_and_reassignment_waits_until_finished(client, crm, accounts):
    customer = client.post('/api/v1/masters/customers', headers=crm['owner'], json={'name': 'Located customer', 'legal_name': 'Located customer', 'sales_executive_id': crm['executive']}).json()
    create(client, crm, 'locations', customer_id=customer['id'], latitude=12.9716, longitude=77.5946)
    start(client, crm)
    checked = client.post('/api/v1/crm/visits/start', headers=crm['field'], json=command(customer_id=customer['id'], position=position()))
    assert checked.status_code == 200, checked.text
    assert client.put('/api/v1/masters/customers/'+customer['id'], headers=crm['owner'], json={**customer['values'], 'sales_executive_id': str(accounts['owner'].id)}).status_code == 409
    assert client.post('/api/v1/crm/visits/'+checked.json()['id']+'/finish', headers=crm['field'], json=command(version=1, notes='Customer visit', outcome='order_expected')).status_code == 200


def test_policy_version_and_allocation_revocation(client, crm):
    before = client.get('/api/v1/crm/policy', headers=crm['owner']).json()
    url = '/api/v1/crm/policy'
    assert client.put(url, headers=crm['owner'], json={**before, 'radius_metres': 100}).status_code == 200
    assert client.put(url, headers=crm['owner'], json={**before, 'radius_metres': 200}).status_code == 409
    allocation = client.get('/api/v1/crm/allocations', headers=crm['owner']).json()['items'][0]
    url = '/api/v1/crm/allocations/'+allocation['id']+'?version=1'
    assert client.delete(url, headers=crm['field']).status_code == 403
    assert client.delete(url, headers=crm['owner']).status_code == 200
    assert client.post('/api/v1/crm/prospects', headers=crm['field'], json={'name': 'Unallocated lead', 'territory_id': crm['territory']}).status_code == 403


def test_existing_customer_conversion_does_not_inflate_new_account_targets(client, crm, db):
    customer = client.post('/api/v1/masters/customers', headers=crm['owner'], json={'name': 'Existing customer', 'legal_name': 'Existing customer', 'sales_executive_id': crm['executive']}).json()
    old = db.get(masters.Customer, uuid.UUID(customer['id'])); old.created_at = utcnow() - timedelta(days=30); db.commit()
    lead = create(client, crm)
    assert client.post('/api/v1/crm/prospects/'+lead['id']+'/convert', headers=crm['field'], json=command(version=1, customer_id=customer['id'])).status_code == 200
    dashboard = client.get('/api/v1/crm/dashboard', headers=crm['owner']).json()
    assert dashboard['new_accounts'] == 0 and dashboard['cohort_conversion_percent'] == 100


def test_concurrent_attendance_retry_returns_one_record_and_one_receipt(engine):
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy import delete, func
    from sqlalchemy.orm import Session
    from app.crm import schemas as s, service
    from app.db.models import AuditEvent, Company
    assert engine.url.database.endswith('_test')
    company_id, actor_id = uuid.uuid4(), uuid.uuid4()
    with Session(engine) as db:
        db.add(Company(id=company_id, name='Isolated CRM concurrency test')); db.flush()
        db.add(User(id=actor_id, company_id=company_id, email=f'{actor_id}@example.com', full_name='CRM concurrent actor', password_hash='unused-test-only')); db.commit()
    data = s.DayCommand(**command(position=position()))
    try:
        def run(_):
            with Session(engine, expire_on_commit=False) as db:
                user = db.get(User, actor_id)
                return service.command(db, user, str(uuid.uuid4()), 'attendance.start', data, lambda: service.start_day(db, user, data))
        with ThreadPoolExecutor(max_workers=2) as pool: results = list(pool.map(run, range(2)))
        assert results[0] == results[1]
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(m.Attendance).where(m.Attendance.company_id == company_id)) == 1
            assert db.scalar(select(func.count()).select_from(m.CommandReceipt).where(m.CommandReceipt.company_id == company_id)) == 1
    finally:
        with Session(engine) as db:
            db.get(Company,company_id).is_active=False; db.commit()





def test_nearby_suggests_the_assigned_account_the_executive_is_standing_at(client, crm):
    here = create(client, crm, name='Harbour Cafe Prospect')
    create(client, crm, name='Across Town Prospect', latitude=12.99, longitude=77.62)
    create(client, crm, name='No Pin Prospect', latitude=None, longitude=None)
    found = client.post('/api/v1/crm/visits/nearby', headers=crm['field'], json=position())
    assert found.status_code == 200, found.text
    body = found.json()
    assert body['matches'][0]['id'] == here['id'] and body['matches'][0]['within_radius'] is True
    assert all(m['name'] != 'No Pin Prospect' for m in body['matches'])
    assert not any(m['within_radius'] for m in body['matches'][1:])
    stale = client.post('/api/v1/crm/visits/nearby', headers=crm['field'], json=position(captured_at='2020-01-01T00:00:00+00:00'))
    assert stale.status_code == 422
    start(client, crm)
    checked = client.post('/api/v1/crm/visits/start', headers=crm['field'], json=command(prospect_id=body['matches'][0]['id'], position=position()))
    assert checked.status_code == 200, checked.text
