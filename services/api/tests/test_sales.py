import uuid
from datetime import timedelta
from decimal import Decimal as D
import pytest
from sqlalchemy import select
from app.admin.models import CompanySettings
from app.crm.models import WorkPlan
from app.db.models import AuditEvent, Role, User, utcnow
from app.masters import models as master
from app.masters.service import seed_company
from app.pricing.models import CommercialPolicy, PriceListItem
from app.sales import models as m
from test_foundation import sign_in, header

@pytest.fixture
def sales(client, accounts, db):
    company = accounts['owner'].company_id; seed_company(db, company)
    ea = db.scalar(select(master.Uom).where(master.Uom.company_id == company, master.Uom.code == 'EA'))
    term = db.scalar(select(master.PaymentTerm).where(master.PaymentTerm.company_id == company, master.PaymentTerm.code == 'NET7'))
    product = master.Product(company_id=company, code='SO-PRODUCT', name='Sales product', uom_id=ea.id,
        purchase_uom_id=ea.id, sales_uom_id=ea.id, standard_cost=60, standard_selling_price=100, gst_rate=18, publish_to_ecommerce=True)
    customer = master.Customer(company_id=company, code='SO-CUSTOMER', name='Sales cafe', legal_name='Sales cafe LLP',
        sales_executive_id=accounts['field'].id, credit_limit=1000, payment_term_id=term.id,
        billing_address={'line1': '12 Market Road', 'city': 'Bengaluru', 'country': 'India'})
    finance_role = db.scalar(select(Role).where(Role.code == 'finance', Role.company_id.is_(None)))
    finance = User(company_id=company, email='finance@example.com', full_name='Test Finance', password_hash=accounts['field'].password_hash, roles=[finance_role])
    db.add_all([product, customer, finance]); db.flush()
    ecommerce = db.scalar(select(master.PriceList).where(master.PriceList.company_id == company, master.PriceList.price_type == 'ecommerce'))
    db.add(PriceListItem(company_id=company, price_list_id=ecommerce.id, product_id=product.id, uom_id=ea.id, unit_price=100))
    db.commit(); accounts['finance'] = finance
    day = client.get('/api/v1/crm/field-state', headers=header(sign_in(client, accounts))).json()['today']
    return {'owner': header(sign_in(client, accounts)), 'field': header(sign_in(client, accounts, 'field')),
        'finance': header(sign_in(client, accounts, 'finance')), 'other': header(sign_in(client, accounts, 'other')),
        'customer': customer, 'product': product, 'uom': ea, 'term': term, 'today': day, 'company': company, 'accounts': accounts}


def body(sales, **changes):
    return {'command_id': str(uuid.uuid4()), 'customer_id': str(sales['customer'].id), 'delivery_method': 'delivery',
            'lines': [{'product_id': str(sales['product'].id), 'quantity': '1'}], **changes}

def cmd(item=None, **changes):
    return {'command_id': str(uuid.uuid4()), **({'version': item['version']} if item else {}), **changes}

def create(client, sales, kind='orders', actor='field', **changes):
    data = body(sales, **changes)
    response = client.post('/api/v1/sales/'+kind, headers=sales[actor], json=data)
    assert response.status_code == 200, response.text
    return response.json()

def action(client, sales, item, action, kind='orders', actor='field', **changes):
    response = client.post(f"/api/v1/sales/{kind}/{item['id']}/{action}", headers=sales[actor], json=cmd(item, **changes))
    assert response.status_code == 200, response.text
    return response.json()

def position(client, sales, **changes):
    data = {'command_id': str(uuid.uuid4()), 'customer_id': str(sales['customer'].id), 'as_of_date': sales['today'],
            'outstanding': '0', 'overdue': '0', 'source_reference': 'Verified test opening statement', **changes}
    response = client.post('/api/v1/sales/credit-positions', headers=sales['finance'], json=data)
    assert response.status_code == 200, response.text
    return response.json()

def accepted(client, sales, **changes):
    position(client, sales)
    order = action(client, sales, create(client, sales, **changes), 'confirm')
    return action(client, sales, order, 'release-credit')


