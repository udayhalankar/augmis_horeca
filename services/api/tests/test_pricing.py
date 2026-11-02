from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
import uuid

import pytest
from sqlalchemy import delete, func, select

from app.admin.models import CompanySettings
from app.db.models import AuditEvent, Role
from app.masters.models import Customer, PriceList, Product, ProductCategory, Uom
from app.masters.service import seed_company
from app.pricing.models import CommercialPolicy
from test_foundation import sign_in, header

D = Decimal
TODAY = datetime.now(ZoneInfo('Asia/Kolkata')).date()


@pytest.fixture
def pricing(client, accounts, db):
    company_id = accounts['owner'].company_id
    seed_company(db, company_id)
    ea = db.scalar(select(Uom).where(Uom.company_id == company_id, Uom.code == 'EA'))
    carton = db.scalar(select(Uom).where(Uom.company_id == company_id, Uom.code == 'CTN'))
    lists = {p.code: p for p in db.scalars(select(PriceList).where(PriceList.company_id == company_id))}
    category = ProductCategory(company_id=company_id, code='FOOD', name='Food')
    db.add(category); db.flush()
    sub = ProductCategory(company_id=company_id, code='OIL', name='Oils', parent_id=category.id)
    db.add(sub); db.flush()
    product = Product(company_id=company_id, code='OIL-1', name='Cooking oil', category_id=category.id,
        subcategory_id=sub.id, uom_id=ea.id, sales_uom_id=carton.id, purchase_uom_id=carton.id,
        conversion_factor=12, sales_conversion_factor=12, standard_cost=60, standard_selling_price=100,
        minimum_margin=20, gst_rate=18, publish_to_ecommerce=True)
    customer = Customer(company_id=company_id, code='CAFE-1', name='Cafe One', legal_name='Cafe One LLP',
        price_list_id=lists['STANDARD'].id)
    db.add_all([product, customer]); db.flush()
    policy = db.get(CommercialPolicy, company_id)
    policy.maximum_salesperson_discount = 10
    policy.approval_threshold = 25
    policy.minimum_order = 500
    policy.free_delivery_threshold = 1000
    db.commit()
    return {'headers': header(sign_in(client, accounts)), 'product': product, 'customer': customer, 'ea': ea,
            'carton': carton, 'lists': lists, 'category': category, 'sub': sub, 'company_id': company_id}


def rule(client, pricing, key, values):
    response = client.post('/api/v1/pricing/' + key, headers=pricing['headers'], json=values)
    assert response.status_code == 200, response.text
    return response.json()


def quote(client, p, **changes):
    response = client.post('/api/v1/pricing/calculate', headers=p['headers'], json={
        'customer_id': str(p['customer'].id), 'product_id': str(p['product'].id), 'quantity': '1', **changes})
    assert response.status_code == 200, response.text
    return response.json()


def basket(client, p, lines, **changes):
    response = client.post('/api/v1/pricing/basket', headers=p['headers'], json={
        'customer_id': str(p['customer'].id), 'lines': lines, **changes})
    assert response.status_code == 200, response.text
    return response.json()


def item_scope(p, list_code='STANDARD'):
    return {'price_list_id': str(p['lists'][list_code].id), 'product_id': str(p['product'].id), 'uom_id': str(p['carton'].id)}


def test_standard_fallback_converts_sales_uom_and_exact_tax_margin(client, pricing):
    result = quote(client, pricing, quantity='2')
    assert result['price_source'] == 'product_standard_price'
    assert D(result['base_quantity']) == 24
    assert D(result['final_unit_price']) == 1200
    assert D(result['net_amount']) == 2400 and D(result['tax_amount']) == 432
    assert D(result['line_total']) == 2832
    assert D(result['cost_amount']) == 1440 and D(result['margin_percent']) == 40
    assert result['approval_required'] is False and result['order_checks_evaluated'] is False
    assert result['steps'][0]['rule_id'] == str(pricing['product'].id)


