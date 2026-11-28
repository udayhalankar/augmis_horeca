import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.admin.models import DocumentSequence
from app.core.config import get_settings
from app.db.models import AuditEvent, Company, Role, User
from app.masters.models import CustomerAddress, Product, Supplier, Uom
from app.masters.service import allocate_number, seed_company
from test_foundation import header, sign_in


@pytest.fixture
def owner(client, accounts, db):
    seed_company(db, accounts['owner'].company_id)
    db.commit()
    return header(sign_in(client, accounts))


def create(client, owner, key, values):
    response = client.post(f'/api/v1/masters/{key}', headers=owner, json=values)
    assert response.status_code == 200, response.text
    return response.json()


def product_data(db, accounts):
    uom = db.scalar(select(Uom).where(Uom.company_id == accounts['owner'].company_id, Uom.code == 'EA'))
    return {'name': 'Commercial olive oil', 'uom_id': str(uom.id), 'purchase_uom_id': str(uom.id),
            'sales_uom_id': str(uom.id), 'standard_cost': '100.25', 'standard_selling_price': '130.75',
            'minimum_margin': '15', 'reorder_level': '20', 'safety_stock': '5', 'publish_to_ecommerce': True}


def test_product_canonical_reference_precision_edit_conflict_and_audit(client, accounts, db, owner):
    first = create(client, owner, 'products', product_data(db, accounts))
    assert first['values']['code'] == 'PRD-00001'
    assert first['values']['standard_cost'] == '100.2500'
    values = {**first['values'], 'name': 'Updated olive oil', 'is_active': False}
    saved = client.put('/api/v1/masters/products/' + first['id'], headers=owner, json=values)
    assert saved.status_code == 200, saved.text
    assert saved.json()['values']['version'] == 2
    assert client.put('/api/v1/masters/products/' + first['id'], headers=owner, json=values).status_code == 409
    result = client.get('/api/v1/masters/products?q=Updated&active=false', headers=owner).json()
    assert result['total'] == 1 and result['items'][0]['id'] == first['id']
    events = client.get('/api/v1/admin/audit?entity_type=products&entity_id=' + first['id'], headers=owner).json()['items']
    update = next(e for e in events if e['action'] == 'products.updated')
    assert update['before_data']['name'] == 'Commercial olive oil'
    assert update['after_data']['name'] == 'Updated olive oil'
    assert update['actor_id'] == str(accounts['owner'].id)


def test_tenant_scope_foreign_references_and_write_permissions(client, accounts, db, owner):
    item = create(client, owner, 'products', product_data(db, accounts))
    other = header(sign_in(client, accounts, 'other'))
    assert client.get('/api/v1/masters/products/' + item['id'], headers=other).status_code == 404
    assert client.get('/api/v1/masters/products', headers=other).json()['total'] == 0
    bad = product_data(db, accounts)
    other_uom = Uom(company_id=accounts['other'].company_id, code='EA', name='Other company unit')
    db.add(other_uom); db.commit()
    bad['uom_id'] = str(other_uom.id)
    assert client.post('/api/v1/masters/products', json=bad, headers=owner).status_code == 404
    field = header(sign_in(client, accounts, 'field'))
    assert client.get('/api/v1/masters/products', headers=field).status_code == 200
    assert client.post('/api/v1/masters/products', json=product_data(db, accounts), headers=field).status_code == 403
    assert client.get('/api/v1/admin/users', headers=field).status_code == 403
    assert client.get('/api/v1/masters/products').status_code == 401


def test_auto_codes_skip_manual_collisions_and_allocator_advances_in_one_transaction(client, accounts, db, owner):
    data = product_data(db, accounts)
    create(client, owner, 'products', {**data, 'code': 'PRD-00001'})
    automatic = create(client, owner, 'products', data)
    assert automatic['values']['code'] == 'PRD-00002'
    assert allocate_number(db, accounts['owner'].company_id, 'SO') == 'SO-00001'
    assert allocate_number(db, accounts['owner'].company_id, 'SO') == 'SO-00002'