def test_server_pricing_numbering_authority_replay_and_scope(client, sales):
    data = body(sales); response = client.post('/api/v1/sales/orders', headers=sales['field'], json=data)
    assert response.status_code == 200, response.text
    order = response.json(); assert order['code'].startswith('SO-') and D(order['snapshot']['total_amount']) == 118
    assert client.post('/api/v1/sales/orders', headers=sales['field'], json=data).json() == order
    assert client.post('/api/v1/sales/orders', headers=sales['field'], json={**data, 'notes': 'Changed replay'}).status_code == 409
    assert client.post('/api/v1/sales/orders', headers=sales['field'], json={**body(sales), 'total_amount': 1}).status_code == 422
    assert client.get('/api/v1/sales/orders/'+order['id'], headers=sales['other']).status_code == 404
    assert client.get('/api/v1/sales/orders/'+order['id'], headers=sales['field']).status_code == 200
    assert client.get('/api/v1/sales/orders?q=Sales%20cafe', headers=sales['field']).json()['total'] == 1


def test_quotation_revisions_preserve_history_and_reset_approval(client, sales):
    quote = create(client, sales, 'quotations')
    approved = action(client, sales, quote, 'submit', 'quotations')
    assert approved['status'] == 'approved'
    response = client.put('/api/v1/sales/quotations/'+quote['id'], headers=sales['field'], json=body(sales, version=approved['version'], revision_note='Increase quantity', lines=[{'product_id': str(sales['product'].id), 'quantity': 2}]))
    assert response.status_code == 200, response.text
    revised = response.json(); assert revised['current_revision'] == 2 and revised['status'] == 'draft'
    assert D(revised['snapshot']['total_amount']) == 236
    old = client.get('/api/v1/sales/quotations/'+quote['id']+'/revisions/1', headers=sales['field']).json()
    assert old['current_revision'] == 1 and D(old['snapshot']['total_amount']) == 118
    assert len(client.get('/api/v1/sales/quotations/'+quote['id']+'/revisions', headers=sales['field']).json()) == 2
    assert any(e['action'] == 'quotation.revised' for e in revised['history'])
    assert client.put('/api/v1/sales/quotations/'+quote['id'], headers=sales['field'], json=body(sales, version=1, revision_note='Stale')).status_code == 409


def test_margin_discount_approval_no_self_approval_and_one_conversion(client, sales):
    quote = create(client, sales, 'quotations', lines=[{'product_id': str(sales['product'].id), 'quantity': 1, 'salesperson_discount': 45}])
    assert quote['snapshot']['approval_required']
    quote = action(client, sales, quote, 'submit', 'quotations'); assert quote['status'] == 'pending_approval'
    url = '/api/v1/sales/quotations/'+quote['id']+'/review'
    assert client.post(url, headers=sales['field'], json=cmd(quote, decision='approve', note='Own review')).status_code == 403
    quote = action(client, sales, quote, 'review', 'quotations', 'owner', decision='approve', note='Approved controlled margin exception')
    position(client, sales)
    payload = cmd(quote); url = '/api/v1/sales/quotations/'+quote['id']+'/convert'
    result = client.post(url, headers=sales['field'], json=payload)
    assert result.status_code == 200, result.text
    order = result.json(); assert order['status'] == 'confirmed' and order['quotation_id'] == quote['id']
    assert order['commercial_status'] == 'approved' and order['credit_status'] == 'clear'
    assert client.post(url, headers=sales['field'], json=payload).json() == order
    assert client.post(url, headers=sales['field'], json=cmd(quote)).status_code == 409
    assert client.get('/api/v1/sales/quotations/'+quote['id'], headers=sales['field']).json()['status'] == 'converted'


def test_changed_prices_require_explicit_revision_and_expired_quotes_do_not_convert(client, sales, db):
    quote = action(client, sales, create(client, sales, 'quotations'), 'submit', 'quotations')
    sales['product'].standard_selling_price = 110; sales['product'].version += 1; db.commit()
    response = client.post('/api/v1/sales/quotations/'+quote['id']+'/convert', headers=sales['field'], json=cmd(quote))
    assert response.status_code == 409 and response.json()['error']['code'] == 'repricing_required'
    row = db.get(m.QuotationRevision, uuid.UUID(quote['revision_id'])); row.snapshot = {**row.snapshot, 'valid_until': (utcnow().date()-timedelta(days=1)).isoformat()}; db.commit()
    assert client.post('/api/v1/sales/quotations/'+quote['id']+'/convert', headers=sales['field'], json=cmd(quote)).json()['error']['code'] == 'quotation_expired'


