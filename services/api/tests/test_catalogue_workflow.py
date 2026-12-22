import uuid
from decimal import Decimal
from sqlalchemy import select
from test_commerce import shop  # noqa: F401  (fixture)
from test_sales import sales  # noqa: F401
from app.masters import models as master
from app.procurement import models as pm

HEAD = 'family_code,product_name,sku,description,brand,category_code,subcategory_code,uom_code,hsn_sac,gst_rate,preferred_supplier_code,option1_name,option1_value,option2_name,option2_value,option3_name,option3_value,price,cost\n'


def csv_file(shop, rows):
    p = shop['product']
    return HEAD + ''.join(r.format(cat=CAT, uom=UOM) for r in rows)


CAT, UOM = '', ''


def setup_codes(db, shop):
    global CAT, UOM
    p = shop['product']
    CAT = db.get(master.ProductCategory, p.category_id).code if p.category_id else ''
    UOM = db.get(master.Uom, p.sales_uom_id).code
    if not CAT:
        c = master.ProductCategory(company_id=p.company_id, code='PYTEST-CAT', name='Pytest category')
        db.add(c); db.commit(); CAT = c.code


def lister_headers(client, shop, db):
    """Someone who may edit products but not approve them."""
    from app.db.models import Permission, Role, User
    from test_foundation import header, sign_in
    accounts = shop['accounts']
    perms = list(db.scalars(select(Permission).where(Permission.code.in_(['platform.dashboard.view', 'masters.view', 'masters.products.view', 'masters.products.manage']))))
    role = Role(company_id=accounts['owner'].company_id, code='pytest_lister', name='Pytest lister', permissions=perms)
    user = User(company_id=accounts['owner'].company_id, email='lister@example.com', full_name='Pytest Lister', password_hash=accounts['owner'].password_hash, roles=[role])
    db.add_all([role, user]); db.commit()
    accounts['lister'] = user
    return header(sign_in(client, accounts, 'lister'))


def upload(client, headers, text):
    return client.post('/api/v1/commerce/admin/catalog/import', headers=headers, files={'file': ('catalogue.csv', text.encode(), 'text/csv')})


def test_catalogue_import_makes_one_listing_per_family_as_drafts(client, shop, db):
    setup_codes(db, shop)
    text = csv_file(shop, [
        'CUP-RIP,Ripple cup,,Triple wall,Acme,{cat},,{uom},4823,18,,Capacity,250 ml,Pack,50 pcs,,,12,8\n',
        'CUP-RIP,Ripple cup,,,Acme,{cat},,{uom},4823,18,,Capacity,350 ml,Pack,50 pcs,,,14,9\n',
        'CUP-RIP,Ripple cup,,,Acme,{cat},,{uom},4823,18,,Capacity,350 ml,Pack,100 pcs,,,26,17\n',
        ',Kitchen tongs,KT-300,Steel,,{cat},,{uom},,,,,,,,,,90,60\n',
        'BAD-OPT,Odd item,,,,{cat},,{uom},,,,Size,,,,,,,\n',
        ',No unit item,,,,{cat},,NOPE,,,,,,,,,,,\n'])
    r = upload(client, shop['owner'], text)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out['created'] == {'simple': 1, 'configurable': 1, 'variants': 4} and len(out['errors']) == 2
    family = db.scalar(select(master.ProductFamily).where(master.ProductFamily.code == 'CUP-RIP'))
    kids = list(db.scalars(select(master.Product).where(master.Product.family_id == family.id)))
    assert len(kids) == 3 and {k.catalogue_status for k in kids} == {'draft'} and {k.brand for k in kids} == {'Acme'} and {k.hsn_sac for k in kids} == {'4823'}
    assert family.web['attributes'] == [{'name': 'Capacity', 'values': ['250 ml', '350 ml']}, {'name': 'Pack', 'values': ['50 pcs', '100 pcs']}]
    assert not any(k.publish_to_ecommerce for k in kids)
    # Importing the same file again skips what exists instead of duplicating it.
    again = upload(client, shop['owner'], text).json()
    assert again['created']['configurable'] == 0 and any('already exists' in s['message'] for s in again['skipped'])
    # A sales executive cannot import.
    assert upload(client, shop['field'], text).status_code == 403