def test_validation_uom_tax_hierarchy_duplicates_and_inactive_refs(client, accounts, db, owner):
    data = product_data(db, accounts)
    for change in ({'standard_cost': '-1'}, {'gst_rate': '101'}, {'conversion_factor': '12'}, {'standard_cost': '1.12345'}):
        assert client.post('/api/v1/masters/products', headers=owner, json={**data, **change}).status_code == 422
    category = create(client, owner, 'product-categories', {'code': 'FOOD', 'name': 'Food'})
    sub = create(client, owner, 'product-categories', {'name': 'Oil', 'parent_id': category['id']})
    assert client.put('/api/v1/masters/product-categories/' + category['id'], headers=owner,
        json={**category['values'], 'parent_id': sub['id']}).status_code == 422
    tax = create(client, owner, 'tax-codes', {'code': 'TEST', 'name': 'Configured test tax', 'gst_rate': '5'})
    assert client.post('/api/v1/masters/products', headers=owner, json={**data, 'tax_code_id': tax['id'], 'gst_rate': '10'}).status_code == 422
    assert client.post('/api/v1/masters/products', headers=owner, json={**data, 'category_id': sub['id'], 'subcategory_id': category['id']}).status_code == 422
    create(client, owner, 'products', {**data, 'code': 'SKU-ONE'})
    assert client.post('/api/v1/masters/products', headers=owner, json={**data, 'code': 'sku-one'}).status_code == 409
    inactive = create(client, owner, 'uoms', {'name': 'Inactive unit', 'is_active': False})
    assert client.post('/api/v1/masters/products', headers=owner, json={**data, 'uom_id': inactive['id']}).status_code == 422


def test_customer_addresses_contacts_credit_and_assignment(client, accounts, db, owner):
    customer = create(client, owner, 'customers', {'name': 'Cafe one', 'legal_name': 'Cafe One LLP',
        'billing_address': {'line1': '12 Market Road', 'city': 'Mumbai'}, 'customer_class': 'A', 'credit_limit': '50000.25',
        'sales_executive_id': str(accounts['field'].id), 'delivery_addresses': [
            {'label': 'Kitchen', 'address': {'line1': 'Rear entrance'}, 'is_primary': True},
            {'label': 'Branch', 'address': {'city': 'Pune'}}], 'contacts': [{'name': 'Chef', 'phone': '1234567890', 'is_primary': True}]})
    assert len(customer['values']['delivery_addresses']) == 2
    old_address = customer['values']['delivery_addresses'][1]['id']
    values = {**customer['values'], 'delivery_addresses': customer['values']['delivery_addresses'][:1],
              'contacts': [{**customer['values']['contacts'][0], 'designation': 'Head chef'}], 'status': 'blocked'}
    updated = client.put('/api/v1/masters/customers/' + customer['id'], headers=owner, json=values)
    assert updated.status_code == 200, updated.text
    assert updated.json()['values']['contacts'][0]['designation'] == 'Head chef'
    assert db.get(CustomerAddress, uuid.UUID(old_address)).is_active is False
    other = create(client, owner, 'customers', {'name': 'Other cafe', 'legal_name': 'Other legal',
        'delivery_addresses': [{'label': 'Other kitchen'}]})
    values['version'] = 2
    values['delivery_addresses'] = other['values']['delivery_addresses']
    assert client.put('/api/v1/masters/customers/' + customer['id'], headers=owner, json=values).status_code == 422
    assert client.post('/api/v1/masters/customers', headers=owner, json={'name': 'X', 'legal_name': 'X', 'tax_status': 'registered'}).status_code == 422


def test_supplier_bank_encrypted_permissioned_and_redacted(client, accounts, db, owner):
    supplier = create(client, owner, 'suppliers', {'name': 'Supply Co', 'legal_name': 'Supply Co LLP',
        'bank_name': 'Test bank', 'account_holder': 'Supply Co', 'bank_account': '123456789012',
        'ifsc': 'TEST0001234', 'lead_time_days': 3, 'onboarding_status': 'completed', 'status': 'approved'})
    stored = db.get(Supplier, uuid.UUID(supplier['id']))
    assert stored.bank_account_encrypted and '123456789012' not in stored.bank_account_encrypted
    assert supplier['values']['bank_account'] is None and supplier['bank_account_masked'] == '••••9012'
    assert client.get('/api/v1/masters/suppliers/' + supplier['id'] + '/bank-account', headers=owner).json()['bank_account'] == '123456789012'
    accounts['field'].roles = [db.scalar(select(Role).where(Role.code == 'buyer', Role.company_id.is_(None)))]
    db.commit()
    buyer = header(sign_in(client, accounts, 'field'))
    visible = client.get('/api/v1/masters/suppliers/' + supplier['id'], headers=buyer).json()
    assert visible['bank_account_masked'] is None and visible['values']['bank_name'] == ''
    assert client.get('/api/v1/masters/suppliers/' + supplier['id'] + '/bank-account', headers=buyer).status_code == 403
    attempt = {**visible['values'], 'bank_account': '999999999'}
    assert client.put('/api/v1/masters/suppliers/' + supplier['id'], headers=buyer, json=attempt).status_code == 403
    assert client.put('/api/v1/masters/suppliers/' + supplier['id'], headers=buyer, json={**visible['values'], 'lead_time_days': 5}).status_code == 200
    assert db.get(Supplier, stored.id).bank_name == 'Test bank'
    audit = client.get('/api/v1/admin/audit?entity_type=suppliers', headers=owner).text
    assert '123456789012' not in audit and 'TEST0001234' not in audit