def test_direct_order_commercial_review_and_immutable_confirmation(client, sales):
    order = create(client, sales, lines=[{'product_id': str(sales['product'].id), 'quantity': 1, 'salesperson_discount': 10}])
    assert client.post('/api/v1/sales/orders/'+order['id']+'/confirm', headers=sales['field'], json=cmd(order)).status_code == 409
    order = action(client, sales, order, 'submit'); assert order['commercial_status'] == 'pending'
    order = action(client, sales, order, 'review', actor='owner', decision='approve', note='Approved discount')
    order = action(client, sales, order, 'confirm'); assert order['status'] == 'confirmed' and order['credit_status'] == 'hold'
    assert 'credit_position_missing' in order['current_credit']['reasons']
    assert client.put('/api/v1/sales/orders/'+order['id'], headers=sales['field'], json=body(sales, version=order['version'])).status_code == 409


def test_credit_clear_hold_order_exposure_and_cancellation_release(client, sales):
    position(client, sales, outstanding=850)
    first = action(client, sales, create(client, sales), 'confirm'); assert first['credit_status'] == 'clear'
    second = action(client, sales, create(client, sales), 'confirm'); assert second['credit_status'] == 'hold'
    assert D(second['current_credit']['other_order_exposure']) == 118 and D(second['current_credit']['total_exposure']) == 1086
    cancelled = action(client, sales, second, 'cancel', actor='owner', note='Customer cancelled before release')
    assert cancelled['status'] == 'cancelled'
    current = client.get('/api/v1/sales/orders/'+first['id'], headers=sales['field']).json(); assert not current['current_credit']['hold']

@pytest.mark.parametrize('values,reason', [({'outstanding': 100, 'overdue': 10}, 'overdue_receivables'),
    ({'as_of_date': (utcnow().date()-timedelta(days=5)).isoformat()}, 'credit_position_stale')])
def test_overdue_and_stale_credit_hold(client, sales, values, reason):
    position(client, sales, **values)
    order = action(client, sales, create(client, sales), 'confirm')
    assert order['credit_status'] == 'hold' and reason in order['current_credit']['reasons']
    result = action(client, sales, order, 'release-credit'); assert result['status'] == 'confirmed'


def test_finance_override_is_exact_exposure_timed_and_invalidated_by_position_change(client, sales):
    pos = position(client, sales, outstanding=950)
    order = action(client, sales, create(client, sales), 'confirm')
    assert client.post('/api/v1/sales/orders/'+order['id']+'/approve-credit', headers=sales['field'], json=cmd(order, note='Bypass')).status_code == 403
    order = action(client, sales, order, 'approve-credit', actor='finance', note='Finance accepts this specific exposure')
    assert order['status'] == 'credit_approved' and order['credit_override_valid']
    position(client, sales, version=pos['version'], outstanding=980)
    updated = client.get('/api/v1/sales/orders/'+order['id'], headers=sales['field']).json(); assert not updated['credit_override_valid']
    payload = cmd(order, to_status='allocated', evidence_reference='ALLOC-TEST', physical_action_completed=True,
        lines=[{'order_line_id': l['id'], 'quantity': l['quantity']} for l in order['lines']])
    assert client.post('/api/v1/sales/orders/'+order['id']+'/handoff', headers=sales['owner'], json=payload).json()['error']['code'] == 'credit_hold'


