import uuid
from datetime import timedelta
from decimal import Decimal as D
import pytest
from sqlalchemy import select,text
from sqlalchemy.exc import DBAPIError
from app.db.models import User,Role,utcnow
from app.crm.models import Expense
from app.approvals import models as m,service as engine
from test_sales import sales,cmd,create,action
from test_foundation import sign_in,header

def call(client,sales,path,actor='owner',**values):
    r=client.post('/api/v1/approvals/'+path,headers=sales[actor],json=cmd(**values))
    assert r.status_code==200,r.text
    return r.json()

def inbox(client,sales,actor='owner',view='all'):
    r=client.get('/api/v1/approvals/requests?view='+view,headers=sales[actor]);assert r.status_code==200,r.text
    return r.json()['items']

@pytest.fixture
def approval(client,sales,db):
    role=db.scalar(select(Role).where(Role.code=='owner',Role.company_id.is_(None)))
    reviewer=User(company_id=sales['company'],email='second.approver@example.com',full_name='Second approver',password_hash=sales['accounts']['owner'].password_hash,roles=[role])
    db.add(reviewer);db.flush();sales['accounts']['second']=reviewer;db.commit();sales['second']=header(sign_in(client,sales['accounts'],'second'))
    expense=Expense(company_id=sales['company'],executive_id=sales['accounts']['field'].id,expense_date=utcnow().date(),category='travel',amount=D('1500'),description='Verified customer visit travel',status='submitted')
    db.add(expense);db.commit()
    return expense

def matrix(client,sales,**changes):
    return call(client,sales,'matrices',name='Two independent managers',module='crm',approval_type='expense',steps=[{'role':'owner','hours':1,'escalation_role':'finance'},{'role':'owner','hours':24}],**changes)

def decision(client,sales,row,action='approve',actor='owner',**changes):
    return call(client,sales,'requests/'+row['id']+'/decision',actor=actor,version=row['version'],action=action,note='Checked supporting evidence',**changes)

def test_multilevel_source_reviews_cannot_bypass_and_history_is_immutable(client,sales,db,approval):
    matrix(client,sales);call(client,sales,'refresh');row=inbox(client,sales)[0]
    assert len(row['steps'])==2
    r=client.post(f'/api/v1/crm/expenses/{approval.id}/decision',headers=sales['owner'],json=cmd(version=approval.version,action='approve',note='First manager review'))
    assert r.status_code==200,r.text
    db.refresh(approval);assert approval.status=='submitted'
    row=inbox(client,sales)[0];assert row['level']==1
    r=client.post('/api/v1/approvals/requests/'+row['id']+'/decision',headers=sales['owner'],json=cmd(version=row['version'],action='approve',note='Cannot approve twice'))
    assert r.status_code==403
    row=decision(client,sales,row,actor='second');assert row['status']=='approved'
    db.refresh(approval);assert approval.status=='approved'
    assert [e['action'] for e in row['history']]==['submitted','level_approved','approved']
    with pytest.raises(DBAPIError):
        with db.begin_nested():db.execute(text('DELETE FROM approval_events WHERE request_id=:id'),{'id':uuid.UUID(row['id'])})

def test_clarification_requester_response_source_edit_invalidates_prior_levels(client,sales,db,approval):
    matrix(client,sales);call(client,sales,'refresh');row=inbox(client,sales)[0]
    row=decision(client,sales,row,action='clarify');assert row['status']=='clarification'
    assert client.post('/api/v1/approvals/requests/'+row['id']+'/decision',headers=sales['owner'],json=cmd(version=row['version'],action='respond',note='Not requester')).status_code==403
    row=decision(client,sales,row,action='respond',actor='field');assert row['status']=='pending'
    row=decision(client,sales,row);assert row['level']==1
    approval.amount=D('1700');approval.version+=1;db.commit()
    assert client.post('/api/v1/approvals/requests/'+row['id']+'/decision',headers=sales['second'],json=cmd(version=row['version'],action='approve',note='Stale review')).status_code==409
    call(client,sales,'refresh');rows=inbox(client,sales);assert {r['status'] for r in rows}=={'pending','superseded'}
    fresh=next(r for r in rows if r['status']=='pending');assert fresh['level']==0 and fresh['context']['amount']=='1700.0000'

def test_scope_replay_reject_and_maker_cannot_review(client,sales,db,approval):
    call(client,sales,'refresh');row=inbox(client,sales)[0]
    assert client.get('/api/v1/approvals/requests/'+row['id'],headers=sales['other']).status_code==404
    assert client.post('/api/v1/approvals/requests/'+row['id']+'/decision',headers=sales['field'],json=cmd(version=row['version'],action='approve',note='Own claim')).status_code==403
    body=cmd(version=row['version'],action='reject',note='Expense not supported');url='/api/v1/approvals/requests/'+row['id']+'/decision'
    one=client.post(url,headers=sales['owner'],json=body);assert one.status_code==200,one.text
    assert one.json()['status']=='rejected';assert client.post(url,headers=sales['owner'],json=body).json()==one.json()
    assert client.post(url,headers=sales['owner'],json={**body,'note':'Different'}).status_code==409
    db.refresh(approval);assert approval.status=='rejected'

