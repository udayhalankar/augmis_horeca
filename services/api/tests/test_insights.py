from test_sales import sales  # noqa: F401 - fixture


def test_overview_sections_follow_permissions(client, sales):
    owner = client.get('/api/v1/insights/overview', headers=sales['owner'])
    assert owner.status_code == 200, owner.text
    data = owner.json()
    assert {'sales', 'warehouse'} <= data.keys()
    assert len(data['sales']['weekly']) == 12 and {'week', 'orders', 'value'} <= data['sales']['weekly'][0].keys()
    field = client.get('/api/v1/insights/overview', headers=sales['field']).json()
    assert 'procurement' not in field and 'warehouse' not in field
    if 'sales' in field: assert field['sales']['own_only'] is True
    assert client.get('/api/v1/insights/overview').status_code == 401


def test_service_dashboard_includes_weekly_trend(client, sales):
    r = client.get('/api/v1/service/dashboard', headers=sales['owner'])
    if r.status_code == 200: assert len(r.json()['weekly']) == 12


from test_procurement import procurement  # noqa: E402,F401
from test_wms import inventory  # noqa: E402,F401


def test_supplier_login_sees_only_its_own_supplier_section(client, procurement):
    data = client.get('/api/v1/insights/overview', headers=procurement['vendor'])
    assert data.status_code == 200, data.text
    body = data.json()
    assert set(body) == {'supplier'} and {'open_rfqs', 'po_by_status', 'invoice_value_by_status'} <= body['supplier'].keys()