def test_full_lifecycle_requires_evidence_quantities_and_financial_reconciliation(client, sales, db):
    order = accepted(client, sales)
    assert order['status'] == 'credit_approved'
    rows = [{'order_line_id': row['id'], 'quantity': row['quantity']} for row in order['lines']]
    assert client.post('/api/v1/sales/orders/'+order['id']+'/handoff', headers=sales['owner'], json=cmd(order, to_status='dispatched', evidence_reference='BAD', lines=rows, physical_action_completed=True)).status_code == 409
    assert client.post('/api/v1/sales/orders/'+order['id']+'/handoff', headers=sales['owner'], json=cmd(order, to_status='allocated', evidence_reference='ALLOC', lines=[{**rows[0], 'quantity': 2}], physical_action_completed=True)).status_code == 422
    from wms_support import setup, fulfil
    order = fulfil(client,sales,order,setup(client,sales,db))
    for stage in ['delivered']:
        order = action(client, sales, order, 'handoff', actor='owner', to_status=stage, evidence_reference=f'TEST-{stage.upper()}', lines=rows, physical_action_completed=True)
        assert order['status'] == stage
    assert client.post('/api/v1/sales/orders/'+order['id']+'/close', headers=sales['finance'], json=cmd(order, note='Close')).status_code == 409
    positions = client.get('/api/v1/sales/credit-positions', headers=sales['finance']).json()
    position(client, sales, version=positions[0]['version'], covered_orders=[{'order_id': order['id'], 'accounted_amount': order['snapshot']['total_amount']}])
    order = action(client, sales, order, 'close', actor='finance', note='Verified settled external invoice TEST-INV-1')
    assert order['status'] == 'closed' and D(order['current_credit']['proposed_order_amount']) == 0
    demand = client.get('/api/v1/sales/demand/'+order['id'], headers=sales['owner']).json()
    assert demand['lines'][0]['product_id'] == str(sales['product'].id) and 'pricing' not in demand['lines'][0]


def test_salesperson_cannot_raise_customer_limit_or_verify_receivables(client, sales):
    original = client.get('/api/v1/masters/customers/'+str(sales['customer'].id), headers=sales['field']).json()
    assert client.put('/api/v1/masters/customers/'+original['id'], headers=sales['field'], json={**original['values'], 'credit_limit': 999999}).status_code == 403
    assert client.post('/api/v1/sales/credit-positions', headers=sales['field'], json=cmd(customer_id=original['id'], as_of_date=sales['today'], outstanding=0, overdue=0, source_reference='Forged')).status_code == 403


def test_channels_share_order_table_and_external_references_are_unique(client, sales):
    one = client.post('/api/v1/crm/orders', headers=sales['field'], json=body(sales, source_reference='CRM-1'))
    assert one.status_code == 200 and one.json()['source'] == 'crm'
    two = client.post('/api/v1/commerce/orders', headers=sales['owner'], json=body(sales, source_reference='WEB-1'))
    assert two.status_code == 200, two.text
    assert two.json()['source'] == 'ecommerce'
    assert client.post('/api/v1/commerce/orders', headers=sales['owner'], json=body(sales, source_reference='WEB-1')).status_code == 409
    assert client.post('/api/v1/commerce/orders', headers=sales['field'], json=body(sales)).status_code == 403
    assert client.get('/api/v1/sales/orders', headers=sales['owner']).json()['total'] == 2


def test_repeat_order_uses_live_prices_and_does_not_copy_approvals(client, sales, db):
    order = accepted(client, sales)
    sales['product'].standard_selling_price = 120; sales['product'].version += 1; db.commit()
    response = client.post('/api/v1/sales/orders/'+order['id']+'/repeat', headers=sales['field'], json=cmd())
    assert response.status_code == 200, response.text
    repeated = response.json()
    assert repeated['status'] == 'draft' and repeated['source'] == 'repeat' and repeated['repeat_of_id'] == order['id']
    assert D(repeated['snapshot']['total_amount']) == D('141.60') and repeated['commercial_status'] == 'not_submitted'


def test_repeat_estimation_reminder_and_crm_task_are_idempotent(client, sales, db):
    order = accepted(client, sales)
    row = db.get(m.SalesOrder, uuid.UUID(order['id'])); row.confirmed_at = utcnow()-timedelta(days=14); db.commit()
    profiles = client.get('/api/v1/sales/repeat-profiles', headers=sales['field']).json(); profile = profiles[0]
    payload = cmd(version=profile['version'], customer_id=profile['customer_id'], product_id=profile['product_id'], cycle_days=14, reminder_days_before=2)
    updated = client.put('/api/v1/sales/repeat-profiles/'+profile['id'], headers=sales['field'], json=payload)
    assert updated.status_code == 200, updated.text
    assert updated.json()['last_order_date'] and updated.json()['cycle_source'] == 'manual'
    first = client.post('/api/v1/sales/repeat/generate', headers=sales['field'], json=cmd())
    assert first.status_code == 200 and first.json()['created'] == 1
    assert client.post('/api/v1/sales/repeat/generate', headers=sales['field'], json=cmd()).json()['created'] == 0
    reminders = client.get('/api/v1/sales/repeat/reminders', headers=sales['field']).json(); assert len(reminders) == 1
    plan = db.get(WorkPlan, uuid.UUID(reminders[0]['work_plan_id'])); assert plan.kind == 'repeat_order_call' and plan.executive_id == sales['accounts']['field'].id
    second = action(client, sales, create(client, sales), 'confirm'); second = action(client, sales, second, 'release-credit')
    assert client.get('/api/v1/sales/repeat/reminders', headers=sales['field']).json()[0]['status'] == 'fulfilled'
    db.refresh(plan); assert plan.status == 'completed'




