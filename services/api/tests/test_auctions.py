import uuid
from datetime import timedelta
import pytest
from sqlalchemy import select, text, func
from sqlalchemy.exc import DBAPIError
from app.db.models import User, Role, utcnow
from app.auctions import models as m
from app.masters.models import Warehouse
from app.work.models import Notification
from test_sales import sales, cmd, committed_sales_company
from test_wms import inventory
from test_procurement import procurement, sourcing, send, action as srm_action
from test_foundation import header, sign_in


@pytest.fixture
def auction_data(client, sales, procurement, db):
    _, pr, rfq, _ = sourcing(client, procurement)
    warehouse = db.get(Warehouse, uuid.UUID(procurement['warehouse_id']))
    warehouse.address = {'line1':'12 Industrial Road','city':'Bengaluru','country':'India'}
    role = db.scalar(select(Role).where(Role.code == 'auction_approver',Role.company_id.is_(None)))
    person = User(company_id=sales['company'],email='auction-approver@example.com',full_name='Independent Auction Approver',
        password_hash=sales['accounts']['owner'].password_hash,roles=[role])
    db.add(person);db.commit();sales['accounts']['auction_approver']=person
    procurement['auction_approver']=header(sign_in(client,sales['accounts'],'auction_approver'))
    now=utcnow()+timedelta(days=1)
    payload=cmd(title='Bengaluru packaging auction',description='Fixed specification packaging procurement',
        source_id=rfq['id'],owner_id=str(sales['accounts']['buyer'].id),payment_term_id=str(sales['term'].id),
        required_on=procurement['due'],opens_at=now.isoformat(),closes_at=(now+timedelta(hours=2)).isoformat(),
        timezone='Asia/Kolkata',minimum_suppliers=2,minimum_reduction='5.00',reduction_type='amount',
        lots=[{'name':'Packaging lot','source_line_ids':[l['id'] for l in rfq['lines']],
               'specifications':'Food-contact packaging to the attached agreed specification','starting_price':'10000.00'}])
    return procurement, payload, pr, rfq


def call(client,data,path='',actor='buyer',expected=200,**body):
    r=client.post('/api/v1/auctions'+path,headers=data[actor],json=cmd(**body))
    assert r.status_code==expected,r.text
    return r.json()


def approve(client,data,row,actor='auction_approver',expected=200):
    inbox=client.get('/api/v1/approvals/requests?view=all&approval_type=auction_configuration',headers=data[actor]).json()
    request=next(r for r in inbox['items'] if r['source_id']==row['id'] and r['status']=='pending')
    r=client.post('/api/v1/approvals/requests/'+request['id']+'/decision',headers=data[actor],json=cmd(version=request['version'],action='approve',note='Specifications and auction controls independently checked'))
    assert r.status_code==expected,r.text
    return client.get('/api/v1/auctions/'+row['id'],headers=data['buyer']).json()


def create(client,data,payload):
    r=client.post('/api/v1/auctions',headers=data['buyer'],json=payload)
    assert r.status_code==200,r.text
    return r.json()


def test_configuration_common_inbox_independent_approval_publication_and_revision(client,auction_data,db):
    data,payload,pr,rfq=auction_data
    terms=client.get('/api/v1/auctions/lookups/terms?q=NET7',headers=data['buyer']).json()
    assert any(term['id']==str(data['term'].id) for term in terms)
    owners=client.get('/api/v1/auctions/lookups/owners',params={'q':data['accounts']['buyer'].email},headers=data['buyer']).json()
    assert any(person['id']==str(data['accounts']['buyer'].id) for person in owners)
    row=create(client,data,payload)
    assert row['status']=='draft' and row['config']['currency']=='INR'
    assert row['config']['lines'][0]['quantity']=='12.000000'
    assert client.post('/api/v1/auctions',headers=data['buyer'],json=payload).json()==row
    call(client,data,'/'+row['id']+'/publish',actor='manager',expected=409,version=row['version'])
    row=call(client,data,'/'+row['id']+'/submit',version=row['version'])
    assert row['status']=='pending_approval'
    request=client.get('/api/v1/approvals/requests?view=inbox&approval_type=auction_configuration',headers=data['auction_approver']).json()['items'][0]
    assert request['context']['summary']['lots'][0]['products'][0]['uom']=='EA'
    assert 'source_fingerprint' not in str(request['context']['summary'])
    assert rfq['lines'][0]['id'] not in str(request['context']['summary'])
    row=approve(client,data,row)
    assert row['status']=='approved'
    row=call(client,data,'/'+row['id']+'/publish',actor='manager',version=row['version'])
    assert row['status']=='scheduled' and 'edit' not in row['actions']
    assert {s['stage'] for s in row['snapshots']}=={'submitted','approved','published'}
    assert client.put('/api/v1/auctions/'+row['id'],headers=data['buyer'],json={**payload,'command_id':str(uuid.uuid4()),'version':row['version'],'title':'Uncontrolled change'}).status_code==409
    frozen=row['snapshots'][-1]['data']
    row=call(client,data,'/'+row['id']+'/revise',version=row['version'],note='Delivery specification requires a revised review')
    assert row['revision']==2 and row['status']=='draft'
    assert row['snapshots'][-1]['data']==frozen
    notices=list(db.scalars(select(Notification).where(Notification.company_id==data['company'],Notification.recipient_id==data['accounts']['vendor'].id)))
    assert any('revision_started' in n.event_key and n.email_status=='queued' for n in notices)
    assert all('Delivery specification requires' not in n.body for n in notices)
    from app.work.mail import deliver
    sent=[];deliver(db,limit=1000,transport=sent.append,company_id=data['company'])
    assert any(message['To']==data['accounts']['vendor'].email for message in sent)
    assert client.get('/api/v1/work/catalog',headers=data['vendor']).status_code==403
    call(client,data,'/'+row['id']+'/publish',actor='manager',expected=409,version=row['version'])
    r=client.put('/api/v1/auctions/'+row['id'],headers=data['buyer'],json={**payload,'command_id':str(uuid.uuid4()),'version':row['version'],'title':'Revised packaging auction'})
    assert r.status_code==200,r.text
    row=call(client,data,'/'+row['id']+'/submit',version=r.json()['version'])
    assert approve(client,data,row)['status']=='approved'