def test_delegation_expiry_revoke_and_permission_are_enforced(client,sales,db,approval):
    # Finance has no expense approval permission; delegation must not invent it.
    matrix(client,sales);call(client,sales,'refresh');row=inbox(client,sales)[0]
    call(client,sales,'delegations',delegate_id=str(sales['accounts']['finance'].id),approval_type='expense',starts_at=(utcnow()-timedelta(minutes=1)).isoformat(),ends_at=(utcnow()+timedelta(days=1)).isoformat(),note='Annual leave cover')
    assert client.post('/api/v1/approvals/requests/'+row['id']+'/decision',headers=sales['finance'],json=cmd(version=row['version'],action='approve',note='Not qualified')).status_code==404
    # A qualified owner delegate can act, but neither actor nor principal may review level two.
    grant=call(client,sales,'delegations',delegate_id=str(sales['accounts']['second'].id),starts_at=(utcnow()-timedelta(minutes=1)).isoformat(),ends_at=(utcnow()+timedelta(days=1)).isoformat(),note='Qualified leave cover')
    call(client,sales,'delegations/'+grant['id']+'/revoke',version=grant['version'],note='Leave cancelled')
    grants=client.get('/api/v1/approvals/delegations',headers=sales['owner']).json();assert any(not d['is_active'] for d in grants)

def test_escalation_preserves_source_permission_and_no_auto_approval(client,sales,db,approval):
    matrix(client,sales);call(client,sales,'refresh');row=inbox(client,sales)[0]
    request=db.get(m.Request,uuid.UUID(row['id']));request.due_at=utcnow()-timedelta(hours=1);db.commit()
    call(client,sales,'refresh');row=inbox(client,sales)[0];assert row['escalated'] and row['status']=='pending'
    db.refresh(approval);assert approval.status=='submitted'
    assert any(e['action']=='escalated' for e in client.get('/api/v1/approvals/requests/'+row['id'],headers=sales['owner']).json()['history'])

def test_proposed_credit_change_applies_only_after_independent_review(client,sales,db):
    customer=sales['customer'];old=customer.credit_limit
    row=call(client,sales,'proposals',kind='credit_limit',target_id=str(customer.id),target_version=customer.version,value='25000',reason='Verified trading history supports higher limit')
    db.refresh(customer);assert customer.credit_limit==old
    assert client.post('/api/v1/approvals/requests/'+row['id']+'/decision',headers=sales['owner'],json=cmd(version=row['version'],action='approve',note='Own proposal')).status_code==403
    decision(client,sales,row,actor='finance');db.refresh(customer);assert customer.credit_limit==25000

def test_matrix_priority_ranges_and_frozen_route(client,sales,db,approval):
    matrix(client,sales,priority=50,minimum_amount='1000',minimum_percentage='0')
    call(client,sales,'refresh');row=inbox(client,sales)[0];assert len(row['steps'])==2
    call(client,sales,'matrices',name='New single-level policy',priority=1,module='*',approval_type='*',steps=[{'role':'owner','hours':8}])
    call(client,sales,'refresh');assert len(inbox(client,sales)[0]['steps'])==2
    assert client.post('/api/v1/approvals/matrices',headers=sales['field'],json=cmd(name='Cannot configure',steps=[{}])).status_code==403

def test_discount_document_reaches_common_inbox_and_final_checks_remain(client,sales,db):
    quote=create(client,sales,'quotations',lines=[{'product_id':str(sales['product'].id),'quantity':1,'salesperson_discount':45}])
    quote=action(client,sales,quote,'submit','quotations');row=next(r for r in inbox(client,sales) if r['source']=='quotation')
    assert D(row['context']['amount'])>0
    assert D(row['context']['percentage'])==45
    row=decision(client,sales,row);assert row['status']=='approved'
    final=client.get('/api/v1/sales/quotations/'+quote['id'],headers=sales['owner']).json();assert final['status']=='approved'

def test_qualified_delegation_records_principal_and_prevents_repeated_review(client,sales,db,approval):
    owner=sales['accounts']['owner'];role=db.scalar(select(Role).where(Role.code=='sales_manager',Role.company_id.is_(None)))
    owner.roles.append(role);db.commit()
    call(client,sales,'matrices',name='Delegated manager then independent owner',module='crm',approval_type='expense',steps=[{'role':'sales_manager','hours':24},{'role':'owner','hours':24}])
    call(client,sales,'refresh');row=inbox(client,sales)[0]
    assert client.get('/api/v1/approvals/requests/'+row['id'],headers=sales['second']).json()['actions']==[]
    grant=call(client,sales,'delegations',delegate_id=str(sales['accounts']['second'].id),approval_type='expense',starts_at=(utcnow()-timedelta(minutes=1)).isoformat(),ends_at=(utcnow()+timedelta(days=1)).isoformat(),note='Qualified temporary cover')
    data=client.get('/api/v1/approvals/requests/'+row['id'],headers=sales['second']).json();assert data['delegated'] and 'approve' in data['actions']
    delegation=db.get(m.Delegation,uuid.UUID(grant['id']));delegation.ends_at=utcnow()-timedelta(seconds=1);db.commit()
    assert client.get('/api/v1/approvals/requests/'+row['id'],headers=sales['second']).json()['actions']==[]
    delegation.ends_at=utcnow()+timedelta(days=1);db.commit()
    row=decision(client,sales,row,actor='second');assert row['level']==1
    assert row['history'][-1]['data']['on_behalf_of']==str(owner.id)
    assert 'on behalf of' in row['history'][-1]['actor']
    for actor in ('owner','second'):
        assert client.post('/api/v1/approvals/requests/'+row['id']+'/decision',headers=sales[actor],json=cmd(version=row['version'],action='approve',note='Repeated approval forbidden')).status_code==403