def test_price_list_contract_precedence_and_nearest_category_discount(client, pricing):
    p = pricing
    rule(client, p, 'price-items', {**item_scope(p), 'unit_price': '1100'})
    rule(client, p, 'category-discounts', {'customer_id': str(p['customer'].id), 'category_id': str(p['category'].id), 'discount_percent': '10'})
    nearest = rule(client, p, 'category-discounts', {'customer_id': str(p['customer'].id), 'category_id': str(p['sub'].id), 'discount_percent': '5'})
    result = quote(client, p)
    assert D(result['final_unit_price']) == 1045
    assert result['steps'][1]['rule_id'] == nearest['id']
    contract = rule(client, p, 'customer-prices', {'customer_id': str(p['customer'].id), 'product_id': str(p['product'].id),
        'uom_id': str(p['carton'].id), 'unit_price': '990'})
    result = quote(client, p)
    assert D(result['final_unit_price']) == 990 and result['price_source'] == 'customer_product_price'
    assert result['steps'][0]['rule_id'] == contract['id']
    assert not any(step['kind'] == 'category_discount' for step in result['steps'])


def test_wholesale_key_account_ecommerce_lists_require_real_prices(client, pricing, db):
    p = pricing
    assert {p['lists'][key].price_type for key in ('STANDARD', 'WHOLESALE', 'KEY_ACCOUNT', 'ECOMMERCE')} == {'standard', 'wholesale', 'key_account', 'ecommerce'}
    for code, amount in [('WHOLESALE', '1000'), ('KEY_ACCOUNT', '900'), ('ECOMMERCE', '1250')]:
        response = client.post('/api/v1/pricing/calculate', headers=p['headers'], json={'customer_id': str(p['customer'].id),
            'product_id': str(p['product'].id), 'quantity': 1, 'price_list_id': str(p['lists'][code].id)})
        assert response.status_code == 409 and response.json()['error']['code'] == 'price_not_configured'
        rule(client, p, 'price-items', {**item_scope(p, code), 'unit_price': amount})
        assert D(quote(client, p, price_list_id=str(p['lists'][code].id))['final_unit_price']) == D(amount)
    p['customer'].price_list_id = None
    db.commit()
    result = quote(client, p, channel='ecommerce')
    assert result['price_list_id'] == str(p['lists']['ECOMMERCE'].id)
    assert D(result['final_unit_price']) == 1250


def test_effective_dates_inclusive_gaps_and_quote_expiry(client, pricing):
    p = pricing
    start, end = TODAY, TODAY + timedelta(days=2)
    rule(client, p, 'customer-prices', {'customer_id': str(p['customer'].id), 'product_id': str(p['product'].id),
        'uom_id': str(p['carton'].id), 'unit_price': '950', 'effective_from': start.isoformat(), 'effective_to': end.isoformat()})
    for day in (start, end):
        result = quote(client, p, pricing_date=day.isoformat())
        assert D(result['final_unit_price']) == 950 and result['quote_valid_until'] == end.isoformat()
    assert D(quote(client, p, pricing_date=(start - timedelta(days=1)).isoformat())['final_unit_price']) == 1200
    assert D(quote(client, p, pricing_date=(end + timedelta(days=1)).isoformat())['final_unit_price']) == 1200


@pytest.mark.parametrize('qty,discount', [('1', '0'), ('5', '0'), ('6', '5'), ('20', '5'), ('21', '10'), ('100', '10')])
def test_configurable_carton_slab_boundaries(client, pricing, qty, discount):
    p = pricing
    for lo, hi, percent in [('1', '5', '0'), ('6', '20', '5'), ('21', None, '10')]:
        rule(client, p, 'quantity-slabs', {'product_id': str(p['product'].id), 'uom_id': str(p['carton'].id),
             'min_quantity': lo, 'max_quantity': hi, 'discount_percent': percent})
    result = quote(client, p, quantity=qty)
    assert D(result['final_unit_price']) == D(1200) * (1 - D(discount) / 100)