@pytest.mark.parametrize('change',[
    {'timezone':'Invalid/Zone'},{'minimum_suppliers':1},{'minimum_reduction':'100','reduction_type':'percent'},
    {'minimum_reduction':'10000'},{'maximum_extensions':0},{'extension_duration_seconds':1},
    {'tie_break':'buyer_secret_choice'},{'opens_at':'2026-01-01T10:00:00'},
])
def test_invalid_rules_are_rejected_without_records(client,auction_data,db,change):
    data,payload,_,_=auction_data
    result=client.post('/api/v1/auctions',headers=data['buyer'],json={**payload,**change})
    assert result.status_code==422,result.text
    assert not db.scalar(select(m.Auction.id).where(m.Auction.company_id==data['company']))


def test_scope_coverage_stale_versions_and_cancellation_guards(client,auction_data,db):
    data,payload,pr,rfq=auction_data
    wrong={**payload,'lots':[{**payload['lots'][0],'source_line_ids':[str(uuid.uuid4())]}]}
    assert client.post('/api/v1/auctions',headers=data['buyer'],json=wrong).status_code==422
    row=create(client,data,payload)
    assert client.get('/api/v1/auctions/'+row['id'],headers=data['other']).status_code==404
    assert client.get('/api/v1/auctions',headers=data['field']).status_code==403
    assert client.get('/api/v1/auctions',headers=data['vendor']).status_code==403
    assert client.post('/api/v1/auctions',headers=data['vendor'],json=payload).status_code==403
    assert client.post('/api/v1/auctions',headers=data['buyer'],json={**payload,'command_id':str(uuid.uuid4())}).status_code==409
    row=call(client,data,'/'+row['id']+'/submit',version=row['version'])
    # Manager is now the editor and cannot approve their own revision either.
    call(client,data,'/'+row['id']+'/revise',actor='manager',version=row['version'],note='Manager corrected the specifications')
    assert client.post('/api/v1/auctions/'+row['id']+'/submit',headers=data['buyer'],json=cmd(version=row['version'])).status_code==409
    current=client.get('/api/v1/auctions/'+row['id'],headers=data['buyer']).json()
    current=call(client,data,'/'+row['id']+'/submit',actor='manager',version=current['version'])
    approve(client,data,current,actor='manager',expected=403)
    assert client.post('/api/v1/srm/documents/'+rfq['id']+'/cancel',headers=data['buyer'],json=cmd(version=rfq['version'],note='Cannot abandon a source in auction')).status_code==409
    current=call(client,data,'/'+row['id']+'/cancel',actor='manager',version=current['version'],note='Demand was withdrawn')
    assert current['status']=='cancelled'
    assert client.delete('/api/v1/auctions/'+row['id'],headers=data['owner']).status_code==405
    with pytest.raises(DBAPIError),db.begin_nested():db.execute(text('DELETE FROM sourcing_auctions WHERE id=:id'),{'id':row['id']})
    snap=db.scalar(select(m.Snapshot).where(m.Snapshot.auction_id==uuid.UUID(row['id'])))
    with pytest.raises(DBAPIError),db.begin_nested():db.execute(text("UPDATE sourcing_auction_snapshots SET stage='changed' WHERE id=:id"),{'id':snap.id})