def test_price_proposals_cover_price_lists_and_configured_direct_edits(client,sales,db,approval):
    from app.pricing.models import PriceListItem
    price=db.scalar(select(PriceListItem).where(PriceListItem.company_id==sales['company']))
    call(client,sales,'matrices',name='All price changes',module='pricing',approval_type='price',steps=[{'role':'owner','hours':24}])
    row=call(client,sales,'proposals',kind='price_list_price',target_id=str(price.id),target_version=price.version,value='115',reason='Supplier cost increase agreed')
    db.refresh(price);assert price.unit_price==100
    decision(client,sales,row,actor='second');db.refresh(price);assert price.unit_price==115
    from app.approvals.service import guard_master_change
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as err:guard_master_change(db,price,'price_list_price',D('120'))
    assert err.value.detail['code']=='master_approval_required'

def test_customer_portal_cannot_enumerate_staff_or_refresh_approvals(client,sales,db):
    role=db.scalar(select(Role).where(Role.code=='customer',Role.company_id.is_(None)))
    person=sales['accounts']['field'];person.roles=[role];db.commit()
    assert client.get('/api/v1/approvals/lookups/users',headers=sales['field']).status_code==403
    assert client.post('/api/v1/approvals/refresh',headers=sales['field'],json=cmd()).status_code==403

def test_changed_credit_exposure_invalidates_prior_level_without_order_edit(client,sales,db,approval):
    from test_sales import position
    position(client,sales,outstanding=2000)
    call(client,sales,'matrices',name='Independent credit escalation',module='sales',approval_type='credit',steps=[{'role':'owner','hours':24},{'role':'owner','hours':24}])
    order=action(client,sales,create(client,sales),'confirm')
    row=next(r for r in inbox(client,sales) if r['source']=='credit')
    row=decision(client,sales,row);assert row['level']==1
    verified=client.get('/api/v1/sales/credit-positions',headers=sales['finance']).json()[0]
    position(client,sales,outstanding=2100,version=verified['version'])
    rows=[r for r in inbox(client,sales) if r['source_id']==order['id'] and r['source']=='credit']
    assert any(r['id']==row['id'] and r['status']=='superseded' for r in rows)
    fresh=next(r for r in rows if r['status']=='pending')
    assert fresh['level']==0 and D(fresh['context']['summary']['credit']['outstanding'])==2100
    fresh=decision(client,sales,fresh);decision(client,sales,fresh,actor='second')

def test_changed_master_invalidates_proposal_without_applying_it(client,sales,db):
    target=sales['customer']
    row=call(client,sales,'proposals',kind='credit_limit',target_id=str(target.id),target_version=target.version,value='10000',reason='Proposed verified limit change')
    target.name='Updated legal customer name';target.version+=1;db.commit()
    assert client.post('/api/v1/approvals/requests/'+row['id']+'/decision',headers=sales['finance'],json=cmd(version=row['version'],action='approve',note='Stale proposal')).status_code==409
    call(client,sales,'refresh');assert next(r for r in inbox(client,sales) if r['id']==row['id'])['status']=='superseded'
    db.refresh(target);assert target.credit_limit==1000

def test_finance_credit_controls_cannot_bypass_configured_credit_matrix(client,sales,db):
    from test_finance import activate
    activate(client,sales,db)
    call(client,sales,'matrices',name='Independent Finance credit changes',module='sales',approval_type='credit_limit',steps=[{'role':'owner','hours':24}])
    customer=sales['customer']
    response=client.post('/api/v1/finance/credit-controls',headers=sales['finance'],json=cmd(version=customer.version,customer_id=str(customer.id),credit_limit='2500',status='active',reference='Verified review',note='Increase requested'))
    assert response.status_code==409,response.text
    assert response.json()['error']['code']=='master_approval_required'
    db.refresh(customer);assert customer.credit_limit==1000
    request=call(client,sales,'proposals',actor='finance',kind='credit_limit',target_id=str(customer.id),target_version=customer.version,value='2500',reason='Verified revised restaurant forecast')
    decision(client,sales,request);db.refresh(customer);assert customer.credit_limit==2500
