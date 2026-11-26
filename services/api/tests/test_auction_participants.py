import uuid
from datetime import timedelta
import pytest
from sqlalchemy import select, func
from fastapi import HTTPException
from app.auctions import models as m, participants as p
from app.masters import models as master
from app.db.models import utcnow
from app.work.models import Notification
from test_auctions import auction_data, create, call, approve
from test_sales import sales, cmd
from test_wms import inventory
from test_procurement import procurement
from test_documents import documents, upload, PDF


@pytest.fixture
def published(client,auction_data,db):
    data,payload,_,_=auction_data
    product=data['product']
    category=master.ProductCategory(company_id=data['company'],code='PACKAGING',name='Food packaging')
    capability=master.SupplierCategory(company_id=data['company'],code='FOOD-PACK',name='Food contact packaging')
    db.add_all([category,capability]);db.flush();product.category_id=category.id
    supplier=db.get(master.Supplier,uuid.UUID(data['supplier_id']));supplier.onboarding_status='completed';supplier.supplied_categories=[capability]
    supplier2=db.get(master.Supplier,uuid.UUID(data['supplier2_id']));supplier2.onboarding_status='completed';supplier2.supplied_categories=[capability]
    db.commit()
    row=create(client,data,payload);row=call(client,data,'/'+row['id']+'/submit',version=row['version']);row=approve(client,data,row)
    row=call(client,data,'/'+row['id']+'/publish',actor='manager',version=row['version'])
    return data,row,[{'product_category_id':str(category.id),'supplier_category_id':str(capability.id)}]


def post(client,data,path,actor='buyer',expected=200,**body):
    r=client.post('/api/v1/'+path,headers=data[actor],json=cmd(**body))
    assert r.status_code==expected,r.text
    return r.json()


def invite(client,data,row,actor='vendor'):
    return post(client,data,f'auctions/{row["id"]}/participants',revision=row['revision'],supplier_id=data['supplier_id'] if actor=='vendor' else data['supplier2_id'],contact_id=str(data['accounts'][actor].id))


def qualify(client,data,row,part,coverage):
    return post(client,data,f'auctions/{row["id"]}/participants/{part["id"]}/qualify',actor='manager',version=part['version'],decision='qualified',coverage=coverage,note='Food-contact specifications and category manufacturing capability verified')


def test_invitation_qualification_terms_portal_scope_and_revision(client,published,db):
    data,row,coverage=published
    part=invite(client,data,row);path='supplier/auctions/'+part['id']
    assert client.get('/api/v1/'+path,headers=data['vendor2']).status_code==404
    assert client.get('/api/v1/'+path,headers=data['other']).status_code==403
    assert client.get('/api/v1/auctions/'+row['id'],headers=data['vendor']).status_code==403
    assert not client.get('/api/v1/supplier/auctions',headers=data['vendor2']).json()
    detail=client.get('/api/v1/'+path,headers=data['vendor']).json()
    assert detail['config']['lots'] and 'source_fingerprint' not in detail['config']
    post(client,data,path+'/respond','vendor',expected=409,version=part['version'],decision='confirm',accept_terms=True,terms_digest=detail['terms_digest'])
    part=qualify(client,data,row,part,coverage)
    post(client,data,path+'/respond','vendor',expected=422,version=part['version'],decision='confirm',accept_terms=False,terms_digest=detail['terms_digest'])
    part=post(client,data,path+'/respond','vendor',version=part['version'],decision='confirm',accept_terms=True,terms_digest=detail['terms_digest'])
    assert part['ready_to_bid'] and part['terms_accepted'] and not part['bidding_enabled']
    with pytest.raises(HTTPException) as error:p.require_bid_eligible(db,uuid.UUID(part['id']),data['accounts']['vendor'])
    assert error.value.status_code==409  # Future, scheduled auctions cannot accept bids.
    assert client.get('/api/v1/work/catalog',headers=data['vendor']).status_code==403
    assert client.get('/api/v1/supplier/auctions/notices',headers=data['vendor']).json()
    current=client.get('/api/v1/auctions/'+row['id'],headers=data['buyer']).json()
    call(client,data,'/'+row['id']+'/revise',version=current['version'],note='Required specification changed')
    detail=client.get('/api/v1/'+path,headers=data['vendor']).json()
    assert not detail['ready_to_bid'] and 'config' not in detail
    post(client,data,path+'/respond','vendor',expected=409,version=part['version'],decision='confirm',accept_terms=True,terms_digest='old')