def test_slab_scope_conversion_and_fixed_price_never_increases_contract(client, pricing):
    p = pricing
    general = {'product_id': str(p['product'].id), 'uom_id': str(p['carton'].id), 'min_quantity': '6', 'discount_percent': '5'}
    rule(client, p, 'quantity-slabs', general)
    specific = rule(client, p, 'quantity-slabs', {**general, 'customer_id': str(p['customer'].id), 'discount_percent': '10'})
    result = quote(client, p, quantity='72', uom_id=str(p['ea'].id))
    assert D(result['final_unit_price']) == 90
    assert next(step for step in result['steps'] if step['kind'] == 'quantity_slab')['rule_id'] == specific['id']
    rule(client, p, 'customer-prices', {'customer_id': str(p['customer'].id), 'product_id': str(p['product'].id), 'uom_id': str(p['carton'].id), 'unit_price': '800'})
    values = {**specific['values'], 'adjustment_type': 'price', 'unit_price': '900', 'discount_percent': '0'}
    assert client.put('/api/v1/pricing/quantity-slabs/' + specific['id'], headers=p['headers'], json=values).status_code == 200
    assert D(quote(client, p, quantity='6')['final_unit_price']) == 800


def test_overlap_validation_stale_updates_and_inactive_rules(client, pricing):
    p = pricing
    values = {**item_scope(p), 'unit_price': '1000', 'effective_from': TODAY.isoformat(), 'effective_to': (TODAY + timedelta(days=2)).isoformat()}
    first = rule(client, p, 'price-items', values)
    overlap = {**values, 'effective_from': values['effective_to'], 'effective_to': (TODAY + timedelta(days=3)).isoformat()}
    response = client.post('/api/v1/pricing/price-items', headers=p['headers'], json=overlap)
    assert response.status_code == 409 and response.json()['error']['code'] == 'overlapping_pricing_rule'
    future = {**values, 'effective_from': (TODAY + timedelta(days=3)).isoformat(), 'effective_to': None}
    rule(client, p, 'price-items', future)
    edited = {**first['values'], 'is_active': False}
    assert client.put('/api/v1/pricing/price-items/' + first['id'], headers=p['headers'], json=edited).status_code == 200
    assert client.put('/api/v1/pricing/price-items/' + first['id'], headers=p['headers'], json=edited).status_code == 409
    assert D(quote(client, p)['final_unit_price']) == 1200
    slab = {'product_id': str(p['product'].id), 'uom_id': str(p['carton'].id), 'min_quantity': '1', 'max_quantity': '5'}
    rule(client, p, 'quantity-slabs', slab)
    assert client.post('/api/v1/pricing/quantity-slabs', headers=p['headers'], json={**slab, 'uom_id': str(p['ea'].id), 'min_quantity': '12', 'max_quantity': '60'}).status_code == 409


def test_promotions_dates_targets_priority_and_no_stacking(client, pricing):
    p = pricing
    active = {'effective_from': TODAY.isoformat(), 'effective_to': (TODAY + timedelta(days=1)).isoformat()}
    rule(client, p, 'promotions', {**active, 'name': 'General category 10', 'category_id': str(p['category'].id), 'discount_percent': '10'})
    rule(client, p, 'promotions', {**active, 'name': 'Product 20', 'product_id': str(p['product'].id), 'discount_percent': '20'})
    targeted = rule(client, p, 'promotions', {**active, 'name': 'Priority customer 15', 'product_id': str(p['product'].id),
        'customer_id': str(p['customer'].id), 'discount_percent': '15', 'priority': 1})
    result = quote(client, p)
    assert D(result['final_unit_price']) == 1020
    assert [step['rule_id'] for step in result['steps'] if step['kind'] == 'promotion'] == [targeted['id']]
    assert D(quote(client, p, pricing_date=(TODAY + timedelta(days=2)).isoformat())['final_unit_price']) == 1200


