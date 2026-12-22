import uuid
from datetime import datetime,timedelta
import pytest
from sqlalchemy import select,text,func
from sqlalchemy.exc import DBAPIError
from app.auctions import live,models as m
from test_auction_participants import published,invite,qualify,post
from test_auctions import auction_data
from test_sales import sales,cmd,committed_sales_company
from test_wms import inventory
from test_procurement import procurement


@pytest.fixture
def room(client,published,db,monkeypatch):
    data,auction,coverage=published
    participants=[]
    for actor in ('vendor','vendor2'):
        part=qualify(client,data,auction,invite(client,data,auction,actor),coverage)
        detail=client.get('/api/v1/supplier/auctions/'+part['id'],headers=data[actor]).json()
        post(client,data,'supplier/auctions/'+part['id']+'/respond',actor,version=part['version'],decision='confirm',accept_terms=True,terms_digest=detail['terms_digest'])
        participants.append(part)
    now={'at':datetime.fromisoformat(auction['config']['opens_at'])}
    monkeypatch.setattr(live,'clock',lambda db:now['at'])
    return data,auction,participants,now


def get(client,data,part,actor='vendor'):
    response=client.get('/api/v1/supplier/auctions/'+part['id']+'/room',headers=data[actor]);assert response.status_code==200,response.text
    return response.json()


def bid(client,data,part,state,amount='9900.00',actor='vendor',**changes):
    payload=cmd(revision=state['revision'],sequence=state['sequence'],prices=[{'lot':0,'amount':amount}]);payload.update(changes)
    response=client.post('/api/v1/supplier/auctions/'+part['id']+'/bids',headers=data[actor],json=payload)
    assert response.status_code==200,response.text
    return response.json(),payload


def test_live_bids_ranks_ties_replay_and_immutable_history(client,room,db):
    data,auction,parts,now=room
    state=get(client,data,parts[0]);assert state['phase']=='live' and state['can_bid']
    first,payload=bid(client,data,parts[0],state)
    assert first['accepted'] and first['accepted_at']==now['at'].isoformat()
    opened=db.scalar(select(m.Event).where(m.Event.auction_id==uuid.UUID(auction['id']),m.Event.action=='bidding_opened'))
    accepted_event=db.scalar(select(m.Event).where(m.Event.auction_id==uuid.UUID(auction['id']),m.Event.action=='bidding_accepted'))
    assert opened.actor_id is None and accepted_event.actor_id==data['accounts']['vendor'].id
    replay=client.post('/api/v1/supplier/auctions/'+parts[0]['id']+'/bids',headers=data['vendor'],json=payload)
    assert replay.json()==first
    conflict=client.post('/api/v1/supplier/auctions/'+parts[0]['id']+'/bids',headers=data['vendor'],json={**payload,'prices':[{'lot':0,'amount':'9700'}]}).json()
    assert not conflict['accepted'] and conflict['code']=='command_conflict'
    second,_=bid(client,data,parts[1],get(client,data,parts[1],'vendor2'),actor='vendor2')
    assert second['accepted'] and second['bid']['rank']==2
    own=get(client,data,parts[0]);other=get(client,data,parts[1],'vendor2')
    assert own['own_bid']['rank']==1 and other['own_bid']['rank']==2
    assert len(own['history'])==1 and 'supplier' not in str(own['history'])
    assert str(data['accounts']['vendor2'].id) not in str(own) and data['accounts']['vendor2'].email not in str(own)
    assert client.get('/api/v1/supplier/auctions/'+parts[0]['id']+'/room',headers=data['vendor2']).status_code==404
    assert client.get('/api/v1/auctions/'+auction['id']+'/live',headers=data['vendor']).status_code==403
    with pytest.raises(DBAPIError),db.begin_nested():db.execute(text('UPDATE sourcing_auction_bids SET total=1 WHERE auction_id=:id'),{'id':auction['id']})
    with pytest.raises(DBAPIError),db.begin_nested():db.execute(text('DELETE FROM sourcing_auction_bids WHERE auction_id=:id'),{'id':auction['id']})
    with pytest.raises(DBAPIError),db.begin_nested():db.execute(text("UPDATE sourcing_auction_bid_attempts SET fingerprint='changed' WHERE auction_id=:id"),{'id':auction['id']})


