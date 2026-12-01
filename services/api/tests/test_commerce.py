import io
import uuid
from decimal import Decimal
import pytest
from sqlalchemy import select
from app.db.models import Role, User
from app.masters import models as master
from app.pricing.models import CustomerPrice, CommercialPolicy
from app.sales import models as so
from app.commerce import models as m
from test_sales import sales, cmd, body, create, action, position
from test_foundation import sign_in, header

@pytest.fixture
def shop(client,sales,db):
    role = db.scalar(select(Role).where(Role.code == 'customer',Role.company_id.is_(None)))
    buyer = User(company_id=sales['company'],email='business@example.com',full_name='Business Buyer',password_hash=sales['accounts']['field'].password_hash,roles=[role])
    outsider = User(company_id=sales['company'],email='unlinked@example.com',full_name='Unlinked Buyer',password_hash=buyer.password_hash,roles=[role])
    db.add_all([buyer,outsider]); db.commit(); sales['accounts'].update(buyer=buyer,unlinked=outsider)
    slug = 'test-shop-'+str(sales['company'])[:8]
    response = client.put('/api/v1/commerce/admin/settings',headers=sales['owner'],json=cmd(slug=slug,title='Business Supplies',is_enabled=True,fulfilment={'out_of_stock':'allow_backorder'}))
    assert response.status_code == 200,response.text
    response = client.post('/api/v1/commerce/admin/access',headers=sales['owner'],json=cmd(user_id=str(buyer.id),customer_id=str(sales['customer'].id)))
    assert response.status_code == 200,response.text
    return {**sales,'slug':slug,'buyer':header(sign_in(client,sales['accounts'],'buyer')),'unlinked':header(sign_in(client,sales['accounts'],'unlinked')),'person':buyer,'access':response.json()}

def cart(client,shop,quantity='1',**changes):
    response = client.put('/api/v1/portal/cart',headers=shop['buyer'],json=cmd(lines=[{'product_id':str(shop['product'].id),'quantity':quantity}],**changes))
    assert response.status_code == 200,response.text
    return response.json()
def quote(client,shop):
    response = client.post('/api/v1/portal/cart/quote',headers=shop['buyer']); assert response.status_code == 200,response.text; return response.json()
def checkout(client,shop,priced=None,**changes):
    priced = priced or quote(client,shop)
    payload = cmd(accept_backorder=True,version=priced['cart']['version'],quote_token=priced['quote_token'],**{'customer_reference':'PO-001',**changes})
    response = client.post('/api/v1/portal/checkout',headers=shop['buyer'],json=payload)
    assert response.status_code == 200,response.text
    return response.json(),payload

def test_public_catalogue_exposes_only_published_product_fields(shop,client,db):
    rows = client.get(f"/api/v1/public/stores/{shop['slug']}/products").json()
    assert rows['total'] == 1 and rows['items'][0]['code'] == shop['product'].code
    assert rows['items'][0]['availability']['available_quantity'] is None
    assert not {'standard_cost','standard_selling_price','minimum_margin'} & rows['items'][0].keys()
    shop['product'].publish_to_ecommerce = False; db.commit()
    assert client.get(f"/api/v1/public/stores/{shop['slug']}/products").json()['total'] == 0
    assert client.get('/api/v1/public/stores/unknown/products').status_code == 404

def test_customer_identity_requires_explicit_link_and_never_grants_internal_sales(client,shop):
    assert client.get('/api/v1/portal/me',headers=shop['buyer']).json()['customer']['id'] == str(shop['customer'].id)
    assert client.get('/api/v1/portal/me',headers=shop['unlinked']).status_code == 403
    assert client.get('/api/v1/sales/orders',headers=shop['buyer']).status_code == 403
    assert client.post('/api/v1/pricing/basket',headers=shop['buyer'],json={}).status_code == 403
    assert client.put('/api/v1/commerce/admin/settings',headers=shop['buyer'],json={}).status_code == 403
    assert client.post('/api/v1/commerce/admin/access',headers=shop['other'],json=cmd(user_id=str(shop['person'].id),customer_id=str(shop['customer'].id))).status_code == 404