def test_drafts_wait_for_an_approver_and_approval_publishes_them(client, shop, db):
    setup_codes(db, shop)
    upload(client, shop['owner'], csv_file(shop, ['CUP-DW,Double wall cup,,,Acme,{cat},,{uom},4823,18,,Size,8 oz,,,,,15,10\n',
                                                  'CUP-DW,Double wall cup,,,Acme,{cat},,{uom},4823,18,,Size,12 oz,,,,,18,12\n',
                                                  ',Bar spoon,BS-1,,,{cat},,{uom},,,,,,,,,,40,25\n']))
    listing = client.get('/api/v1/commerce/admin/catalog/approvals', headers=shop['owner']).json()
    mine = {i['code']: i for i in listing['items'] if i['code'] in ('CUP-DW', 'BS-1')}
    assert mine['CUP-DW']['kind'] == 'configurable' and len(mine['CUP-DW']['variants']) == 2 and mine['CUP-DW']['brand'] == 'Acme'
    assert 'No image' in mine['CUP-DW']['warnings'] and listing['counts']['draft'] >= 2
    # Any column can be sorted, both ways.
    names = lambda d: [i['name'] for i in client.get(f'/api/v1/commerce/admin/catalog/approvals?sort=name&direction={d}', headers=shop['owner']).json()['items']]
    assert names('asc') == sorted(names('asc'), key=str.lower) and names('desc') == sorted(names('desc'), key=str.lower, reverse=True)
    prices = [i['price_from'] for i in client.get('/api/v1/commerce/admin/catalog/approvals?sort=price&direction=asc', headers=shop['owner']).json()['items']]
    assert [float(p) for p in prices] == sorted(float(p) for p in prices)
    assert client.get('/api/v1/commerce/admin/catalog/approvals?sort=drop', headers=shop['owner']).status_code == 422
    # Without the approve permission nobody can approve, including by editing the product.
    pick = [{'kind': 'configurable', 'id': mine['CUP-DW']['id']}]
    assert client.post('/api/v1/commerce/admin/catalog/approvals', headers=shop['field'], json={'action': 'approve', 'items': pick}).status_code == 403
    product = client.get(f"/api/v1/commerce/admin/catalog/products/{mine['BS-1']['id']}", headers=shop['owner']).json()['product']['values']
    lister = lister_headers(client, shop, db)
    denied = client.put(f"/api/v1/masters/products/{mine['BS-1']['id']}", headers=lister, json={**product, 'catalogue_status': 'approved'})
    assert denied.status_code == 403 and 'approver' in denied.text
    assert client.put(f"/api/v1/masters/products/{mine['BS-1']['id']}", headers=lister, json={**product, 'description': 'Long handle'}).status_code == 200
    # Rejecting needs a reason; approving a family approves and publishes every variant.
    assert client.post('/api/v1/commerce/admin/catalog/approvals', headers=shop['owner'], json={'action': 'reject', 'items': [{'kind': 'simple', 'id': mine['BS-1']['id']}]}).status_code == 422
    r = client.post('/api/v1/commerce/admin/catalog/approvals', headers=shop['owner'], json={'action': 'approve', 'items': pick})
    assert r.status_code == 200 and r.json()['listings'] == 1
    r = client.post('/api/v1/commerce/admin/catalog/approvals', headers=shop['owner'], json={'action': 'reject', 'reason': 'Wrong photos', 'items': [{'kind': 'simple', 'id': mine['BS-1']['id']}]})
    assert r.status_code == 200
    db.expire_all()
    kids = list(db.scalars(select(master.Product).where(master.Product.family_id == uuid.UUID(mine['CUP-DW']['id']))))
    assert {k.catalogue_status for k in kids} == {'approved'} and all(k.publish_to_ecommerce for k in kids)
    assert db.get(master.Product, uuid.UUID(mine['BS-1']['id'])).catalogue_status == 'blocked'
    blocked = client.get('/api/v1/commerce/admin/catalog/approvals?status=blocked', headers=shop['owner']).json()
    assert any(i['code'] == 'BS-1' for i in blocked['items'])
    cards = client.get(f"/api/v1/public/stores/{shop['slug']}/products?q=Double").json()['items']
    assert [c['kind'] for c in cards if c['name'] == 'Double wall cup'] == ['configurable']