def test_warehouse_zones_racks_bins_integrity(client, owner):
    warehouse = create(client, owner, 'warehouses', {'name': 'Main warehouse'})
    other = create(client, owner, 'warehouses', {'name': 'Second warehouse'})
    zone = create(client, owner, 'zones', {'name': 'Receiving', 'warehouse_id': warehouse['id'], 'area_type': 'receiving'})
    rack = create(client, owner, 'racks', {'name': 'Rack A', 'zone_id': zone['id']})
    data = {'name': 'Bin A1', 'warehouse_id': warehouse['id'], 'zone_id': zone['id'], 'rack_id': rack['id']}
    bin = create(client, owner, 'bins', data)
    assert bin['values']['warehouse_id'] == warehouse['id']
    assert client.post('/api/v1/masters/bins', headers=owner, json={**data, 'warehouse_id': other['id']}).status_code == 422
    assert client.put('/api/v1/masters/zones/' + zone['id'], headers=owner, json={**zone['values'], 'warehouse_id': other['id']}).status_code == 409
    for area in ('dispatch', 'returns', 'hold', 'damage'):
        create(client, owner, 'bins', {'name': area.title(), 'warehouse_id': warehouse['id'], 'area_type': area})


def test_logistics_supporting_master_references(client, owner):
    transporter = create(client, owner, 'transporters', {'name': 'Transport partner', 'email': 'dispatch@example.com'})
    driver = create(client, owner, 'drivers', {'name': 'Driver one', 'license_number': 'DL1234', 'transporter_id': transporter['id']})
    vehicle = create(client, owner, 'vehicles', {'name': 'Van one', 'registration_number': 'MH01AB1234', 'driver_id': driver['id'], 'transporter_id': transporter['id'], 'capacity_kg': '2500'})
    assert vehicle['values']['driver_id'] == driver['id']
    assert client.post('/api/v1/masters/vehicles', headers=owner, json={**vehicle['values'], 'code': '', 'name': 'Duplicate van'}).status_code == 409
    catalog=client.get('/api/v1/masters/catalog', headers=owner).json()
    assert len(catalog)==21
    assert {'product-families','replenishment-policies','service-coverage-policies'} <= {row['key'] for row in catalog}


def test_authenticated_product_files_and_tenant_isolation(client, owner, accounts, db, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), 'upload_dir', tmp_path)
    item = create(client, owner, 'products', product_data(db, accounts))
    endpoint = '/api/v1/masters/products/' + item['id'] + '/files'
    upload = client.post(endpoint, headers=owner, files={'file': ('specification.txt', b'Product specification', 'text/plain')})
    assert upload.status_code == 200, upload.text
    file_id = upload.json()['id']
    assert len(client.get(endpoint, headers=owner).json()) == 1
    assert client.get(endpoint + '/' + file_id, headers=owner).content == b'Product specification'
    assert client.get(endpoint + '/' + file_id).status_code == 401
    other = header(sign_in(client, accounts, 'other'))
    assert client.get(endpoint + '/' + file_id, headers=other).status_code == 404
    assert client.post(endpoint, headers=owner, files={'file': ('bad.png', b'not-an-image', 'image/png')}).status_code == 415
    assert client.post(endpoint, headers=owner, files={'file': ('bad.html', b'<script>bad</script>', 'text/html')}).status_code == 415
    assert client.delete(endpoint + '/' + file_id, headers=owner).status_code == 200
    assert client.get(endpoint + '/' + file_id, headers=owner).status_code == 404


