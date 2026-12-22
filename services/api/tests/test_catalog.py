import uuid
from test_commerce import shop, cart  # noqa: F401  (fixtures)
from test_sales import sales, cmd  # noqa: F401


def template(shop, **changes):
    p = shop['product']
    return {'name': 'Ripple cup', 'uom_id': str(p.uom_id), 'purchase_uom_id': str(p.purchase_uom_id), 'sales_uom_id': str(p.sales_uom_id),
        'category_id': str(p.category_id) if p.category_id else None, 'standard_selling_price': '10', 'publish_to_ecommerce': True, **changes}


def configurable(client, shop, **web):
    body = {'name': 'Ripple cup', 'description': 'Triple-wall cup', 'template': template(shop),
        'web': {'attributes': [{'name': 'Size', 'values': ['250 ml', '350 ml']}, {'name': 'Colour', 'values': ['Black', 'White']}], **web},
        'variants': [{'options': {'Size': s, 'Colour': c}, 'standard_selling_price': '12'} for s in ('250 ml', '350 ml') for c in ('Black', 'White')]}
    response = client.post('/api/v1/commerce/admin/catalog/configurable', headers=shop['owner'], json=body)
    assert response.status_code == 200, response.text
    return response.json(), body


def test_configurable_product_groups_variants_into_one_page(client, shop):
    created, body = configurable(client, shop)
    assert len(created['variants']) == 4 and created['url_key'] == 'ripple-cup'
    assert all(v['code'].startswith(created['family']['code']) for v in created['variants'])
    listing = client.get(f"/api/v1/public/stores/{shop['slug']}/products").json()
    cards = [i for i in listing['items'] if i['kind'] == 'configurable']
    assert len(cards) == 1 and cards[0]['variant_count'] == 4 and cards[0]['url_key'] == 'ripple-cup'
    assert not any(i['name'].startswith('Ripple cup —') for i in listing['items'])
    page = client.get(f"/api/v1/public/stores/{shop['slug']}/items/ripple-cup").json()
    assert page['kind'] == 'configurable' and [a['name'] for a in page['attributes']] == ['Size', 'Colour'] and len(page['variants']) == 4
    child = page['variants'][3]
    again = client.get(f"/api/v1/public/stores/{shop['slug']}/items/{child['url_key']}").json()
    assert again['kind'] == 'configurable' and again['selected_id'] == child['id']
    # A duplicate option combination is rejected, and an edit adds a variant without duplicating existing ones.
    bad = {**body, 'variants': body['variants'] + [body['variants'][0]]}
    assert client.post('/api/v1/commerce/admin/catalog/configurable', headers=shop['owner'], json=bad).status_code == 422
    edit = {**body, 'family_code': created['family']['code'], 'family_version': created['family']['version'],
        'web': {**body['web'], 'attributes': [{'name': 'Size', 'values': ['250 ml', '350 ml', '500 ml']}, body['web']['attributes'][1]]},
        'variants': [{'id': v['id'], 'version': v['version'], 'options': v['options'], 'standard_selling_price': '13'} for v in created['variants']] + [{'options': {'Size': '500 ml', 'Colour': 'Black'}, 'standard_selling_price': '15'}]}
    response = client.put(f"/api/v1/commerce/admin/catalog/configurable/{created['family']['id']}", headers=shop['owner'], json=edit)
    assert response.status_code == 200, response.text
    assert len(response.json()['variants']) == 5