def test_delivery_tax_terms_validity_and_minimum_order_are_enforced(client, sales, db):
    tax = master.TaxCode(company_id=sales['company'], code='DELIVERY-GST', name='Delivery GST', gst_rate=18)
    other_term = master.PaymentTerm(company_id=sales['company'], code='NET30-SALES', name='Net 30', days=30)
    db.add_all([tax, other_term]); db.commit()
    assert client.post('/api/v1/sales/orders', headers=sales['field'], json=body(sales, delivery_charge='10')).status_code == 422
    order = create(client, sales, delivery_charge='10', delivery_tax_code_id=str(tax.id), payment_term_id=str(other_term.id))
    assert D(order['snapshot']['total_amount']) == D('129.80')
    assert 'payment_terms_override' in order['snapshot']['approval_reasons']
    assert client.post('/api/v1/sales/orders/'+order['id']+'/confirm', headers=sales['field'], json=cmd(order)).status_code == 409
    assert client.post('/api/v1/sales/orders', headers=sales['field'], json=body(sales, delivery_method='pickup', delivery_charge='10')).status_code == 422
    policy = db.get(CommercialPolicy, sales['company']); policy.minimum_order = 200; policy.version += 1; db.commit()
    assert client.post('/api/v1/sales/orders', headers=sales['field'], json=body(sales)).status_code == 422
    assert client.post('/api/v1/sales/quotations', headers=sales['field'], json=body(sales, valid_until='2099-01-01')).status_code == 422


def test_credit_coverage_prevents_double_count_and_cannot_erase_exposure(client, sales):
    order = accepted(client, sales)
    current = client.get('/api/v1/sales/credit-positions', headers=sales['finance']).json()[0]
    verified = position(client, sales, version=current['version'], outstanding='118', covered_orders=[{'order_id':order['id'], 'accounted_amount':'118'}])
    result = client.get('/api/v1/sales/orders/'+order['id'], headers=sales['field']).json()['current_credit']
    assert D(result['total_exposure']) == D('118') and D(result['proposed_order_amount']) == 0
    bad = {'customer_id':str(sales['customer'].id), 'as_of_date':sales['today'], 'outstanding':'0', 'overdue':'0', 'source_reference':'Invalid reduction', 'version':verified['version'], 'covered_orders':[{'order_id':order['id'], 'accounted_amount':'0'}]}
    assert client.post('/api/v1/sales/credit-positions', headers=sales['finance'], json=cmd(**bad)).status_code == 409
    cancelled = client.post('/api/v1/sales/orders/'+order['id']+'/cancel', headers=sales['owner'], json=cmd(order, note='Attempted cancellation'))
    assert cancelled.status_code == 409 and cancelled.json()['error']['code'] == 'finance_reversal_required'


def test_stale_versions_and_unapproved_actions_cannot_advance_demand(client, sales):
    order = create(client, sales); confirmed = action(client, sales, order, 'confirm')
    assert client.post('/api/v1/sales/orders/'+order['id']+'/release-credit', headers=sales['field'], json=cmd(order)).status_code == 409
    fields = {'to_status':'allocated', 'evidence_reference':'Unauthorized', 'physical_action_completed':True, 'lines':[{'order_line_id':confirmed['lines'][0]['id'], 'quantity':'1'}]}
    assert client.post('/api/v1/sales/orders/'+order['id']+'/handoff', headers=sales['field'], json=cmd(confirmed, **fields)).status_code in (403,409)
    assert client.post('/api/v1/sales/orders/'+order['id']+'/approve-credit', headers=sales['field'], json=cmd(confirmed, note='Self')).status_code == 403
    still = client.get('/api/v1/sales/orders/'+order['id'], headers=sales['field']).json()
    assert still['status'] == 'confirmed' and still['credit_status'] == 'hold'