def test_cumulative_discounts_margin_and_approval_no_client_bypass(client, pricing):
    p = pricing
    rule(client, p, 'promotions', {'name': 'Promotion', 'product_id': str(p['product'].id), 'discount_percent': '20',
        'effective_from': TODAY.isoformat(), 'effective_to': (TODAY + timedelta(days=1)).isoformat()})
    result = quote(client, p, salesperson_discount='20')
    assert D(result['final_unit_price']) == 768
    assert D(result['discount_percent']) == 36
    assert set(result['approval_reasons']) == {'below_minimum_margin', 'salesperson_discount_limit_exceeded', 'discount_approval_threshold_exceeded'}
    assert D(result['margin_percent']) == D('6.25')
    below = quote(client, p, salesperson_discount='40')
    assert 'below_minimum_margin' in below['approval_reasons']
    assert client.post('/api/v1/pricing/calculate', headers=p['headers'], json={'customer_id': str(p['customer'].id),
        'product_id': str(p['product'].id), 'quantity': 1, 'approval_required': False, 'final_unit_price': '1'}).status_code == 422


def test_basket_order_thresholds_currency_totals_and_simulation(client, pricing):
    p = pricing
    line = {'product_id': str(p['product'].id), 'uom_id': str(p['ea'].id), 'quantity': '3'}
    first = basket(client, p, [line])
    assert first['minimum_order_met'] is False and first['free_delivery_eligible'] is False
    assert first['can_proceed'] is False and first['blocking_reasons'] == ['minimum_order_not_met']
    result = basket(client, p, [{**line, 'quantity': '5'}, {**line, 'quantity': '5'}])
    assert result['minimum_order_met'] is True and result['free_delivery_eligible'] is True and result['can_proceed'] is True
    assert D(result['net_amount']) == 1000 and D(result['tax_amount']) == 180 and D(result['total_before_delivery']) == 1180
    assert basket(client, p, [{**line, 'quantity': '12'}], pricing_date=TODAY.isoformat())['blocking_reasons'] == ['simulation_requires_live_repricing']


def test_consistent_shared_service_across_crm_commerce_sales(client, pricing):
    p = pricing
    rule(client, p, 'price-items', {**item_scope(p), 'unit_price': '1000'})
    values = {'customer_id': str(p['customer'].id), 'product_id': str(p['product'].id), 'quantity': '6'}
    results = []
    for channel in ('crm', 'commerce', 'sales'):
        response = client.post(f'/api/v1/{channel}/pricing', headers=p['headers'], json=values)
        assert response.status_code == 200, response.text
        results.append(response.json())
    for field in ('final_unit_price', 'tax_amount', 'discount_amount', 'margin_percent', 'approval_required', 'steps'):
        assert results[0][field] == results[1][field] == results[2][field]


def test_permissions_tenant_isolation_and_simulation_restrictions(client, pricing, accounts, db):
    p = pricing
    configured = rule(client, p, 'price-items', {**item_scope(p), 'unit_price': '1000'})
    other = header(sign_in(client, accounts, 'other'))
    assert client.get('/api/v1/pricing/price-items/' + configured['id'], headers=other).status_code == 404
    assert client.get('/api/v1/pricing/price-items', headers=other).json()['total'] == 0
    values = {'customer_id': str(p['customer'].id), 'product_id': str(p['product'].id), 'quantity': 1}
    assert client.post('/api/v1/pricing/calculate', headers=other, json=values).status_code == 404
    field = header(sign_in(client, accounts, 'field'))
    assert client.post('/api/v1/pricing/calculate', headers=field, json=values).status_code == 200
    assert client.post('/api/v1/pricing/price-items', headers=field, json={**item_scope(p), 'unit_price': '1'}).status_code == 403
    assert client.post('/api/v1/pricing/calculate', headers=field, json={**values, 'pricing_date': TODAY.isoformat()}).status_code == 403
    assert client.post('/api/v1/pricing/calculate', headers=field, json={**values, 'price_list_id': str(p['lists']['STANDARD'].id)}).status_code == 403
    accounts['field'].roles = [db.scalar(select(Role).where(Role.code == 'customer', Role.company_id.is_(None)))]
    db.commit()
    assert client.post('/api/v1/commerce/pricing', headers=field, json=values).status_code == 403
    assert client.post('/api/v1/pricing/calculate', json=values).status_code == 401