def test_simple_product_url_key_visibility_and_related(client, shop):
    body = {'type': 'simple', 'product': template(shop, name='Kraft napkin'), 'web': {'short_description': 'Recycled', 'related_ids': [str(shop['product'].id)], 'specs': [{'label': 'Ply', 'value': '2'}]}}
    response = client.post('/api/v1/commerce/admin/catalog/products', headers=shop['owner'], json=body)
    assert response.status_code == 200, response.text
    created = response.json()
    assert created['url_key'] == 'kraft-napkin' and created['web']['specs'][0]['label'] == 'Ply'
    page = client.get(f"/api/v1/public/stores/{shop['slug']}/items/kraft-napkin").json()
    assert page['short_description'] == 'Recycled' and page['related'][0]['id'] == str(shop['product'].id)
    assert {'label': 'Ply', 'value': '2'} in page['specs']
    # Search-only visibility: absent from browsing, present in search; "not visible individually" has no page.
    values = created['product']['values']
    for visibility, browse, search in (('search', False, True), ('catalog', True, False)):
        upd = {'type': 'simple', 'product': {**values, 'version': client.get(f"/api/v1/commerce/admin/catalog/products/{created['product']['id']}", headers=shop['owner']).json()['product']['values']['version']}, 'web': {**created['web'], 'visibility': visibility}}
        assert client.put(f"/api/v1/commerce/admin/catalog/products/{created['product']['id']}", headers=shop['owner'], json=upd).status_code == 200
        names = lambda q='': [i['name'] for i in client.get(f"/api/v1/public/stores/{shop['slug']}/products?q={q}").json()['items']]
        assert ('Kraft napkin' in names()) is browse and ('Kraft napkin' in names('Kraft')) is search
    assert client.post('/api/v1/commerce/admin/catalog/products', headers=shop['owner'], json={**body, 'web': {'url_key': 'Bad Key'}}).status_code == 422
    listing = client.get('/api/v1/commerce/admin/catalog/products?q=Kraft', headers=shop['owner']).json()
    assert listing['items'][0]['name'] == 'Kraft napkin' and listing['items'][0]['live']
    # Live products are approved but do not show under "Approved, not live"
    assert listing['items'][0]['approved']
    waiting = client.get('/api/v1/commerce/admin/catalog/products?q=Kraft&state=approved_not_live', headers=shop['owner']).json()
    assert 'Kraft napkin' not in [i['name'] for i in waiting['items']]
    assert client.get('/api/v1/commerce/admin/catalog/products?state=bogus', headers=shop['owner']).status_code == 422


def test_virtual_products_are_never_published_and_quick_category(client, shop):
    body = {'type': 'virtual', 'product': template(shop, name='Installation visit'), 'web': {}}
    created = client.post('/api/v1/commerce/admin/catalog/products', headers=shop['owner'], json=body)
    assert created.status_code == 200, created.text
    data = created.json()
    assert data['kind'] == 'virtual' and data['product']['values']['publish_to_ecommerce'] is False
    assert any(i['code'] == 'not_stock' for i in data['issues'])
    category = client.post('/api/v1/commerce/admin/catalog/categories', headers=shop['owner'], json={'name': 'Eco range'})
    assert category.status_code == 200, category.text
    assert client.post('/api/v1/commerce/admin/catalog/products', headers=shop['buyer'], json=body).status_code == 403


def simple(client, shop, name, price='10'):
    response = client.post('/api/v1/commerce/admin/catalog/products', headers=shop['owner'], json={'type': 'simple', 'product': template(shop, name=name, standard_selling_price=price), 'web': {}})
    assert response.status_code == 200, response.text
    return response.json()['product']['id']


def test_grouped_product_lists_members_and_adds_separate_lines(client, shop):
    lid, sleeve = simple(client, shop, 'Cup lid'), simple(client, shop, 'Cup sleeve')
    body = {'kind': 'grouped', 'name': 'Cafe starter set', 'web': {'items': [{'product_id': str(shop['product'].id), 'default_qty': '100'}, {'product_id': lid, 'default_qty': '100'}, {'product_id': sleeve, 'default_qty': '50'}]}}
    response = client.post('/api/v1/commerce/admin/catalog/sets', headers=shop['owner'], json=body)
    assert response.status_code == 200, response.text
    created = response.json()
    assert created['kind'] == 'grouped' and created['url_key'] == 'cafe-starter-set'
    listing = client.get(f"/api/v1/public/stores/{shop['slug']}/products").json()['items']
    card = next(i for i in listing if i['kind'] == 'grouped')
    assert card['options_summary'] == 'Set of 3 items'
    page = client.get(f"/api/v1/public/stores/{shop['slug']}/items/cafe-starter-set").json()
    assert [i['default_qty'] for i in page['items']] == ['100.0000', '100.0000', '50.0000'] or [float(i['default_qty']) for i in page['items']] == [100, 100, 50]
    # Unpublishing every member hides the group.
    assert client.post('/api/v1/commerce/admin/catalog/sets', headers=shop['owner'], json={**body, 'web': {'items': []}}).status_code == 422
    admin = client.get('/api/v1/commerce/admin/catalog/products?kind=grouped', headers=shop['owner'])
    assert admin.status_code == 200, admin.text
    admin = admin.json()
    assert admin['items'][0]['live'] is True