@pytest.mark.parametrize('amount,code',[('1.001','price_precision'),('NaN','price_precision'),('1e3','price_precision'),('-1','price_precision'),('0','price_precision'),('9999','minimum_reduction')])
def test_rejected_bids_have_durable_server_acknowledgements(client,room,db,amount,code):
    data,auction,parts,now=room
    rejected,payload=bid(client,data,parts[0],get(client,data,parts[0]),amount)
    assert not rejected['accepted'] and rejected['code']==code and rejected['server_at']==now['at'].isoformat()
    now['at']+=timedelta(seconds=1)
    assert client.post('/api/v1/supplier/auctions/'+parts[0]['id']+'/bids',headers=data['vendor'],json=payload).json()==rejected
    assert not db.scalar(select(m.Bid.id).where(m.Bid.auction_id==uuid.UUID(auction['id'])))


def test_stale_sequence_coverage_reduction_and_buyer_visibility(client,room):
    data,auction,parts,now=room
    stale=get(client,data,parts[0]);assert bid(client,data,parts[0],stale)[0]['accepted']
    rejected,_=bid(client,data,parts[1],stale,actor='vendor2');assert rejected['code']=='stale_room'
    current=get(client,data,parts[0])
    assert bid(client,data,parts[0],current,'9899')[0]['code']=='minimum_reduction'
    assert bid(client,data,parts[0],current,prices=[{'lot':1,'amount':'9000'}])[0]['code']=='lot_coverage'
    assert bid(client,data,parts[0],current,'9895')[0]['accepted']
    buyer=client.get('/api/v1/auctions/'+auction['id']+'/live',headers=data['manager']).json()
    assert buyer['eligible_suppliers']==2 and buyer['bidding_suppliers']==1 and len(buyer['price_movements'])==2
    assert buyer['offers'][0]['supplier'] and buyer['offers'][0]['total']=='9895.00'


def test_extensions_limit_exact_deadline_and_response_recovery_after_close(client,room,db):
    data,auction,parts,now=room
    get(client,data,parts[0])
    for index in range(auction['config']['maximum_extensions']+1):
        state=get(client,data,parts[0]);now['at']=datetime.fromisoformat(state['closes_at'])-timedelta(seconds=1)
        result,payload=bid(client,data,parts[0],state,str(9900-index*10))
        assert result['accepted'] and result['extensions']==min(index+1,auction['config']['maximum_extensions'])
    other=get(client,data,parts[1],'vendor2');bid(client,data,parts[1],other,'9800',actor='vendor2')
    state=get(client,data,parts[0]);now['at']=datetime.fromisoformat(state['closes_at'])
    closed=get(client,data,parts[0]);assert closed['phase']=='closed' and closed['outcome']=='completed'
    assert bid(client,data,parts[0],closed,'9700')[0]['code']=='auction_not_live'
    assert client.post('/api/v1/supplier/auctions/'+parts[0]['id']+'/bids',headers=data['vendor'],json=payload).json()==result
    assert db.scalar(select(func.count()).select_from(m.Bid).where(m.Bid.auction_id==uuid.UUID(auction['id'])))==7


def test_technical_pause_resume_cancellation_retains_bids(client,room):
    data,auction,parts,now=room
    bid(client,data,parts[0],get(client,data,parts[0]))
    path='auctions/'+auction['id']
    buyer=client.get('/api/v1/'+path+'/live',headers=data['manager']).json()
    remaining=(datetime.fromisoformat(buyer['closes_at'])-now['at']).total_seconds()
    paused=post(client,data,path+'/control','manager',revision=1,sequence=buyer['sequence'],action='pause',note='Buyer reported a connectivity incident')
    assert paused['phase']=='paused'
    assert bid(client,data,parts[0],get(client,data,parts[0]),'9800')[0]['code']=='auction_not_live'
    now['at']+=timedelta(hours=4)
    resumed=post(client,data,path+'/control','manager',revision=1,sequence=paused['sequence'],action='resume',note='Connectivity restored for the invited suppliers')
    assert (datetime.fromisoformat(resumed['closes_at'])-now['at']).total_seconds()==remaining
    cancelled=post(client,data,path+'/control','manager',revision=1,sequence=resumed['sequence'],action='cancel',note='Business demand withdrawn by authorized manager')
    assert cancelled['phase']=='cancelled' and len(cancelled['history'])==1
    assert bid(client,data,parts[0],get(client,data,parts[0]),'9800')[0]['code']=='auction_not_live'