def test_rule_references_cannot_cross_company_and_search_audit_work(client, pricing, accounts, db):
    p = pricing
    other_customer = Customer(company_id=accounts['other'].company_id, code='OTHER', name='Other', legal_name='Other')
    db.add(other_customer); db.commit()
    values = {'customer_id': str(other_customer.id), 'product_id': str(p['product'].id), 'uom_id': str(p['ea'].id), 'unit_price': '1'}
    assert client.post('/api/v1/pricing/customer-prices', headers=p['headers'], json=values).status_code == 404
    configured = rule(client, p, 'price-items', {**item_scope(p), 'unit_price': '1000'})
    result = client.get('/api/v1/pricing/price-items?q=OIL-1', headers=p['headers']).json()
    assert result['total'] == 1 and result['items'][0]['id'] == configured['id']
    assert 'Cooking oil' in result['items'][0]['labels']['product_id']
    events = client.get('/api/v1/admin/audit?q=pricing.price-items.created', headers=p['headers']).json()['items']
    assert events[0]['after_data']['unit_price'] == '1000' or D(str(events[0]['after_data']['unit_price'])) == 1000


def test_tax_exemption_disabled_gst_currency_and_invalid_uom(client, pricing, db):
    p = pricing
    p['customer'].tax_status = 'exempt'; db.commit()
    assert D(quote(client, p)['tax_amount']) == 0
    p['customer'].tax_status = 'unregistered'
    settings = db.get(CompanySettings, p['company_id']); settings.gst_enabled = False; db.commit()
    assert quote(client, p)['tax_treatment'] == 'company_gst_disabled'
    p['lists']['STANDARD'].currency = 'USD'; db.commit()
    values = {'customer_id': str(p['customer'].id), 'product_id': str(p['product'].id), 'quantity': 1}
    assert client.post('/api/v1/pricing/calculate', headers=p['headers'], json=values).status_code == 422
    p['lists']['STANDARD'].currency = 'INR'; db.commit()
    kg = db.scalar(select(Uom).where(Uom.company_id == p['company_id'], Uom.code == 'KG'))
    assert client.post('/api/v1/pricing/calculate', headers=p['headers'], json={**values, 'uom_id': str(kg.id)}).status_code == 422
    assert client.post('/api/v1/pricing/calculate', headers=p['headers'], json={**values, 'quantity': '1.5'}).status_code == 422


@pytest.mark.parametrize('change', [{'quantity': '0'}, {'quantity': '-1'}, {'quantity': 'NaN'}, {'salesperson_discount': '101'}])
def test_invalid_pricing_inputs_rejected(client, pricing, change):
    p = pricing
    response = client.post('/api/v1/pricing/calculate', headers=p['headers'], json={
        'customer_id': str(p['customer'].id), 'product_id': str(p['product'].id), 'quantity': '1', **change})
    assert response.status_code == 422


def test_policy_version_limits_and_seed_preserve_configuration(client, pricing, db):
    p = pricing
    endpoint = '/api/v1/pricing/policy'
    policy = client.get(endpoint, headers=p['headers']).json()
    changed = {**policy, 'maximum_salesperson_discount': '15', 'quote_validity_days': 14}
    response = client.put(endpoint, headers=p['headers'], json=changed)
    assert response.status_code == 200, response.text
    assert client.put(endpoint, headers=p['headers'], json=changed).status_code == 409
    seed_company(db, p['company_id']); db.commit()
    saved = client.get(endpoint, headers=p['headers']).json()
    assert D(saved['maximum_salesperson_discount']) == 15 and saved['quote_validity_days'] == 14