def test_source_change_requires_reconfiguration_and_database_freeze(client,auction_data,db):
    data,payload,_,rfq=auction_data
    row=call(client,data,'/'+create(client,data,payload)['id']+'/submit',version=1)
    row=approve(client,data,row)
    from app.procurement.models import Document
    source=db.get(Document,uuid.UUID(rfq['id']));source.version+=1;db.commit()
    call(client,data,'/'+row['id']+'/publish',actor='manager',expected=409,version=row['version'])
    with pytest.raises(DBAPIError),db.begin_nested():db.execute(text("UPDATE sourcing_auctions SET title='Tampered' WHERE id=:id"),{'id':row['id']})


def test_two_level_matrix_clarification_and_rejection_do_not_publish(client,auction_data):
    data,payload,_,_=auction_data
    send(client,data,'approvals/matrices','owner',name='Auction two level authority',module='srm',approval_type='auction_configuration',
         steps=[{'role':'auction_approver'},{'role':'procurement_manager'}])
    row=create(client,data,payload);row=call(client,data,'/'+row['id']+'/submit',version=row['version'])
    # Configuration maker/owner cannot approve even if their role gains authority.
    approve(client,data,row,actor='owner',expected=403)
    assert approve(client,data,row)['status']=='pending_approval'
    assert approve(client,data,row,actor='manager')['status']=='approved'
    row=client.get('/api/v1/auctions/'+row['id'],headers=data['buyer']).json()
    row=call(client,data,'/'+row['id']+'/revise',version=row['version'],note='Supplier requested clearer specification')
    row=call(client,data,'/'+row['id']+'/submit',version=row['version'])
    inbox=client.get('/api/v1/approvals/requests?view=inbox',headers=data['auction_approver']).json()['items']
    request=next(r for r in inbox if r['source_id']==row['id'])
    response=client.post('/api/v1/approvals/requests/'+request['id']+'/decision',headers=data['auction_approver'],json=cmd(version=request['version'],action='clarify',note='Please verify the delivery address.'))
    assert response.status_code==200,response.text
    assert response.json()['status']=='clarification'
    call(client,data,'/'+row['id']+'/publish',actor='manager',expected=409,version=row['version'])
    response=client.post('/api/v1/approvals/requests/'+request['id']+'/decision',headers=data['buyer'],json=cmd(version=response.json()['version'],action='respond',note='The receiving location is independently verified.'))
    assert response.status_code==200
    response=client.post('/api/v1/approvals/requests/'+request['id']+'/decision',headers=data['auction_approver'],json=cmd(version=response.json()['version'],action='reject',note='Specifications need a complete revision.'))
    assert response.status_code==200
    assert client.get('/api/v1/auctions/'+row['id'],headers=data['buyer']).json()['status']=='rejected'


def test_fixed_payment_terms_change_invalidates_approval(client,auction_data,db):
    data,payload,_,_=auction_data
    row=create(client,data,payload);row=call(client,data,'/'+row['id']+'/submit',version=row['version']);row=approve(client,data,row)
    data['term'].days+=1;data['term'].version+=1;db.commit()
    result=call(client,data,'/'+row['id']+'/publish',actor='manager',expected=409,version=row['version'])
    assert result['error']['code']=='auction_terms_changed'


def test_approver_can_reject_an_expired_schedule(client,auction_data,monkeypatch):
    data,payload,_,_=auction_data
    row=create(client,data,payload);row=call(client,data,'/'+row['id']+'/submit',version=row['version'])
    request=client.get('/api/v1/approvals/requests?view=inbox&approval_type=auction_configuration',headers=data['auction_approver']).json()['items'][0]
    from app.auctions import service
    future=utcnow()+timedelta(days=3);monkeypatch.setattr(service,'utcnow',lambda:future)
    response=client.post('/api/v1/approvals/requests/'+request['id']+'/decision',headers=data['auction_approver'],json=cmd(version=request['version'],action='reject',note='The opening window has elapsed; please reschedule.'))
    assert response.status_code==200,response.text
    assert client.get('/api/v1/auctions/'+row['id'],headers=data['buyer']).json()['status']=='rejected'