def test_checkout_creates_standard_order_retries_once_and_clears_cart(client,shop,db):
    cart(client,shop); priced = quote(client,shop)
    assert Decimal(priced['pricing']['total_before_delivery']) == Decimal('118')
    assert 'cost_amount' not in str(priced) and 'margin_percent' not in str(priced) and 'approval_reasons' not in priced['pricing']
    order,payload = checkout(client,shop,priced)
    stored = db.get(so.SalesOrder,uuid.UUID(order['id']))
    assert stored.source == 'ecommerce' and stored.customer_id == shop['customer'].id and stored.executive_id == shop['accounts']['field'].id
    assert stored.status == 'confirmed' and stored.credit_status == 'hold'
    assert client.post('/api/v1/portal/checkout',headers=shop['buyer'],json=payload).json() == order
    assert len(db.scalars(select(so.SalesOrder).where(so.SalesOrder.company_id == shop['company'])).all()) == 1
    assert client.get('/api/v1/portal/cart',headers=shop['buyer']).json()['lines'] == []
    assert 'current_credit' not in order and 'history' not in order and 'fingerprint' not in str(order)
    assert client.get('/api/v1/sales/orders/'+order['id'],headers=shop['owner']).status_code == 200

def test_customer_specific_pricing_and_changed_prices_require_review(client,shop,db):
    db.add(CustomerPrice(company_id=shop['company'],customer_id=shop['customer'].id,product_id=shop['product'].id,uom_id=shop['uom'].id,unit_price=90)); db.commit()
    cart(client,shop); priced = quote(client,shop); assert Decimal(priced['pricing']['lines'][0]['final_unit_price']) == 90
    rule = db.scalar(select(CustomerPrice).where(CustomerPrice.customer_id == shop['customer'].id)); rule.unit_price = 95; rule.version += 1; db.commit()
    response = client.post('/api/v1/portal/checkout',headers=shop['buyer'],json=cmd(accept_backorder=True,version=priced['cart']['version'],quote_token=priced['quote_token'],customer_reference='P'))
    assert response.status_code == 409 and response.json()['error']['code'] == 'price_changed'
    assert client.get('/api/v1/portal/cart',headers=shop['buyer']).json()['lines']
    order,_ = checkout(client,shop)
    assert Decimal(order['pricing']['lines'][0]['final_unit_price']) == 95

def test_cart_versions_unpublished_products_and_tampered_checkout_are_rejected(client,shop,db):
    saved = cart(client,shop)
    assert client.put('/api/v1/portal/cart',headers=shop['buyer'],json=cmd(lines=[])).status_code == 409
    priced = quote(client,shop)
    data = cmd(version=saved['version'],quote_token=priced['quote_token'],customer_reference='P',customer_id=str(shop['customer'].id),total_amount='1')
    assert client.post('/api/v1/portal/checkout',headers=shop['buyer'],json=data).status_code == 422
    shop['product'].publish_to_ecommerce = False; db.commit()
    assert client.post('/api/v1/portal/cart/quote',headers=shop['buyer']).status_code == 404

def test_commercial_exception_goes_to_existing_sales_review(client,shop,db):
    shop['product'].standard_cost = 120; shop['product'].minimum_margin = 10; shop['product'].version += 1; db.commit()
    cart(client,shop); order,_ = checkout(client,shop)
    row = db.get(so.SalesOrder,uuid.UUID(order['id']))
    assert row.status == 'draft' and row.commercial_status == 'pending'
    approved = action(client,shop,{'id':order['id'],'version':row.version},'review',actor='owner',decision='approve',note='Reviewed customer ecommerce offer')
    accepted = action(client,shop,approved,'confirm',actor='owner')
    assert accepted['status'] == 'confirmed'

def test_link_revocation_and_blocking_prevent_orders_without_erasing_history(client,shop,db):
    cart(client,shop); order,_ = checkout(client,shop)
    shop['customer'].status = 'blocked'; shop['customer'].version += 1; db.commit()
    assert client.get('/api/v1/portal/orders/'+order['id'],headers=shop['buyer']).status_code == 200
    assert client.put('/api/v1/portal/cart',headers=shop['buyer'],json=cmd(lines=[])).status_code == 409
    row = db.get(m.CustomerAccess,uuid.UUID(shop['access']['id'])); row.is_active = False; db.commit()
    assert client.get('/api/v1/portal/orders/'+order['id'],headers=shop['buyer']).status_code == 403