def test_basket_slab_eligibility_aggregates_split_lines_across_uoms(client, pricing):
    p = pricing
    rule(client, p, 'quantity-slabs', {'product_id': str(p['product'].id), 'uom_id': str(p['carton'].id),
        'min_quantity': '6', 'discount_percent': '10'})
    result = basket(client, p, [{'product_id': str(p['product'].id), 'quantity': '3'},
        {'product_id': str(p['product'].id), 'quantity': '36', 'uom_id': str(p['ea'].id)}])
    assert D(result['net_amount']) == 6480
    assert [D(line['discount_percent']) for line in result['lines']] == [10, 10]
    assert all(any(step['kind'] == 'quantity_slab' for step in line['steps']) for line in result['lines'])


def test_product_master_changes_cannot_orphan_prices_or_overlap_slabs(client, pricing):
    p = pricing
    rule(client, p, 'price-items', {**item_scope(p), 'unit_price': '1000'})
    product = client.get('/api/v1/masters/products/' + str(p['product'].id), headers=p['headers']).json()
    data = {**product['values'], 'purchase_uom_id': str(p['ea'].id), 'sales_uom_id': str(p['ea'].id),
            'conversion_factor': '1', 'sales_conversion_factor': '1'}
    response = client.put('/api/v1/masters/products/' + str(p['product'].id), headers=p['headers'], json=data)
    assert response.status_code == 409 and response.json()['error']['code'] == 'pricing_uom_in_use'
    rule(client, p, 'quantity-slabs', {'product_id': str(p['product'].id), 'uom_id': str(p['carton'].id), 'min_quantity': '1', 'max_quantity': '5'})
    rule(client, p, 'quantity-slabs', {'product_id': str(p['product'].id), 'uom_id': str(p['ea'].id), 'min_quantity': '100', 'max_quantity': '200'})
    data = {**product['values'], 'conversion_factor': '24', 'sales_conversion_factor': '24'}
    response = client.put('/api/v1/masters/products/' + str(p['product'].id), headers=p['headers'], json=data)
    assert response.status_code == 409 and response.json()['error']['code'] == 'slab_conversion_conflict'


def test_header_write_permissions_free_prices_and_live_status_checks(client, pricing, accounts, db):
    p = pricing
    field = header(sign_in(client, accounts, 'field'))
    response = client.post('/api/v1/masters/price-lists', headers=field, json={'name': 'Unauthorized price list'})
    assert response.status_code == 403
    rule(client, p, 'price-items', {**item_scope(p), 'unit_price': '0'})
    result = quote(client, p)
    assert result['margin_percent'] is None and result['approval_reasons'] == ['below_minimum_margin']
    p['customer'].status = 'blocked'; db.commit()
    values = {'customer_id': str(p['customer'].id), 'product_id': str(p['product'].id), 'quantity': '1'}
    assert client.post('/api/v1/pricing/calculate', headers=p['headers'], json=values).status_code == 409
    p['customer'].status = 'active'; p['product'].publish_to_ecommerce = False; db.commit()
    assert client.post('/api/v1/commerce/pricing', headers=p['headers'], json=values).status_code == 409
    p['product'].is_active = False; db.commit()
    assert client.post('/api/v1/pricing/calculate', headers=p['headers'], json=values).status_code == 409