def test_insufficient_participation_and_later_eligibility_loss(client,room,db):
    from app.masters.models import Supplier
    data,auction,parts,now=room
    supplier=db.get(Supplier,uuid.UUID(data['supplier2_id']));supplier.status='blocked';db.commit()
    state=get(client,data,parts[0]);assert state['phase']=='closed' and state['outcome']=='insufficient_participation'
    assert not state['can_bid']


def test_live_eligibility_loss_pauses_and_cannot_resume_until_restored(client,room,db):
    from app.masters.models import Supplier
    data,auction,parts,now=room
    get(client,data,parts[0]);supplier=db.get(Supplier,uuid.UUID(data['supplier2_id']));supplier.status='blocked';db.commit()
    state=get(client,data,parts[0]);assert state['phase']=='paused' and state['outcome']=='insufficient_eligibility'
    post(client,data,'auctions/'+auction['id']+'/control','manager',expected=409,revision=1,sequence=state['sequence'],action='resume',note='Insufficient eligible suppliers still outstanding')


def test_close_without_minimum_actual_bidders_is_not_success(client,room):
    data,auction,parts,now=room
    bid(client,data,parts[0],get(client,data,parts[0]))
    state=get(client,data,parts[0]);now['at']=datetime.fromisoformat(state['closes_at'])
    assert get(client,data,parts[0])['outcome']=='insufficient_bids'


def test_insufficient_bids_can_start_a_new_approved_revision_without_erasing_offers(client,room,db):
    data,auction,parts,now=room
    accepted,_=bid(client,data,parts[0],get(client,data,parts[0]))
    state=get(client,data,parts[0]);now['at']=datetime.fromisoformat(state['closes_at']);get(client,data,parts[0])
    detail=client.get('/api/v1/auctions/'+auction['id'],headers=data['buyer']).json()
    assert 'revise' in detail['actions']
    next_revision=post(client,data,'auctions/'+auction['id']+'/revise',version=detail['version'],note='Insufficient supplier bids; obtain a fresh approved schedule')
    assert next_revision['revision']==2 and next_revision['status']=='draft'
    assert db.get(m.Bid,uuid.UUID(accepted['bid']['id'])).revision==1
    assert client.get('/api/v1/supplier/auctions/'+parts[0]['id']+'/room',headers=data['vendor']).status_code==404


def test_percentage_reduction_floors_to_valid_paise(client,published,db,monkeypatch):
    # Build a fresh draft revision so commercial rules change through the normal
    # publication/terms path rather than mutating a published auction.
    from test_auctions import call,approve
    data,auction,coverage=published
    auction=call(client,data,'/'+auction['id']+'/revise',version=auction['version'],note='Use percentage reduction for this new revision')
    config=auction['config'];config={k:value for k,value in config.items() if k in __import__('app.auctions.schemas',fromlist=['Configuration']).Configuration.model_fields}
    config.update(title=auction['title'],source_id=auction['source_id'],owner_id=auction['owner_id'],version=auction['version'],reduction_type='percent',minimum_reduction='1.01')
    response=client.put('/api/v1/auctions/'+auction['id'],headers=data['buyer'],json=cmd(**config));assert response.status_code==200,response.text
    auction=call(client,data,'/'+auction['id']+'/submit',version=response.json()['version']);auction=approve(client,data,auction)
    auction=call(client,data,'/'+auction['id']+'/publish',actor='manager',version=auction['version'])
    parts=[]
    for actor in ('vendor','vendor2'):
        part=qualify(client,data,auction,invite(client,data,auction,actor),coverage)
        detail=client.get('/api/v1/supplier/auctions/'+part['id'],headers=data[actor]).json()
        post(client,data,'supplier/auctions/'+part['id']+'/respond',actor,version=part['version'],decision='confirm',accept_terms=True,terms_digest=detail['terms_digest']);parts.append(part)
    monkeypatch.setattr(live,'clock',lambda db:datetime.fromisoformat(auction['config']['opens_at']))
    state=get(client,data,parts[0]);assert bid(client,data,parts[0],state,'9899.00')[0]['accepted']
    state=get(client,data,parts[0]);assert bid(client,data,parts[0],state,'9799.03')[0]['code']=='minimum_reduction'
    assert bid(client,data,parts[0],state,'9799.02')[0]['accepted']