def test_customer_scope_covers_orders_reorder_and_enquiry_files(client,shop,db):
    cart(client,shop); order,_ = checkout(client,shop)
    other_customer = master.Customer(company_id=shop['company'],code='OTHER-CUSTOMER',name='Other cafe',legal_name='Other cafe'); db.add(other_customer); db.flush()
    db.add(m.CustomerAccess(company_id=shop['company'],user_id=shop['accounts']['unlinked'].id,customer_id=other_customer.id)); db.commit()
    assert client.get('/api/v1/portal/orders/'+order['id'],headers=shop['unlinked']).status_code == 404
    assert client.get('/api/v1/portal/orders',headers=shop['unlinked']).json()['total'] == 0
    current = client.get('/api/v1/portal/cart',headers=shop['buyer']).json()
    repeated = client.post('/api/v1/portal/orders/'+order['id']+'/reorder',headers=shop['buyer'],json=cmd(version=current['version']))
    assert repeated.status_code == 200,repeated.text
    assert repeated.json()['lines'][0]['product_id'] == str(shop['product'].id)

def test_packaging_enquiry_attachments_submit_review_and_quote(client,shop,db):
    payload = cmd(title='Branded cups',branding_requirements='Two colour logo',quantity='1000',unit='cups')
    created = client.post('/api/v1/portal/enquiries',headers=shop['buyer'],json=payload); assert created.status_code == 200,created.text; item = created.json()
    uploaded = client.post(f"/api/v1/portal/enquiries/{item['id']}/files",headers=shop['buyer'],files={'file':('brand.pdf',b'%PDF-1.4\nBrand spec','application/pdf')})
    assert uploaded.status_code == 200,uploaded.text; item = uploaded.json(); fid = item['files'][0]['id']
    assert client.get(f"/api/v1/portal/enquiries/{item['id']}/files/{fid}",headers=shop['unlinked']).status_code == 403
    submitted = client.post(f"/api/v1/portal/enquiries/{item['id']}/submit",headers=shop['buyer'],json=cmd(version=item['version']))
    assert submitted.status_code == 200,submitted.text; item = submitted.json()
    assert client.post(f"/api/v1/portal/enquiries/{item['id']}/files",headers=shop['buyer'],files={'file':('brand.pdf',b'%PDF-1.4\nSecond','application/pdf')}).status_code == 409
    quote_doc = action(client,shop,create(client,shop,'quotations'),'submit','quotations')
    review = client.post(f"/api/v1/commerce/admin/enquiries/{item['id']}/review",headers=shop['owner'],json=cmd(version=item['version'],status='quoted',quotation_id=quote_doc['id'],response='Offer prepared for your review'))
    assert review.status_code == 200,review.text
    assert review.json()['offer']['code'] == quote_doc['code'] and 'margin' not in str(review.json()['offer'])

def test_account_and_statement_distinguish_verified_balances_from_invoices(client,shop):
    position(client,shop,outstanding='350',overdue='25')
    account = client.get('/api/v1/portal/account',headers=shop['buyer']).json()
    assert Decimal(account['outstanding']) == 350 and account['outstanding_invoice_count'] is None and account['invoices_available'] is False
    cart(client,shop); order,_ = checkout(client,shop,customer_reference='=HYPERLINK("bad")')
    response = client.get(f"/api/v1/portal/statement?starts_on={shop['today']}&ends_on={shop['today']}",headers=shop['buyer'])
    assert response.status_code == 200 and 'not a receivables ledger' in response.text and order['code'] in response.text and "'=HYPERLINK" in response.text

def test_product_documents_are_private_until_image_is_explicitly_published(client,shop):
    uploaded = client.post('/api/v1/masters/products/'+str(shop['product'].id)+'/files',headers=shop['owner'],files={'file':('product.png',b'\x89PNG\r\n\x1a\nimage','image/png')}).json()
    url = f"/api/v1/public/stores/{shop['slug']}/images/{uploaded['id']}"
    assert client.get(url).status_code == 404
    response = client.post('/api/v1/commerce/admin/media',headers=shop['owner'],json=cmd(attachment_id=uploaded['id']))
    assert response.status_code == 200,response.text
    assert client.get(url).status_code == 200
    assert client.get(f"/api/v1/public/stores/{shop['slug']}/products").json()['items'][0]['images'][0]['id'] == uploaded['id']