def test_category_onboarding_document_block_and_contact_checks(client,published,db):
    data,row,coverage=published
    post(client,data,f'auctions/{row["id"]}/participants',expected=422,revision=1,supplier_id=data['supplier_id'],contact_id=str(data['accounts']['vendor2'].id))
    part=invite(client,data,row)
    post(client,data,f'auctions/{row["id"]}/participants/{part["id"]}/qualify',actor='buyer',expected=403,version=1,decision='qualified',coverage=coverage,note='Check')
    post(client,data,f'auctions/{row["id"]}/participants/{part["id"]}/qualify',actor='manager',expected=422,version=1,decision='qualified',coverage=[],note='Cannot cover categories')
    supplier=db.get(master.Supplier,uuid.UUID(data['supplier_id']));supplier.status='blocked';db.commit()
    post(client,data,f'auctions/{row["id"]}/participants/{part["id"]}/qualify',actor='manager',expected=409,version=1,decision='qualified',coverage=coverage,note='Blocked supplier')
    assert 'config' not in client.get('/api/v1/supplier/auctions/'+part['id'],headers=data['vendor']).json()
    supplier.status='approved';db.commit();part=qualify(client,data,row,part,coverage)
    accepted_view=client.get('/api/v1/supplier/auctions/'+part['id'],headers=data['vendor']).json()
    supplier.supplied_categories=[];db.commit()
    detail=client.get('/api/v1/supplier/auctions/'+part['id'],headers=data['vendor']).json()
    assert 'config' not in detail and not detail['ready_to_bid']
    post(client,data,'supplier/auctions/'+part['id']+'/respond','vendor',expected=409,version=part['version'],decision='confirm',accept_terms=True,terms_digest=accepted_view['terms_digest'])


def test_shared_clarifications_no_other_private_questions_and_immutable_answers(client,published,db):
    data,row,coverage=published
    a=invite(client,data,row);b=invite(client,data,row,'vendor2')
    question=post(client,data,'supplier/auctions/'+a['id']+'/questions','vendor',question='Is a sample certificate required before opening?')
    assert not client.get('/api/v1/supplier/auctions/'+b['id'],headers=data['vendor2']).json()['clarifications']
    answerpath=f'auctions/{row["id"]}/questions/{question["id"]}/answer'
    post(client,data,answerpath,'manager',version=1,answer='A current food-contact certificate is required for technical qualification.')
    one=client.get('/api/v1/supplier/auctions/'+a['id'],headers=data['vendor']).json()['clarifications'][0]
    two=client.get('/api/v1/supplier/auctions/'+b['id'],headers=data['vendor2']).json()['clarifications'][0]
    assert one['answer']==two['answer'] and 'supplier' not in two
    post(client,data,answerpath,'manager',expected=409,version=2,answer='An uncontrolled changed answer')
    assert db.scalar(select(func.count()).select_from(Notification).where(Notification.company_id==data['company'],Notification.event_key.contains('clarification:')))==2


def test_reminders_idempotent_decline_and_revocation(client,published,db,monkeypatch):
    data,row,coverage=published
    part=invite(client,data,row)
    item=db.get(m.Auction,uuid.UUID(row['id']))
    from datetime import datetime
    now=datetime.fromisoformat(item.config['opens_at'])-timedelta(hours=2)
    monkeypatch.setattr(p,'utcnow',lambda:now)
    p.reminders(db,data['company']);p.reminders(db,data['company']);db.flush()
    assert db.scalar(select(func.count()).select_from(Notification).where(Notification.event_key==f'auction-participant:{part["id"]}:reminder'))==1
    part=post(client,data,'supplier/auctions/'+part['id']+'/respond','vendor',version=1,decision='decline')
    assert part['participation']=='declined' and not part['ready_to_bid']
    part=post(client,data,f'auctions/{row["id"]}/participants/{part["id"]}/revoke','manager',version=part['version'],note='Supplier withdrew from procurement')
    assert not client.get('/api/v1/supplier/auctions/'+part['id'],headers=data['vendor']).json().get('config')
    post(client,data,'supplier/auctions/'+part['id']+'/questions','vendor',expected=404,question='Should no longer be allowed to see specifications')