@pytest.fixture
def concurrent_round(engine,committed_sales_company,request):
    from sqlalchemy.orm import Session
    from app.db.models import User,Role,utcnow
    from app.masters import models as master
    from app.procurement import models as pm
    from app.auctions import schemas as s,service as v,participants as p
    ids=committed_sales_company
    with Session(engine,expire_on_commit=False) as db:
        owner=db.get(User,ids['actor']);product=db.get(master.Product,ids['product'])
        category=master.ProductCategory(company_id=ids['company'],code='RACE-PC',name='Cup category')
        capability=master.SupplierCategory(company_id=ids['company'],code='RACE-SC',name='Cup manufacturing')
        warehouse=master.Warehouse(company_id=ids['company'],code='RACE-WH',name='Bengaluru warehouse')
        db.add_all([category,capability,warehouse]);db.flush();product.category_id=category.id
        pr=pm.Document(company_id=ids['company'],code='RACE-PR',kind='requisition',status='approved',warehouse_id=warehouse.id,created_by=owner.id,currency='INR')
        db.add(pr);db.flush();line=pm.Line(company_id=ids['company'],document_id=pr.id,product_id=product.id,uom_id=product.uom_id,base_uom_id=product.uom_id,quantity=12,base_quantity=12,factor=1)
        db.add(line);db.flush()
        source_lines=[line.id]
        if getattr(request,'param',None)=='commercial_group':
            extra=master.Product(company_id=ids['company'],code='RACE-EXTRA',name='Paper cup lids',uom_id=product.uom_id,purchase_uom_id=product.uom_id,sales_uom_id=product.uom_id,category_id=category.id,gst_rate=18)
            db.add(extra);db.flush();extra_line=pm.Line(company_id=ids['company'],document_id=pr.id,product_id=extra.id,uom_id=extra.uom_id,base_uom_id=extra.uom_id,quantity=3,base_quantity=3,factor=1)
            db.add(extra_line);db.flush();source_lines.append(extra_line.id)
        term=db.scalar(select(master.PaymentTerm).where(master.PaymentTerm.company_id==ids['company']))
        opens=utcnow()+timedelta(days=1)
        payload=s.Configuration(**cmd(evaluation_policy='delivered_net_full_basket_v1' if str(getattr(request,'param','')).startswith('commercial') else None,title='Concurrent auction',source_id=pr.id,owner_id=owner.id,payment_term_id=term.id,required_on=(opens+timedelta(days=2)).date(),
            opens_at=opens,closes_at=opens+timedelta(hours=2),minimum_reduction='5',maximum_extensions=0,extension_window_seconds=0,extension_duration_seconds=0,
            lots=[{'name':'Cup lot','source_line_ids':source_lines,'specifications':'Food-contact cups','starting_price':'10000'}]))
        _,_,config=v.configuration(db,payload,owner)
        if getattr(request,'param',None)=='legacy':
            for key in live.POLICIES:config.pop(key,None)
        auction=m.Auction(company_id=ids['company'],code='RACE-RA',title=payload.title,status='scheduled',created_by=owner.id,owner_id=owner.id,edited_by=owner.id,approved_by=owner.id,source_id=pr.id,requisition_id=pr.id,config=config)
        db.add(auction);db.flush();role=db.scalar(select(Role).where(Role.code=='supplier',Role.company_id.is_(None)))
        people=[];parts=[]
        for index in range(2):
            supplier=master.Supplier(company_id=ids['company'],code='RACE-S'+str(index),name='Race supplier '+str(index),legal_name='Race supplier',status='approved',onboarding_status='completed',supplied_categories=[capability])
            user=User(company_id=ids['company'],email=str(uuid.uuid4())+'@race.example.com',full_name='Race bidder '+str(index),password_hash='unused',roles=[role])
            db.add_all([supplier,user]);db.flush();db.add(pm.SupplierAccess(company_id=ids['company'],user_id=user.id,supplier_id=supplier.id))
            participant=m.Participant(company_id=ids['company'],auction_id=auction.id,revision=1,supplier_id=supplier.id,contact_id=user.id,invited_by=owner.id,
                qualification='qualified',participation='confirmed',evidence={'coverage':[{'product_category_id':str(category.id),'supplier_category_id':str(capability.id)}]},acceptance={'terms_digest':p.terms_digest(auction)})
            db.add(participant);db.flush();people.append(user.id);parts.append(participant.id)
        db.commit()
        return {**ids,'auction':auction.id,'users':people,'participants':parts,'opens':opens}