def test_authorized_admin_can_provision_customer_role_without_becoming_customer(client,shop,db):
    role = db.scalar(select(Role).where(Role.code == 'customer',Role.company_id.is_(None)))
    data = {'email':'new-business-login@example.com','full_name':'New Business Login','password':'A-long-test-password!42','is_active':True,'role_ids':[str(role.id)]}
    created = client.post('/api/v1/admin/users',headers=shop['owner'],json=data)
    assert created.status_code == 200,created.text
    assert client.get('/api/v1/portal/me',headers=shop['owner']).status_code == 403
    assert client.post('/api/v1/admin/users',headers=shop['field'],json={**data,'email':'unauthorized-business@example.com'}).status_code == 403


def test_customer_cannot_see_unsubmitted_internal_drafts(client,shop):
    internal = create(client,shop)
    assert client.get('/api/v1/portal/orders',headers=shop['buyer']).json()['total'] == 0
    assert client.get('/api/v1/portal/orders/'+internal['id'],headers=shop['buyer']).status_code == 404
    cancelled = action(client,shop,internal,'cancel',note='Internal preparation cancelled')
    assert cancelled['status'] == 'cancelled'
    assert client.get('/api/v1/portal/orders/'+internal['id'],headers=shop['buyer']).status_code == 404
    confirmed = action(client,shop,create(client,shop),'confirm')
    assert client.get('/api/v1/portal/orders/'+confirmed['id'],headers=shop['buyer']).status_code == 200


def test_reorder_rejects_changed_sales_unit_and_cross_customer_address(client,shop,db):
    cart(client,shop); priced = quote(client,shop)
    other = master.Customer(company_id=shop['company'],code='OTHER-DELIVERY',name='Other delivery',legal_name='Other delivery'); db.add(other); db.flush()
    address = master.CustomerAddress(customer_id=other.id,label='Private',address={'line1':'Other private address'},is_active=True); db.add(address); db.commit()
    response = client.post('/api/v1/portal/checkout',headers=shop['buyer'],json=cmd(accept_backorder=True,version=priced['cart']['version'],quote_token=priced['quote_token'],customer_reference='P',delivery_address_id=str(address.id)))
    assert response.status_code == 422 and response.json()['error']['code'] == 'invalid_delivery_address'
    order,payload = checkout(client,shop)
    assert client.post('/api/v1/portal/checkout',headers=shop['buyer'],json={**payload,'command_id':str(uuid.uuid4())}).status_code == 409
    carton = db.scalar(select(master.Uom).where(master.Uom.company_id == shop['company'],master.Uom.code == 'CTN'))
    shop['product'].sales_uom_id = carton.id; shop['product'].sales_conversion_factor = 12; shop['product'].version += 1; db.commit()
    current = client.get('/api/v1/portal/cart',headers=shop['buyer']).json()
    repeated = client.post('/api/v1/portal/orders/'+order['id']+'/reorder',headers=shop['buyer'],json=cmd(version=current['version']))
    assert repeated.status_code == 409 and repeated.json()['error']['code'] == 'reorder_uom_changed'


def test_approved_offer_lookup_hydrates_only_authorized_customer_selection(client,sales,db):
    quote=action(client,sales,create(client,sales,'quotations'),'submit','quotations')
    other=master.Customer(company_id=sales['company'],code='OTHER-OFFER-CUSTOMER',name='Other customer',legal_name='Other customer')
    db.add(other);db.commit()
    path='/api/v1/commerce/admin/quotations'
    params={'customer_id':str(sales['customer'].id),'include':quote['id'],'q':'unrelated-search'}
    result=client.get(path,params=params,headers=sales['owner']);assert result.status_code==200,result.text
    assert [r['id'] for r in result.json()]==[quote['id']]
    assert client.get(path,params={**params,'customer_id':str(other.id)},headers=sales['owner']).json()==[]
    assert client.get(path,params=params,headers=sales['other']).status_code==404
    assert client.get(path,params=params,headers=sales['field']).status_code==403
    assert client.get(path,params={**params,'include':str(uuid.uuid4())},headers=sales['owner']).json()==[]