def test_expired_supplier_certificate_blocks_invitation_and_confirmation(client,published,documents,db):
    data,row,coverage=published
    part=invite(client,data,row);part=qualify(client,data,row,part,coverage)
    yesterday=str(p.c.today(db,data['accounts']['owner'])-timedelta(days=1))
    r=upload(client,data,documents,category_id=documents['SUPPLIER_CERTIFICATE'],entity_type='supplier',entity_id=data['supplier_id'],expires_on=yesterday)
    assert r.status_code==200,r.text
    post(client,data,'supplier/auctions/'+part['id']+'/respond','vendor',expected=409,version=part['version'],decision='confirm',accept_terms=True,terms_digest='invalid')
    assert not client.get('/api/v1/supplier/auctions/'+part['id'],headers=data['vendor']).json().get('config')
    candidates=client.get('/api/v1/auctions/'+row['id']+'/candidates',headers=data['buyer']).json()
    assert data['supplier_id'] not in {c['id'] for c in candidates}


def test_shared_auction_attachments_use_invitation_and_frozen_revision_access(client,published,documents,db):
    data,row,coverage=published
    # An approved publication is frozen, including the attachment service.
    r=upload(client,data,documents,entity_type='auction',entity_id=row['id'],category_id=documents['GENERAL'],shared=True)
    assert r.status_code==409
    current=call(client,data,'/'+row['id']+'/revise',version=row['version'],note='Attach the approved food-contact specification')
    r=upload(client,data,documents,entity_type='auction',entity_id=row['id'],category_id=documents['GENERAL'],shared=True)
    assert r.status_code==200,r.text
    doc=r.json();url=f'/api/v1/documents/records/{doc["id"]}/versions/1/download'
    assert client.get(url,headers=data['vendor']).status_code==404
    current=call(client,data,'/'+row['id']+'/submit',version=current['version']);current=approve(client,data,current)
    current=call(client,data,'/'+row['id']+'/publish',actor='manager',version=current['version'])
    part=invite(client,data,current)
    assert client.get(url,headers=data['vendor']).content==PDF
    assert client.get(url,headers=data['vendor2']).status_code==404
    post(client,data,f'auctions/{current["id"]}/participants/{part["id"]}/revoke','manager',version=part['version'],note='No longer participating')
    assert client.get(url,headers=data['vendor']).status_code==404


def test_cutoff_stale_version_duplicate_and_sender_mail_revalidation(client,published,db,monkeypatch):
    data,row,coverage=published
    body=cmd(revision=1,supplier_id=data['supplier_id'],contact_id=str(data['accounts']['vendor'].id))
    path='/api/v1/auctions/'+row['id']+'/participants'
    a=client.post(path,headers=data['buyer'],json=body)
    assert a.status_code==200
    assert client.post(path,headers=data['buyer'],json=body).json()==a.json()
    post(client,data,'auctions/'+row['id']+'/participants',expected=409,revision=1,supplier_id=data['supplier_id'],contact_id=str(data['accounts']['vendor'].id))
    part=a.json();part=qualify(client,data,row,part,coverage)
    post(client,data,'supplier/auctions/'+part['id']+'/respond','vendor',expected=409,version=1,decision='decline')
    from app.work.mail import deliver
    sent=[];deliver(db,company_id=data['company'],limit=1000,transport=sent.append)
    assert any('Auction invitation' in message['Subject'] for message in sent)
    from datetime import datetime
    monkeypatch.setattr(p,'utcnow',lambda:datetime.fromisoformat(row['config']['opens_at']))
    post(client,data,'supplier/auctions/'+part['id']+'/questions','vendor',expected=409,question='Question arriving after pre-bid cutoff')
    post(client,data,'supplier/auctions/'+part['id']+'/respond','vendor',expected=409,version=part['version'],decision='decline')


def test_participant_authorization_refreshes_a_prelock_identity_map(client,published,db):
    from sqlalchemy import update
    data,row,coverage=published
    invited=invite(client,data,row)
    ident=uuid.UUID(invited['id']);user=data['accounts']['vendor']
    cached,item=p.portal_access(db,ident,user)
    assert cached.version==1
    # Simulate a concurrently committed qualification while this request was
    # waiting for serialization; bypass ORM synchronization of the cached copy.
    db.execute(update(m.Participant).where(m.Participant.id==ident).values(version=2).execution_options(synchronize_session=False))
    current,_=p.portal_access(db,ident,user)
    assert current.version==2
    post(client,data,'supplier/auctions/'+str(ident)+'/respond','vendor',expected=409,version=1,decision='decline')