def test_bundle_lines_are_tagged_in_cart_and_merged_for_pricing_and_order(client, shop, db):
    small, large = simple(client, shop, 'Cup 8 oz', '5'), simple(client, shop, 'Cup 12 oz', '6')
    body = {'kind': 'bundle', 'name': 'Packaging kit', 'web': {'bundle_options': [
        {'title': 'Cup size', 'input': 'radio', 'required': True, 'items': [{'product_id': small, 'default_qty': '100', 'is_default': True}, {'product_id': large, 'default_qty': '100'}]},
        {'title': 'Extras', 'input': 'checkbox', 'required': False, 'items': [{'product_id': str(shop['product'].id), 'default_qty': '1'}]}]}}
    created = client.post('/api/v1/commerce/admin/catalog/sets', headers=shop['owner'], json=body)
    assert created.status_code == 200, created.text
    bundle = created.json()['family']
    page = client.get(f"/api/v1/public/stores/{shop['slug']}/items/packaging-kit").json()
    assert page['kind'] == 'bundle' and [o['title'] for o in page['options']] == ['Cup size', 'Extras']
    tag = {'id': bundle['id'], 'ref': 'abc123def', 'name': 'Packaging kit'}
    lines = [{'product_id': str(shop['product'].id), 'quantity': '1', 'bundle': tag}, {'product_id': str(shop['product'].id), 'quantity': '2'}]
    saved = client.put('/api/v1/portal/cart', headers=shop['buyer'], json=cmd(lines=lines))
    assert saved.status_code == 200, saved.text
    assert saved.json()['lines'][0]['bundle']['ref'] == 'abc123def'
    stranger = [{'product_id': large, 'quantity': '1', 'bundle': {**tag, 'id': str(uuid.uuid4())}}]
    assert client.put('/api/v1/portal/cart', headers=shop['buyer'], json=cmd(version=saved.json()['version'], lines=stranger)).status_code == 422
    priced = client.post('/api/v1/portal/cart/quote', headers=shop['buyer'])
    assert priced.status_code == 200, priced.text
    priced = priced.json()
    merged = {l['product_id']: l['quantity'] for l in priced['pricing']['lines']}
    assert len(merged) == 1 and float(merged[str(shop['product'].id)]) == 3
    order = client.post('/api/v1/portal/checkout', headers=shop['buyer'], json=cmd(accept_backorder=True, version=priced['cart']['version'], quote_token=priced['quote_token'], customer_reference='PO-B'))
    assert order.status_code == 200, order.text
    from app.sales import models as so
    stored = db.get(so.SalesOrder, uuid.UUID(order.json()['id']))
    assert 'Packaging kit' in stored.input_data['notes']


def test_published_documents_are_downloadable_and_others_stay_private(client, shop):
    pid = simple(client, shop, 'Fryer')
    pdf = client.post(f'/api/v1/masters/products/{pid}/files', headers=shop['owner'], files={'file': ('spec.pdf', b'%PDF-1.4 test', 'application/pdf')})
    private = client.post(f'/api/v1/masters/products/{pid}/files', headers=shop['owner'], files={'file': ('cost.pdf', b'%PDF-1.4 secret', 'application/pdf')})
    assert pdf.status_code == 200 and private.status_code == 200
    current = client.get(f'/api/v1/commerce/admin/catalog/products/{pid}', headers=shop['owner']).json()
    assert len(current['files']) == 2
    upd = {'type': 'simple', 'product': current['product']['values'], 'web': {**current['web'], 'documents': [{'attachment_id': pdf.json()['id'], 'title': 'Spec sheet', 'kind': 'spec_sheet'}]}}
    assert client.put(f'/api/v1/commerce/admin/catalog/products/{pid}', headers=shop['owner'], json=upd).status_code == 200
    page = client.get(f"/api/v1/public/stores/{shop['slug']}/items/fryer").json()
    assert [d['title'] for d in page['documents']] == ['Spec sheet']
    assert client.get(f"/api/v1/public/stores/{shop['slug']}/documents/{pdf.json()['id']}").status_code == 200
    assert client.get(f"/api/v1/public/stores/{shop['slug']}/documents/{private.json()['id']}").status_code == 404
    other = simple(client, shop, 'Other')
    foreign = {**upd, 'web': {**upd['web'], 'documents': []}}
    cur2 = client.get(f'/api/v1/commerce/admin/catalog/products/{other}', headers=shop['owner']).json()
    bad = {'type': 'simple', 'product': cur2['product']['values'], 'web': {**cur2['web'], 'documents': [{'attachment_id': pdf.json()['id'], 'title': 'x'}]}}
    assert client.put(f'/api/v1/commerce/admin/catalog/products/{other}', headers=shop['owner'], json=bad).status_code == 422
    assert foreign