def test_scheduler_creates_audited_assigned_crm_task_without_a_user_actor(client, sales, db):
    from app.sales.repeat import generate
    order = accepted(client, sales)
    stored = db.get(m.SalesOrder, uuid.UUID(order['id'])); stored.confirmed_at = utcnow()-timedelta(days=10)
    profile = db.scalar(select(m.RepeatProfile).where(m.RepeatProfile.customer_id == sales['customer'].id)); profile.cycle_days = 7; db.commit()
    assert generate(db, sales['company'])['created'] == 1; db.commit()
    assert generate(db, sales['company'])['created'] == 0
    audit = db.scalar(select(AuditEvent).where(AuditEvent.company_id == sales['company'], AuditEvent.action == 'sales.repeat.reminders_generated'))
    assert audit.actor_id is None and audit.request_id
    task = db.scalar(select(WorkPlan).where(WorkPlan.customer_id == sales['customer'].id))
    assert task.executive_id == sales['accounts']['field'].id and task.kind == 'repeat_order_call'

@pytest.fixture
def committed_sales_company(engine):
    from sqlalchemy.orm import Session
    from sqlalchemy import delete
    from app.db.models import Company
    from app.admin.models import DocumentSequence
    from app.seed import seed_roles
    from app.sales.common import today
    assert engine.url.database.endswith('_test')
    ids = [uuid.uuid4() for _ in range(4)]; company_id, actor_id, product_id, customer_id = ids
    with Session(engine) as db:
        roles = seed_roles(db); db.add(Company(id=company_id, name='Isolated sales concurrency test')); db.flush(); seed_company(db, company_id)
        ea = db.scalar(select(master.Uom).where(master.Uom.company_id == company_id, master.Uom.code == 'EA'))
        term = db.scalar(select(master.PaymentTerm).where(master.PaymentTerm.company_id == company_id, master.PaymentTerm.code == 'NET7'))
        actor = User(id=actor_id, company_id=company_id, email=f'{actor_id}@sales-concurrency.example.com', full_name='Concurrency Sales', password_hash='unused-test-only', roles=[roles['owner']]); db.add(actor); db.flush()
        db.add(master.Product(id=product_id,company_id=company_id,code='P',name='Product',uom_id=ea.id,purchase_uom_id=ea.id,sales_uom_id=ea.id,standard_cost=60,standard_selling_price=100,gst_rate=0))
        db.add(master.Customer(id=customer_id,company_id=company_id,code='C',name='Cafe',sales_executive_id=actor_id,payment_term_id=term.id,credit_limit=150,billing_address={'line1':'Test road'})); db.flush()
        db.add(m.CreditPosition(company_id=company_id,customer_id=customer_id,currency='INR',as_of_date=today(db,actor),outstanding=0,overdue=0,source_reference='Verified test position',notes='',verified_by=actor_id)); db.commit()
    yield {'company':company_id,'actor':actor_id,'product':product_id,'customer':customer_id}
    with Session(engine) as db:
        from app.wms.models import Ledger
        from app.procurement.models import Document as PurchaseDocument
        if db.scalar(select(Ledger.id).where(Ledger.company_id == company_id).limit(1)) or db.scalar(select(PurchaseDocument.id).where(PurchaseDocument.company_id == company_id).limit(1)):
            # Immutable inventory evidence remains only in the disposable _test DB.
            db.get(Company,company_id).is_active = False
            for person in db.scalars(select(User).where(User.company_id == company_id)):person.is_active = False
            db.commit(); return
        for model in (AuditEvent,m.SalesCommandReceipt,m.RepeatReminder,m.RepeatProfile,m.SalesEvent,m.CreditCoverage,m.OrderLine,m.SalesOrder,m.QuotationLine,m.QuotationRevision,m.Quotation,m.CreditPosition,master.Product,master.Customer,CommercialPolicy,CompanySettings,DocumentSequence,master.CustomerType,master.PaymentTerm,master.PriceList,master.Uom,User):
            db.execute(delete(model).where(model.company_id == company_id))
        db.execute(delete(Company).where(Company.id == company_id)); db.commit()