def test_user_management_custom_roles_live_permissions_and_owner_guard(client, owner, accounts, db):
    role = client.post('/api/v1/admin/roles', headers=owner, json={'code': 'catalog_reader', 'name': 'Catalog reader',
        'permissions': ['platform.dashboard.view', 'masters.view', 'masters.products.view']})
    assert role.status_code == 200, role.text
    role_id = role.json()['id']
    data = {'email': 'newstaff@example.com', 'full_name': 'New staff', 'password': 'Temporary-staff-password!42', 'role_ids': [role_id]}
    response = client.post('/api/v1/admin/users', headers=owner, json=data)
    assert response.status_code == 200, response.text
    assert 'password' not in response.text
    staff = response.json()
    login = client.post('/api/v1/auth/login', json={'email': data['email'], 'password': data['password']}).json()
    assert client.get('/api/v1/masters/products', headers=header(login)).status_code == 200
    assert client.post('/api/v1/masters/products', headers=header(login), json={}).status_code == 403
    updated_role = {**role.json(), 'permissions': ['platform.dashboard.view']}
    for k in ('id', 'system'):
        updated_role.pop(k)
    assert client.put('/api/v1/admin/roles/' + role_id, headers=owner, json=updated_role).status_code == 200
    assert client.get('/api/v1/masters/products', headers=header(login)).status_code == 403
    assert client.put('/api/v1/admin/users/' + staff['id'], headers=owner, json={**data, 'version': staff['version'], 'is_active': False, 'password': None}).status_code == 200
    assert client.get('/api/v1/auth/me', headers=header(login)).status_code == 401
    own_data = {'email': accounts['owner'].email, 'full_name': accounts['owner'].full_name, 'role_ids': [str(r.id) for r in accounts['owner'].roles], 'version': 1, 'is_active': False}
    assert client.put('/api/v1/admin/users/' + str(accounts['owner'].id), headers=owner, json=own_data).status_code == 409
    system_role = accounts['owner'].roles[0]
    assert client.put('/api/v1/admin/roles/' + str(system_role.id), headers=owner, json={'code': 'owner', 'name': 'Changed', 'permissions': ['platform.dashboard.view'], 'version': 1}).status_code == 404
    assert client.post('/api/v1/admin/roles', headers=owner, json={'code': 'bad', 'name': 'Bad', 'permissions': ['platform.owner.manage']}).status_code == 403
    events = client.get('/api/v1/admin/audit', headers=owner).text
    assert data['password'] not in events


def test_company_settings_years_sequences_and_audit_scope(client, owner, accounts):
    sequence_response = client.get('/api/v1/admin/sequences', headers=owner)
    sequences = sequence_response.json()
    assert {'CUSTOMER', 'SUPPLIER', 'QUOTATION', 'SO', 'RFQ', 'PO', 'GRN', 'DELIVERY', 'INVOICE', 'RECEIPT', 'RMA', 'CREDIT_NOTE'} <= {s['document_type'] for s in sequences}
    seq = next(s for s in sequences if s['document_type'] == 'CUSTOMER')
    values = {k: seq[k] for k in ('prefix', 'padding', 'next_value', 'is_active', 'version')}
    updated = client.put('/api/v1/admin/sequences/' + seq['id'], headers=owner, json={**values, 'prefix': 'C-', 'next_value': 100})
    assert updated.status_code == 200
    customer = create(client, owner, 'customers', {'name': 'Cafe', 'legal_name': 'Cafe'})
    assert customer['values']['code'] == 'C-00100'
    assert client.put('/api/v1/admin/sequences/' + seq['id'], headers=owner, json=values).status_code == 409
    year = client.post('/api/v1/admin/financial-years', headers=owner, json={'name': '2026-27', 'start_date': '2026-04-01', 'end_date': '2027-03-31'})
    assert year.status_code == 200, year.text
    assert client.post('/api/v1/admin/financial-years', headers=owner, json={'name': 'Overlap', 'start_date': '2026-06-01', 'end_date': '2027-04-30'}).status_code == 422
    settings = client.get('/api/v1/admin/settings', headers=owner).json()
    settings.update(company_name='New company name', current_financial_year_id=year.json()['id'], gst_enabled=False)
    assert client.put('/api/v1/admin/settings', headers=owner, json=settings).status_code == 200
    assert client.get('/api/v1/auth/me', headers=owner).json()['company_name'] == 'New company name'
    year_payload = {k: v for k, v in year.json().items() if k != 'id'}
    assert client.put('/api/v1/admin/financial-years/' + year.json()['id'], headers=owner, json={**year_payload, 'is_closed': True}).status_code == 409
    other = header(sign_in(client, accounts, 'other'))
    events=client.get('/api/v1/admin/audit', headers=other).json()['items']
    assert events and all(e['actor_id'] in (None,str(accounts['other'].id)) for e in events)
    assert any(e['action']=='auth.login' for e in events)


def test_sequence_concurrent_allocations_are_unique_and_rollback_safe(engine):
    company_id = uuid.uuid4()
    with Session(engine) as db:
        db.add(Company(id=company_id, name='Isolated sequence concurrency test'))
        db.commit()
    try:
        def allocate(_):
            with Session(engine) as db:
                value = allocate_number(db, company_id, 'SO')
                db.commit()
                return value
        with ThreadPoolExecutor(max_workers=4) as pool:
            numbers = list(pool.map(allocate, range(12)))
        assert len(set(numbers)) == 12
        assert set(numbers) == {f'SO-{n:05d}' for n in range(1, 13)}
        with Session(engine) as db:
            rolled_back = allocate_number(db, company_id, 'SO')
            db.rollback()
            assert allocate_number(db, company_id, 'SO') == rolled_back
            db.rollback()
    finally:
        with Session(engine) as db:
            db.get(Company,company_id).is_active=False
            db.commit()
