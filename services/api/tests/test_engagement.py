from test_commerce import shop, cart, checkout  # noqa: F401 - fixtures
from test_sales import sales, cmd  # noqa: F401 - fixtures


def item(shop): return str(shop['product'].id)


def test_reviews_are_customer_only_verified_by_purchase_and_moderated(client, shop):
    url = f"/api/v1/portal/reviews/{item(shop)}"
    assert client.put(url, headers=shop['owner'], json=cmd(rating=5)).status_code == 403
    assert client.put(url, headers=shop['buyer'], json=cmd(rating=1)).status_code == 422  # low rating needs a reason
    first = client.put(url, headers=shop['buyer'], json=cmd(rating=4, title='Good cups', body='Sturdy.'))
    assert first.status_code == 200, first.text
    assert first.json()['verified'] is False and first.json()['author'] == 'Business B.'
    cart(client, shop); checkout(client, shop)
    again = client.put(url, headers=shop['buyer'], json=cmd(rating=5, title='Even better', body=''))
    assert again.json()['verified'] is True and again.json()['id'] == first.json()['id']
    public = client.get(f"/api/v1/public/stores/{shop['slug']}/items/{item(shop)}/reviews").json()
    assert public['summary'] == {'average': 5.0, 'count': 1, 'distribution': {'5': 1, '4': 0, '3': 0, '2': 0, '1': 0}}
    assert 'customer_id' not in public['items'][0] and 'status' not in public['items'][0]
    cards = client.get(f"/api/v1/public/stores/{shop['slug']}/products").json()['items']
    assert cards[0]['rating'] == {'average': 5.0, 'count': 1}
    admin = client.get('/api/v1/commerce/admin/reviews', headers=shop['owner']).json()['items']
    assert admin[0]['customer'] == shop['customer'].name
    assert client.post(f"/api/v1/commerce/admin/reviews/{admin[0]['id']}/status", headers=shop['owner'], json={'status': 'hidden', 'note': 'Test'}).status_code == 200
    assert client.get(f"/api/v1/public/stores/{shop['slug']}/items/{item(shop)}/reviews").json()['summary']['count'] == 0
    assert client.put(url, headers=shop['buyer'], json=cmd(rating=5)).status_code == 409
    assert client.get(f"/api/v1/portal/reviews/{item(shop)}", headers=shop['buyer']).json()['review']['status'] == 'hidden'


def test_wishlist_is_per_user_and_only_for_storefront_items(client, shop, db):
    url = f"/api/v1/portal/wishlist/{item(shop)}"
    assert client.put(url, headers=shop['buyer']).status_code == 200
    assert client.put(url, headers=shop['buyer']).status_code == 200  # idempotent
    saved = client.get('/api/v1/portal/wishlist', headers=shop['buyer']).json()
    assert saved['ids'] == [item(shop)] and saved['items'][0]['code'] == shop['product'].code
    assert client.put('/api/v1/portal/wishlist/00000000-0000-0000-0000-000000000000', headers=shop['buyer']).status_code == 404
    shop['product'].publish_to_ecommerce = False; db.commit()
    assert client.get('/api/v1/portal/wishlist', headers=shop['buyer']).json()['ids'] == []
    shop['product'].publish_to_ecommerce = True; db.commit()
    assert client.delete(url, headers=shop['buyer']).json() == {'saved': False}
    assert client.get('/api/v1/portal/wishlist', headers=shop['buyer']).json()['ids'] == []


def test_catalogue_facets_filter_by_attributes_availability_and_flags(client, shop, db):
    product = shop['product']
    product.web = {**(product.web or {}), 'specs': [{'label': 'Brand', 'value': 'Acme'}, {'label': 'Material', 'value': 'Kraft paper'}], 'is_new': True}
    db.commit()
    base = f"/api/v1/public/stores/{shop['slug']}/products"
    body = client.get(base).json()
    facets = body['facets']
    labels = {a['label']: a['values'] for a in facets['attributes']}
    assert labels['Brand'] == [{'value': 'Acme', 'count': 1}] and 'Material' in labels
    assert facets['flags'] == [{'value': 'is_new', 'label': 'New arrivals', 'count': 1}]
    assert client.get(base, params={'attr': 'Brand:Acme'}).json()['total'] == 1
    assert client.get(base, params={'attr': 'Brand:Other'}).json()['total'] == 0
    assert client.get(base, params={'flag': 'featured'}).json()['total'] == 0
    assert client.get(base, params={'rating': 4}).json()['total'] == 0
    other = client.get(base, params={'attr': 'Brand:Other'}).json()['facets']
    assert {a['label']: a['values'] for a in other['attributes']}['Brand'] == [{'value': 'Acme', 'count': 1}]  # own group ignores itself
    assert client.get(base, params={'availability': 'nope'}).status_code == 422