def test_purchase_history_shows_preferred_and_last_supplier_to_procurement_staff_only(client, shop, db):
    p = shop['product']
    company = p.company_id
    preferred = master.Supplier(company_id=company, code='SUP-PREF', name='Preferred Packaging')
    other = master.Supplier(company_id=company, code='SUP-LAST', name='Last Order Traders')
    db.add_all([preferred, other]); db.flush()
    p.preferred_supplier_id = preferred.id
    owner_id = shop['accounts']['owner'].id
    for code, supplier, status, price in (('PO-PYT-1', preferred, 'received', 10), ('PO-PYT-2', other, 'approved', 11), ('PO-PYT-3', other, 'draft', 99)):
        doc = pm.Document(company_id=company, code=code, kind='po', status=status, supplier_id=supplier.id, created_by=owner_id, currency='INR')
        db.add(doc); db.flush()
        db.add(pm.Line(company_id=company, document_id=doc.id, product_id=p.id, uom_id=p.purchase_uom_id, base_uom_id=p.uom_id, quantity=Decimal(5),
                       base_quantity=Decimal(5), factor=Decimal(1), unit_price=Decimal(price)))
        db.flush()
    db.commit()
    r = client.get(f'/api/v1/procurement/product-purchases?product_ids={p.id}', headers=shop['owner'])
    assert r.status_code == 200, r.text
    out = r.json()
    assert [s['name'] for s in out['preferred_suppliers']] == ['Preferred Packaging']
    assert out['last_order']['po_code'] == 'PO-PYT-2' and out['last_order']['supplier']['name'] == 'Last Order Traders'
    assert [o['po_code'] for o in out['recent_orders']] == ['PO-PYT-2', 'PO-PYT-1']          # drafts are not orders
    assert {s['supplier']['name'] for s in out['suppliers_used']} == {'Preferred Packaging', 'Last Order Traders'}
    assert client.get(f'/api/v1/procurement/product-purchases?product_ids={p.id}', headers=shop['field']).status_code == 403
    assert client.get(f'/api/v1/procurement/product-purchases?product_ids={p.id}', headers=shop['buyer']).status_code == 403
    assert client.get(f'/api/v1/procurement/product-purchases?product_ids={uuid.uuid4()}', headers=shop['owner']).status_code == 404


def test_separate_size_products_are_grouped_into_one_configurable_listing(client, shop, db):
    from app.commerce.group_variants import candidates, group, option_name
    p = shop['product']
    made = []
    for size, price in (('1 kg pack', 100), ('5 kg pack', 450)):
        body = {'type': 'simple', 'product': {'name': f'Pytest Rice — {size}', 'uom_id': str(p.uom_id), 'purchase_uom_id': str(p.purchase_uom_id),
                'sales_uom_id': str(p.sales_uom_id), 'category_id': str(p.category_id) if p.category_id else None, 'standard_selling_price': str(price),
                'publish_to_ecommerce': True, 'brand': 'Pytest Mills'}, 'web': {}}
        r = client.post('/api/v1/commerce/admin/catalog/products', headers=shop['owner'], json=body)
        assert r.status_code == 200, r.text
        made.append(r.json()['product']['id'])
    found = [(base, items) for base, items in candidates(db, p.company_id) if base == 'Pytest Rice']
    assert len(found) == 1 and option_name([label for label, _ in found[0][1]]) == 'Pack size'
    family = group(db, shop['accounts']['owner'], *found[0])
    db.expire_all()
    assert family.web['configurable'] and family.web['attributes'] == [{'name': 'Pack size', 'values': ['1 kg pack', '5 kg pack']}]
    cards = client.get(f"/api/v1/public/stores/{shop['slug']}/products?q=Pytest Rice").json()['items']
    assert [(c['kind'], c['name'], c['variant_count']) for c in cards] == [('configurable', 'Pytest Rice', 2)]
    assert db.get(master.Product, uuid.UUID(made[0])).brand == 'Pytest Mills'