def save_config(client,shop,**groups):
    current = client.get('/api/v1/commerce/admin/settings',headers=shop['owner']).json()
    config = {**current['config'],**{k:{**current['config'][k],**v} for k,v in groups.items()}}
    response = client.put('/api/v1/commerce/admin/settings',headers=shop['owner'],json=cmd(slug=current['slug'],title=current['title'],introduction=current['introduction'],is_enabled=True,version=current['version'],fulfilment=current['fulfilment'],config=config))
    return response

def test_store_config_defaults_publish_and_validate(client,shop):
    public = client.get(f"/api/v1/public/stores/{shop['slug']}").json()
    assert public['config']['branding']['accent'] == 'teal' and len(public['config']['home']['usps']) == 4 and public['config']['catalogue']['page_size'] == 24
    response = save_config(client,shop,branding={'accent':'navy','mark':'BS'},announcement={'enabled':True,'text':'Same-day dispatch before 2 pm','link_url':'/shop'},catalogue={'page_size':12,'sort':'code'})
    assert response.status_code == 200,response.text
    public = client.get(f"/api/v1/public/stores/{shop['slug']}").json()['config']
    assert public['branding']['accent'] == 'navy' and public['announcement']['text'].startswith('Same-day')
    assert client.get(f"/api/v1/public/stores/{shop['slug']}/products").json()['page_size'] == 12
    assert save_config(client,shop,branding={'accent':'neon'}).status_code == 422
    assert save_config(client,shop,announcement={'link_url':'javascript:alert(1)'}).status_code == 422
    assert save_config(client,shop,checkout={'delivery_methods':[]}).status_code == 422
    assert save_config(client,shop,home={'featured_category_ids':[str(uuid.uuid4())]}).status_code in (404,422)

def test_checkout_rules_and_feature_switches_are_enforced(client,shop):
    assert save_config(client,shop,checkout={'delivery_methods':['pickup'],'require_reference':True,'min_lead_days':2},features={'reorder':False,'packaging_enquiries':False}).status_code == 200
    cart(client,shop); priced = quote(client,shop)
    base = dict(accept_backorder=True,version=priced['cart']['version'],quote_token=priced['quote_token'])
    response = client.post('/api/v1/portal/checkout',headers=shop['buyer'],json=cmd(**base,customer_reference='PO-1',delivery_method='delivery'))
    assert response.status_code == 422 and response.json()['error']['code'] == 'delivery_method_unavailable'
    response = client.post('/api/v1/portal/checkout',headers=shop['buyer'],json=cmd(**base,customer_reference='',delivery_method='pickup'))
    assert response.json()['error']['code'] == 'reference_required'
    from datetime import date
    response = client.post('/api/v1/portal/checkout',headers=shop['buyer'],json=cmd(**base,customer_reference='PO-1',delivery_method='pickup',delivery_date=date.today().isoformat()))
    assert response.json()['error']['code'] == 'delivery_date_too_soon'
    response = client.post('/api/v1/portal/checkout',headers=shop['buyer'],json=cmd(**base,customer_reference='PO-1',delivery_method='pickup'))
    assert response.status_code == 200,response.text
    order = response.json()
    response = client.post(f"/api/v1/portal/orders/{order['id']}/reorder",headers=shop['buyer'],json=cmd(version=None,lines=[]))
    assert response.status_code == 409 and response.json()['error']['code'] == 'reorder_disabled'
    response = client.post('/api/v1/portal/enquiries',headers=shop['buyer'],json=cmd(title='Cups',branding_requirements='Logo',quantity='1000',unit='pieces'))
    assert response.status_code == 409 and response.json()['error']['code'] == 'enquiries_disabled'

def test_customer_can_find_own_order_by_number_or_reference(client,shop):
    cart(client,shop); order,_ = checkout(client,shop)
    find = lambda q: client.get('/api/v1/portal/orders',params={'q':q},headers=shop['buyer']).json()
    assert [r['id'] for r in find(order['code'])['items']] == [order['id']]
    assert find(order['code'].lower())['total'] == 1
    if order['customer_reference']: assert find(order['customer_reference'])['total'] == 1
    assert find('NO-SUCH-ORDER')['total'] == 0