@pytest.mark.parametrize('same_command',[False,True])
def test_real_concurrent_bids_and_duplicate_retry_have_one_serial_outcome(engine,concurrent_round,monkeypatch,same_command):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from sqlalchemy.orm import Session
    from app.db.models import User
    from app.auctions.schemas import BidInput
    ids=concurrent_round;monkeypatch.setattr(live,'clock',lambda db:ids['opens'])
    with Session(engine) as db:state=live.get_room(db,db.get(User,ids['users'][0]),ids['participants'][0])
    command_id=uuid.uuid4();barrier=Barrier(2)
    def run(index):
        which=0 if same_command else index
        with Session(engine) as db:
            user=db.get(User,ids['users'][which]);payload=BidInput(command_id=command_id if same_command else uuid.uuid4(),revision=1,sequence=state['sequence'],prices=[{'lot':0,'amount':'9900'}])
            barrier.wait(timeout=10)
            return live.submit(db,user,ids['participants'][which],payload,'race-test')
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,range(2)))
    if same_command:assert results[0]==results[1] and results[0]['accepted']
    else:assert sorted(r['code'] for r in results)==['bid_accepted','stale_room']
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(m.Bid).where(m.Bid.auction_id==ids['auction']))==1


def test_bid_waiting_for_lock_uses_post_lock_time_and_cannot_enter_after_close(engine,concurrent_round,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from sqlalchemy.orm import Session
    from app.db.models import User
    from app.auctions.schemas import BidInput
    import time
    ids=concurrent_round;monkeypatch.setattr(live,'clock',lambda db:ids['opens'])
    with Session(engine) as db:
        user=db.get(User,ids['users'][0]);state=live.get_room(db,user,ids['participants'][0]);row=db.scalar(select(m.Round).where(m.Round.auction_id==ids['auction']))
        row.closes_at=ids['opens']+timedelta(milliseconds=200);db.commit()
    beginning=time.monotonic();monkeypatch.setattr(live,'clock',lambda db:ids['opens']+timedelta(seconds=time.monotonic()-beginning))
    entered=Event()
    with Session(engine) as blocker:
        from app.sales.common import lock
        lock(blocker,type('Actor',(),{'company_id':ids['company']})())
        def submit():
            with Session(engine) as db:
                user=db.get(User,ids['users'][0]);entered.set()
                return live.submit(db,user,ids['participants'][0],BidInput(command_id=uuid.uuid4(),revision=1,sequence=state['sequence'],prices=[{'lot':0,'amount':'9900'}]),'late-lock')
        with ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(submit);assert entered.wait(5)
            time.sleep(.3);blocker.commit();result=future.result(timeout=15)
    assert not result['accepted'] and result['code']=='auction_not_live'
    with Session(engine) as db:assert not db.scalar(select(m.Bid.id).where(m.Bid.auction_id==ids['auction']))


@pytest.mark.parametrize('concurrent_round',['legacy'],indirect=True)
def test_legacy_publication_requires_revision_and_cannot_silently_enable_bidding(engine,concurrent_round,monkeypatch):
    from sqlalchemy.orm import Session
    from app.db.models import User
    from app.auctions import schemas as s,service as v
    ids=concurrent_round;at=ids['opens']+timedelta(seconds=1)
    monkeypatch.setattr(live,'clock',lambda db:at);monkeypatch.setattr(v,'utcnow',lambda:at)
    with Session(engine) as db:
        user=db.get(User,ids['users'][0]);state=live.get_room(db,user,ids['participants'][0]);assert state['phase']=='blocked' and not state['rules_supported']
        result=live.submit(db,user,ids['participants'][0],s.BidInput(command_id=uuid.uuid4(),revision=1,sequence=state['sequence'],prices=[{'lot':0,'amount':'9900'}]),'legacy')
        assert not result['accepted']
        owner=db.get(User,ids['actor']);item=v.own(db,ids['auction'],owner)
        revised=v.act(db,item,s.Version(command_id=uuid.uuid4(),version=item.version,note='Publish explicitly approved live bidding rules'),owner,'revise')
        assert revised['status']=='draft' and revised['revision']==2
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as error:v.act(db,item,s.Version(command_id=uuid.uuid4(),version=item.version),owner,'submit')
        assert error.value.detail['code']=='auction_rules_revision_required'


def test_clock_worker_closes_without_a_connected_browser_once(engine,concurrent_round,monkeypatch):
    from sqlalchemy.orm import Session
    from app.db.models import User
    from app.db import session
    ids=concurrent_round;now={'at':ids['opens']}
    monkeypatch.setattr(live,'clock',lambda db:now['at'])
    monkeypatch.setattr(session,'SessionLocal',lambda:Session(engine))
    with Session(engine) as db:live.get_room(db,db.get(User,ids['users'][0]),ids['participants'][0])
    now['at']+=timedelta(hours=3)
    live.sweep(ids['company']);live.sweep(ids['company'])
    with Session(engine) as db:
        assert db.get(m.Auction,ids['auction']).status=='closed'
        assert db.scalar(select(m.Round).where(m.Round.auction_id==ids['auction'])).outcome=='insufficient_bids'
        assert db.scalar(select(func.count()).select_from(m.Event).where(m.Event.auction_id==ids['auction'],m.Event.action=='bidding_closed'))==1


def test_best_price_visibility_suggested_bid_buyer_extension_and_early_close(client,room):
    from decimal import Decimal
    data,auction,parts,now=room
    config=auction['config'];assert config['reduction_type']=='amount'
    step=Decimal(config['minimum_reduction'])
    state=get(client,data,parts[0])
    assert state['visibility']=='best_price_and_rank' and state['market']['best_total'] is None and state['rules']['terms_digest']
    assert state['rules']['visibility']=='best_price_and_rank' and state['rules']['delivery_terms']
    bid(client,data,parts[0],state,'9900.00')
    other=get(client,data,parts[1],'vendor2');market=other['market']
    # Lowest bid now and the bidder's own rank, never who placed it; a suggested bid that takes rank 1.
    assert Decimal(market['best_total'])==Decimal('9900') and market['rank'] is None and not market['leading']
    assert Decimal(market['suggested_total'])==Decimal('9900')-step and 'To take rank 1' in market['suggestion']
    assert data['accounts']['vendor'].email not in str(other) and str(data['accounts']['vendor'].id) not in str(other)
    assert bid(client,data,parts[1],other,market['suggested_total'],actor='vendor2')[0]['bid']['rank']==1
    mine=get(client,data,parts[0])['market']
    assert mine['rank']==2 and Decimal(mine['best_total'])==Decimal('9900')-step
    assert get(client,data,parts[1],'vendor2')['market']['leading']
    # Buyer adds 2 minutes (logged, suppliers told) without making open bid forms stale; then closes early with a reason.
    path='auctions/'+auction['id']
    buyer=client.get('/api/v1/'+path+'/live',headers=data['manager']).json()
    post(client,data,path+'/control','manager',expected=422,revision=1,sequence=buyer['sequence'],action='extend',note='')
    extended=post(client,data,path+'/control','manager',revision=1,sequence=buyer['sequence'],action='extend',note='Supplier reported a slow connection')
    assert (datetime.fromisoformat(extended['closes_at'])-datetime.fromisoformat(buyer['closes_at'])).total_seconds()==120
    assert extended['buyer_extensions']==1 and extended['sequence']==buyer['sequence']
    closed=post(client,data,path+'/control','manager',revision=1,sequence=extended['sequence'],action='close',note='Both suppliers confirmed final offers')
    assert closed['phase']=='closed' and closed['outcome']=='completed'
    assert {'bidding_extended_by_buyer','bidding_closed_early','bidding_closed'}<={e['action'] for e in closed['history_events']}