@pytest.fixture
def committed_pricing_company(engine):
    """Own, disposable rows visible to multiple database connections."""
    from sqlalchemy.orm import Session
    from app.db.models import Company, User
    from app.admin.models import DocumentSequence
    from app.masters.models import CustomerType, PaymentTerm
    assert engine.url.database.endswith('_test')
    company_id, actor_id, product_id, customer_id = [uuid.uuid4() for _ in range(4)]
    with Session(engine) as db:
        db.add(Company(id=company_id, name='Isolated pricing concurrency test'))
        db.flush()
        seed_company(db, company_id)
        uom = db.scalar(select(Uom).where(Uom.company_id == company_id, Uom.code == 'EA'))
        price_list = db.scalar(select(PriceList).where(PriceList.company_id == company_id, PriceList.code == 'STANDARD'))
        db.add_all([User(id=actor_id, company_id=company_id, email=f'{actor_id}@concurrency.example.com', full_name='Concurrency test actor', password_hash='unused-test-only'),
            Product(id=product_id, company_id=company_id, code='P', name='Test product', uom_id=uom.id,
                purchase_uom_id=uom.id, sales_uom_id=uom.id, standard_cost=60, standard_selling_price=100),
            Customer(id=customer_id, company_id=company_id, code='C', name='Test customer', legal_name='Test customer', price_list_id=price_list.id)])
        db.commit()
        uom_id, list_id = uom.id, price_list.id
    yield {'company_id': company_id, 'actor_id': actor_id, 'product_id': product_id, 'customer_id': customer_id,
           'uom_id': uom_id, 'price_list_id': list_id}
    from app.pricing.models import PriceListItem
    with Session(engine) as db:
        for model in (AuditEvent, PriceListItem, Product, Customer, CommercialPolicy, CompanySettings,
                      DocumentSequence, CustomerType, PaymentTerm, PriceList, Uom, User):
            db.execute(delete(model).where(model.company_id == company_id))
        db.execute(delete(Company).where(Company.id == company_id))
        db.commit()


def test_concurrent_overlapping_rule_creation_allows_only_one(engine, committed_pricing_company):
    from concurrent.futures import ThreadPoolExecutor
    from fastapi import HTTPException
    from sqlalchemy.orm import Session
    from app.db.models import User
    from app.pricing.configuration import save_rule
    from app.pricing.models import PriceListItem
    from app.pricing.registry import BY_KEY
    from app.pricing.schemas import PriceItemInput
    data = committed_pricing_company
    payload = PriceItemInput(price_list_id=data['price_list_id'], product_id=data['product_id'], uom_id=data['uom_id'], unit_price='90')
    def create(_):
        with Session(engine) as db:
            actor = db.get(User, data['actor_id'])
            try:
                save_rule(db, BY_KEY['price-items'], payload, actor, str(uuid.uuid4()))
                return 200
            except HTTPException as exc:
                db.rollback()
                return exc.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(create, range(2))) == [200, 409]
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(PriceListItem).where(PriceListItem.company_id == data['company_id'])) == 1


def test_pricing_read_holds_consistent_policy_until_writer_can_commit(engine, committed_pricing_company):
    from concurrent.futures import ThreadPoolExecutor, TimeoutError
    from threading import Event
    from sqlalchemy.orm import Session
    from app.db.models import User
    from app.pricing import engine as pricing_engine
    from app.pricing.configuration import policy_values, save_policy
    from app.pricing.schemas import PolicyInput, PricingInput
    data = committed_pricing_company
    started, release, writer_started = Event(), Event(), Event()
    request = PricingInput(customer_id=data['customer_id'], product_id=data['product_id'], quantity='1')
    def read():
        with Session(engine) as db:
            actor = db.get(User, data['actor_id'])
            context = pricing_engine.context(db, request, actor)
            started.set()
            assert release.wait(5)
            return pricing_engine.price_line(context, request)
    def write():
        with Session(engine) as db:
            actor = db.get(User, data['actor_id'])
            payload = PolicyInput(**{**policy_values(db.get(CommercialPolicy, data['company_id'])), 'minimum_margin': '50'})
            writer_started.set()
            return save_policy(db, payload, actor, str(uuid.uuid4()))
    with ThreadPoolExecutor(max_workers=2) as pool:
        reader = pool.submit(read)
        assert started.wait(5)
        writer = pool.submit(write)
        try:
            assert writer_started.wait(5)
            with pytest.raises(TimeoutError):
                writer.result(timeout=0.15)
        finally:
            release.set()
        old = reader.result(timeout=5)
        assert old.policy_version == 1 and old.approval_required is False
        assert writer.result(timeout=5)['version'] == 2
    with Session(engine) as db:
        current = pricing_engine.calculate(db, request, db.get(User, data['actor_id']))
        assert current.policy_version == 2 and current.approval_reasons == ['below_minimum_margin']