def test_concurrent_order_retries_create_one_demand_and_one_receipt(engine, committed_sales_company):
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy import func
    from sqlalchemy.orm import Session
    from app.sales import common, documents, schemas
    ids = committed_sales_company
    payload = schemas.OrderInput(command_id=uuid.uuid4(),customer_id=ids['customer'],delivery_method='pickup',lines=[{'product_id':ids['product'],'quantity':'1'}])
    def run(_):
        with Session(engine,expire_on_commit=False) as db:
            actor = db.get(User,ids['actor'])
            return common.command(db,actor,str(uuid.uuid4()),'order.create',payload,lambda: documents.create_order(db,payload,actor))
    with ThreadPoolExecutor(max_workers=2) as pool: results = list(pool.map(run, range(2)))
    assert results[0] == results[1]
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(m.SalesOrder).where(m.SalesOrder.company_id == ids['company'])) == 1
        assert db.scalar(select(func.count()).select_from(m.SalesCommandReceipt).where(m.SalesCommandReceipt.company_id == ids['company'])) == 1


def test_concurrent_confirmations_aggregate_all_confirmed_exposure(engine, committed_sales_company):
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy.orm import Session
    from app.sales import common, documents, schemas
    ids = committed_sales_company; drafts = []
    for _ in range(2):
        with Session(engine,expire_on_commit=False) as db:
            actor = db.get(User,ids['actor']); data = schemas.OrderInput(command_id=uuid.uuid4(),customer_id=ids['customer'],delivery_method='pickup',lines=[{'product_id':ids['product'],'quantity':'1'}])
            drafts.append(common.command(db,actor,str(uuid.uuid4()),'order.create',data,lambda: documents.create_order(db,data,actor)))
    def run(item):
        with Session(engine,expire_on_commit=False) as db:
            actor = db.get(User,ids['actor']); data = schemas.VersionCommand(command_id=uuid.uuid4(),version=item['version'])
            return common.command(db,actor,str(uuid.uuid4()),f"order.{item['id']}.confirm",data,lambda: documents.confirm_order(db,common.document(db,m.SalesOrder,uuid.UUID(item['id']),actor),data,actor))
    with ThreadPoolExecutor(max_workers=2) as pool: results = list(pool.map(run,drafts))
    assert sorted(row['credit_status'] for row in results) == ['clear','hold']
    assert sorted(D(row['current_credit']['total_exposure']) for row in results) == [D(100),D(200)]
    with Session(engine) as db:
        actor = db.get(User,ids['actor'])
        for item in drafts:
            result = documents.order_output(db,db.get(m.SalesOrder,uuid.UUID(item['id'])),actor)
            assert result['current_credit']['hold'] and D(result['current_credit']['total_exposure']) == 200

def test_downstream_demand_hides_financials_and_reflects_new_credit_holds(client, sales, db):
    order = accepted(client, sales)
    role = db.scalar(select(Role).where(Role.company_id.is_(None), Role.code == 'warehouse'))
    warehouse = User(company_id=sales['company'], email='sales-warehouse@example.com', full_name='Warehouse Reader', password_hash=sales['accounts']['field'].password_hash, roles=[role])
    db.add(warehouse); db.commit(); sales['accounts']['warehouse'] = warehouse
    headers = header(sign_in(client,sales['accounts'],'warehouse'))
    assert client.get('/api/v1/sales/orders/'+order['id'], headers=headers).status_code == 403
    demand = client.get('/api/v1/sales/demand/'+order['id'], headers=headers)
    assert demand.status_code == 200 and demand.json()['credit_released']
    assert 'total_amount' not in demand.json() and 'charge' not in demand.json()['delivery'] and 'pricing' not in demand.json()['lines'][0]
    current = client.get('/api/v1/sales/credit-positions', headers=sales['finance']).json()[0]
    position(client,sales,version=current['version'],outstanding='1000')
    assert client.get('/api/v1/sales/demand/'+order['id'], headers=headers).json()['credit_released'] is False
    assert client.get('/api/v1/sales/demand/'+order['id'], headers=sales['other']).status_code in (403,404)