def test_supplier_provisioning_delegates_bid_identity_without_internal_auction_access(client,sales,db):
    role=db.scalar(select(Role).where(Role.company_id.is_(None),Role.code=='supplier'))
    response=client.post('/api/v1/admin/users',headers=sales['owner'],json={'email':'bidder-provision@example.com','full_name':'Supplier Bidder',
        'password':'A-long-test-password!42','is_active':True,'role_ids':[str(role.id)]})
    assert response.status_code==200,response.text
    person=db.get(User,uuid.UUID(response.json()['id']));sales['accounts']['new_bidder']=person
    headers=header(sign_in(client,sales['accounts'],'new_bidder'))
    assert client.get('/api/v1/auctions',headers=headers).status_code==403
    assert client.get('/api/v1/work/catalog',headers=headers).status_code==403
    assert client.post('/api/v1/admin/roles',headers=sales['owner'],json={'code':'arbitrary_bid_grant','name':'Arbitrary grant','permissions':['auctions.bid']}).status_code==403


def test_earlier_editor_cannot_approve_after_another_buyer_resaves(client,auction_data):
    data,payload,_,_=auction_data
    row=create(client,data,payload)
    for actor in ('manager','buyer'):
        r=client.put('/api/v1/auctions/'+row['id'],headers=data[actor],json={**payload,'command_id':str(uuid.uuid4()),'version':row['version']})
        assert r.status_code==200,r.text
        row=r.json()
    row=call(client,data,'/'+row['id']+'/submit',version=row['version'])
    approve(client,data,row,actor='manager',expected=403)
    assert approve(client,data,row)['status']=='approved'


def test_approved_pr_can_source_an_auction_without_an_rfq(client,sales,procurement):
    data=procurement
    req=send(client,data,'srm/requirements',product_id=str(sales['product'].id),warehouse_id=data['warehouse_id'],quantity=12,needed_on=data['due'])
    from test_procurement import approve as approve_pr
    pr=send(client,data,'srm/requisitions',needed_on=data['due'],lines=[{'requirement_id':req['id'],'quantity':12}])
    pr=approve_pr(client,data,srm_action(client,data,pr,'submit'))
    payload=cmd(title='Approved PR auction',source_id=pr['id'],owner_id=str(sales['accounts']['buyer'].id),payment_term_id=str(sales['term'].id),
        required_on=data['due'],opens_at=(utcnow()+timedelta(days=1)).isoformat(),closes_at=(utcnow()+timedelta(days=2)).isoformat(),minimum_reduction='1',
        lots=[{'name':'Whole PR','source_line_ids':[l['id'] for l in pr['lines']],'specifications':'Food-safe packaging','starting_price':'1000'}])
    row=create(client,data,payload)
    response=client.post('/api/v1/srm/rfqs',headers=data['buyer'],json=cmd(requisition_id=pr['id'],closes_on=data['today'],supplier_ids=[data['supplier_id']]))
    assert response.status_code==409 and response.json()['error']['code']=='auction_source_claimed'
    assert row['config']['source_kind']=='requisition'


def test_two_buyers_cannot_claim_the_same_pr_concurrently(engine,committed_sales_company):
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy.orm import Session
    from fastapi import HTTPException
    from app.auctions import schemas as schema, service
    from app.masters.models import Product, PaymentTerm
    from app.procurement.models import Document, Line
    from app.sales.common import command
    ids=committed_sales_company
    with Session(engine) as db:
        warehouse=Warehouse(company_id=ids['company'],code='AUCT-WH',name='Auction warehouse',address={'line1':'Industrial Road'})
        db.add(warehouse);db.flush()
        pr=Document(company_id=ids['company'],code='AUCT-PR',kind='requisition',status='approved',warehouse_id=warehouse.id,created_by=ids['actor'],currency='INR')
        db.add(pr);db.flush();product=db.get(Product,ids['product'])
        line=Line(company_id=ids['company'],document_id=pr.id,product_id=product.id,uom_id=product.uom_id,base_uom_id=product.uom_id,quantity=12,base_quantity=12,factor=1)
        db.add(line);db.flush()
        term=db.scalar(select(PaymentTerm).where(PaymentTerm.company_id==ids['company']))
        payload={'title':'Concurrent PR auction','owner_id':str(ids['actor']),'source_id':str(pr.id),'payment_term_id':str(term.id),
            'required_on':str((utcnow()+timedelta(days=10)).date()),'opens_at':(utcnow()+timedelta(days=1)).isoformat(),
            'closes_at':(utcnow()+timedelta(days=2)).isoformat(),'minimum_reduction':'1',
            'lots':[{'name':'Lot','source_line_ids':[str(line.id)],'specifications':'Food-safe packaging','starting_price':'1000'}]}
        db.commit()
    def run(_):
        with Session(engine) as db:
            actor=db.get(User,ids['actor']);data=schema.Configuration(command_id=uuid.uuid4(),**payload)
            try:command(db,actor,'auction-race','auctions.create',data,lambda:service.save(db,data,actor));return 200
            except HTTPException as error:db.rollback();return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(run,range(2)))
    assert sorted(results)==[200,409]
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(m.Auction).where(m.Auction.company_id==ids['company']))==1
