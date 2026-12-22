import uuid
from datetime import datetime
from decimal import Decimal as D
import pytest
from sqlalchemy import select,func,text
from sqlalchemy.exc import DBAPIError
from app.auctions import models as m
from app.procurement import models as pm
from app.masters import models as master
from test_auction_live import room,get,bid
from test_auction_participants import published,invite,qualify,post
from test_auctions import auction_data
from test_sales import sales,cmd
from test_wms import inventory
from test_procurement import procurement,action,approve,send,receive,inspect,invoice
from test_auction_live import concurrent_round
from test_sales import committed_sales_company


@pytest.fixture
def commercial_room(auction_data,request):
    auction_data[1].update(evaluation_policy='delivered_net_full_basket_v1',charges_tax_rate='18')
    return request.getfixturevalue('room')


def offer(client,data,part,state,source,price='600',freight='100',actor='vendor',**changes):
    total=D(source['quantity'])*D(price)+D(freight)
    return bid(client,data,part,state,format(total,'.2f'),actor=actor,breakdown=[{'lot':0,'items':[{'source_line_id':source['id'],'unit_price':price}],'freight':freight}],**changes)


@pytest.fixture
def closed(client,commercial_room):
    data,auction,parts,now=commercial_room;source=auction['config']['lines'][0]
    first,_=offer(client,data,parts[0],get(client,data,parts[0]),source)
    second,_=offer(client,data,parts[1],get(client,data,parts[1],'vendor2'),source,'590','110','vendor2')
    assert first['accepted'],first
    assert second['accepted'],second
    now['at']=datetime.fromisoformat(get(client,data,parts[0])['closes_at']);get(client,data,parts[0])
    auction=client.get('/api/v1/auctions/'+auction['id'],headers=data['buyer']).json()
    return data,auction,parts,now,first,second


def recommend(client,data,auction,bid_id,expected=200):
    return post(client,data,'auctions/'+auction['id']+'/awards',expected=expected,version=auction['version'],bid_id=bid_id,justification='Selected eligible supplier under published commercial terms')


def review(client,data,award,decision='approve',actor='auction_approver',expected=200):
    rows=client.get('/api/v1/approvals/requests?view=all&approval_type=auction_award',headers=data[actor]).json()['items']
    request=next(row for row in rows if row['source_id']==award['id'] and row['status']=='pending')
    response=client.post('/api/v1/approvals/requests/'+request['id']+'/decision',headers=data[actor],json=cmd(version=request['version'],action=decision,note='Independently checked eligibility, justification, quantity and comparison'))
    assert response.status_code==expected,response.text
    return response


def test_award_common_approval_creates_reconciled_standard_po_and_complete_procurement_chain(client,closed,db):
    data,auction,parts,now,first,second=closed
    path='/api/v1/auctions/'+auction['id']+'/evaluation'
    comparison=client.get(path,headers=data['buyer']).json()
    assert comparison['leader_bid_id']==second['bid']['id'] and comparison['can_recommend']
    winner=comparison['offers'][0];assert winner['commercial']['delivered_net']=='7190.00'
    assert D(winner['commercial']['gross_total'])==D('8484.20') and winner['commercial']['lots'][0]['lines'][0]['unit_price']=='590'
    assert client.get(path,headers=data['vendor']).status_code==403
    award=recommend(client,data,auction,second['bid']['id']);assert award['purchase_order_id'] is None
    assert not db.scalar(select(pm.Document.id).where(pm.Document.company_id==data['company'],pm.Document.kind=='po'))
    review(client,data,award,actor='buyer',expected=403)
    reviewed=review(client,data,award);assert reviewed.json()['status']=='approved'
    awarded=client.get(path,headers=data['buyer']).json()['awards'][0];po_id=awarded['purchase_order_id']
    assert po_id and awarded['status']=='approved'
    po=client.get('/api/v1/srm/documents/pos/'+po_id,headers=data['buyer'])
    if po.status_code==404:po=client.get('/api/v1/srm/documents/purchase-orders/'+po_id,headers=data['buyer'])
    assert po.status_code==200,po.text
    po=po.json();assert po['status']=='draft' and D(po['total_amount'])==D('8484.20')
    assert po['data']['bid_id']==second['bid']['id'] and po['lines'][0]['quantity']=='12.000000' and D(po['lines'][0]['unit_price'])==590
    # Another command through the ordinary create route cannot duplicate this PO.
    repeat=send(client,data,'srm/purchase-orders',award_id=po['parent_id']);assert repeat['id']==po_id
    assert db.scalar(select(func.count()).select_from(pm.Document).where(pm.Document.kind=='po',pm.Document.company_id==data['company']))==1
    # No bypass: the auction PO is released only after the supplier's signed acceptance in BIDNET.
    blocked=client.post('/api/v1/srm/documents/'+po_id+'/submit',headers=data['buyer'],json=cmd(version=po['version']))
    assert blocked.status_code==409 and blocked.json()['error']['code']=='po_contract_unsigned'
    from app.bidnet import models as bm
    contract=db.scalar(select(bm.Contract).where(bm.Contract.award_id==uuid.UUID(award['id'])));assert contract and contract.status=='draft'
    contract.status='accepted';db.commit()  # signing itself is covered by the BIDNET tests
    po=approve(client,data,action(client,data,po,'submit'))
    po=send(client,data,'supplier/documents/'+po_id+'/acknowledge','vendor2',version=po['version'],decision='accept',promised_delivery_on=data['delivery'])
    # Existing receiving helper uses vendor; supplier2 is the awarded supplier.
    original=data['vendor'];original_supplier=data['supplier_id'];data['vendor']=data['vendor2'];data['supplier_id']=data['supplier2_id']
    try:
        grn,receipt,advice=receive(client,data,po);inspect(client,data,receipt)
        bill=invoice(client,data,po,price=590,total='8386.20')  # helper freight=12; mismatch should hold
        assert action(client,data,bill,'match','finance')['status']=='held'
        # Correct invoice preserves the standard zero-tolerance three-way match.
        bill=send(client,data,'supplier/invoices','vendor',purchase_order_id=po_id,supplier_invoice_number='AUCTION-INVOICE',invoice_date=data['today'],
            declared_total='8484.20',freight=110,charges_tax_rate=18,lines=[{'po_line_id':po['lines'][0]['id'],'quantity':12,'unit_price':590,'tax_rate':18}])
        bill=action(client,data,bill,'match','finance');assert bill['status']=='matched'
        bill=approve(client,data,action(client,data,bill,'submit-invoice','finance'),'finance')
        payment=send(client,data,'srm/payments','owner',invoice_id=bill['id'],amount='8484.20',paid_on=data['today'],evidence_reference='AUCTION-BANK-1',note='Verified settlement evidence')
        assert approve(client,data,payment,'finance')['status']=='posted'
    finally:data['vendor']=original;data['supplier_id']=original_supplier
    assert bid(client,data,parts[0],get(client,data,parts[0]),'7000')[0]['code']=='auction_not_live'
    with pytest.raises(DBAPIError),db.begin_nested():db.execute(text("UPDATE sourcing_auction_evaluations SET snapshot='{}' WHERE auction_id=:id"),{'id':auction['id']})


def test_nonleading_justification_and_rejected_award_create_no_po(client,closed,db):
    data,auction,parts,now,first,second=closed
    award=recommend(client,data,auction,first['bid']['id']);assert award['evaluation']['leader_bid_id']==second['bid']['id']
    review(client,data,award,'reject')
    assert not db.scalar(select(pm.Document.id).where(pm.Document.company_id==data['company'],pm.Document.kind=='po'))
    current=client.get('/api/v1/auctions/'+auction['id'],headers=data['buyer']).json()
    again=recommend(client,data,current,second['bid']['id']);assert again['id']!=award['id']
    review(client,data,again)


def test_breakdown_rejections_are_durable_and_do_not_change_ranks(client,commercial_room):
    data,auction,parts,now=commercial_room;state=get(client,data,parts[0])
    rejected,payload=bid(client,data,parts[0],state,'9900');assert rejected['code']=='auction_breakdown_coverage'
    replay=client.post('/api/v1/supplier/auctions/'+parts[0]['id']+'/bids',headers=data['vendor'],json=payload);assert replay.json()==rejected
    source=auction['config']['lines'][0]
    invalid,_=bid(client,data,parts[0],state,'9900',breakdown=[{'lot':0,'items':[{'source_line_id':source['id'],'unit_price':'600'}]}]);assert invalid['code']=='auction_lot_reconciliation'
    assert not get(client,data,parts[0])['history']


def test_multiple_lot_charge_rounding_reconciles_to_document_tax():
    from types import SimpleNamespace
    from app.auctions import commercial,schemas as s
    ids=[str(uuid.uuid4()),str(uuid.uuid4())]
    item=SimpleNamespace(config={'evaluation_policy':commercial.POLICY,'award_rules':{'charges_tax_rate':'18'},
        'lots':[{'name':'Lot '+str(i),'source_line_ids':[ident]} for i,ident in enumerate(ids)],
        'lines':[{'id':ident,'quantity':'1','tax_rate':'18'} for ident in ids],'required_on':'2026-12-10','payment_term_id':str(uuid.uuid4()),'payment_term_days':7})
    payload=s.BidInput(**cmd(revision=1,sequence=1,prices=[{'lot':i,'amount':'10.03'} for i in range(2)],
        breakdown=[{'lot':i,'freight':'.03','items':[{'source_line_id':ident,'unit_price':'10'}]} for i,ident in enumerate(ids)]))
    result=commercial.breakdown(item,payload)
    assert D(result['charges_tax'])==D('.01') and sum(D(lot['charges_tax']) for lot in result['lots'])==D('.01')
    assert sum(D(lot['gross_total']) for lot in result['lots'])==D(result['gross_total'])


def test_award_duplicate_recommendation_and_cross_company_access_are_blocked(client,closed):
    data,auction,parts,now,first,second=closed
    award=recommend(client,data,auction,second['bid']['id'])
    recommend(client,data,auction,second['bid']['id'],expected=409)
    assert client.get('/api/v1/auctions/'+auction['id']+'/evaluation',headers=data['other']).status_code==404
    assert client.get('/api/v1/auctions/'+auction['id']+'/evaluation',headers=data['vendor2']).status_code==403
    result=client.get('/api/v1/auctions/'+auction['id']+'/evaluation',headers=data['buyer']).json()
    assert len(result['awards'])==1 and result['awards'][0]['id']==award['id']


def test_award_rechecks_blocked_supplier_and_quantity_commitment(client,closed,db):
    data,auction,parts,now,first,second=closed
    award=recommend(client,data,auction,second['bid']['id'])
    supplier=db.get(master.Supplier,uuid.UUID(data['supplier2_id']));supplier.status='blocked';db.commit()
    review(client,data,award,expected=409)
    supplier.status='approved';db.commit()
    source=db.get(pm.Line,uuid.UUID(auction['config']['lines'][0]['id']))
    prline=db.get(pm.Line,source.source_line_id)
    from app.procurement import common as p
    fake=p.new(db,data['accounts']['buyer'],'po',type('Evidence',(),{'note':'Concurrent prior commitment'})(),warehouse_id=uuid.UUID(auction['config']['warehouse_id']))
    row=p.line(db,data['accounts']['buyer'],fake,data['product'],data['uom'],D(1),D(1));row.data={**row.data,'auction_pr_line_id':str(prline.id)};db.commit()
    review(client,data,award,expected=409)


def test_legacy_bids_cannot_be_retroactively_evaluated(client,room):
    data,auction,parts,now=room
    bid(client,data,parts[0],get(client,data,parts[0]))
    bid(client,data,parts[1],get(client,data,parts[1],'vendor2'),actor='vendor2')
    now['at']=datetime.fromisoformat(get(client,data,parts[0])['closes_at']);get(client,data,parts[0])
    view=client.get('/api/v1/auctions/'+auction['id']+'/evaluation',headers=data['buyer']).json()
    assert not view['can_recommend'] and 'publication' in view['issue']


@pytest.mark.parametrize('concurrent_round',['commercial','commercial_group'],indirect=True)
@pytest.mark.parametrize('same_command',[True,False])
def test_real_concurrent_award_retries_create_one_po_and_direct_pr_trace(engine,concurrent_round,monkeypatch,same_command):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from sqlalchemy.orm import Session
    from app.db.models import User,Role
    from app.auctions import live,awards,schemas as s
    from app.sales import common as c
    from app.approvals import service as approval,models as am,schemas as aps
    ids=concurrent_round;monkeypatch.setattr(live,'clock',lambda db:ids['opens'])
    with Session(engine,expire_on_commit=False) as db:
        auction=db.get(m.Auction,ids['auction']);line=auction.config['lines'][0];bids=[];expected_gross=None
        for index in range(2):
            user=db.get(User,ids['users'][index]);state=live.get_room(db,user,ids['participants'][index])
            items=[{'source_line_id':entry['id'],'unit_price':str((600 if n==0 else 300)-index*10)} for n,entry in enumerate(auction.config['lines'])]
            total=sum(D(entry['quantity'])*D(value['unit_price']) for entry,value in zip(auction.config['lines'],items))
            result=live.submit(db,user,ids['participants'][index],s.BidInput(**cmd(revision=1,sequence=state['sequence'],prices=[{'lot':0,'amount':format(total,'.2f')}],
                breakdown=[{'lot':0,'items':items}])),'award-race')
            assert result['accepted'],result;bids.append(result['bid']['id']);expected_gross=D(result['bid']['breakdown']['gross_total'])
        monkeypatch.setattr(live,'clock',lambda db:datetime.fromisoformat(auction.config['closes_at']))
        owner=db.get(User,ids['actor']);state=live.get_room(db,owner,auction.id,True);db.refresh(auction)
        choice=s.AwardInput(**cmd(version=auction.version,bid_id=bids[-1],justification='Best qualified full basket'))
        result=c.command(db,owner,'award-race','auctions.race.awards',choice,lambda:awards.recommend(db,auction,choice,owner))
        award_id=uuid.UUID(result['id'])
        reviewer=User(company_id=ids['company'],email=str(uuid.uuid4())+'@award-race.example.com',full_name='Independent award reviewer',password_hash='unused',
            roles=[db.scalar(select(Role).where(Role.code=='auction_approver',Role.company_id.is_(None)))])
        db.add(reviewer);db.flush();reviewer_id=reviewer.id
        request=db.scalar(select(am.Request).where(am.Request.source=='auction_award',am.Request.source_id==award_id));request_id=request.id
        decision=aps.Decision(**cmd(version=request.version,action='approve',note='Independent awarded cost and source verification'))
        db.commit()
    barrier=Barrier(2)
    def run(index):
        from fastapi import HTTPException
        with Session(engine) as db:
            user=db.get(User,reviewer_id);barrier.wait(timeout=10)
            choice=decision if same_command else decision.model_copy(update={'command_id':uuid.uuid4()})
            try:return c.command(db,user,'award-race','approvals.'+str(request_id),choice,lambda:approval.decide(db,db.get(am.Request,request_id),choice,user))
            except HTTPException as error:return {'error':error.status_code}
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,range(2)))
    if same_command:assert results[0]==results[1] and results[0]['status']=='approved'
    else:assert sum(result.get('status')=='approved' for result in results)==1 and sum(result.get('error')==409 for result in results)==1
    with Session(engine) as db:
        award=db.get(m.Award,award_id);po=db.get(pm.Document,award.purchase_order_id)
        assert db.scalar(select(func.count()).select_from(pm.Document).where(pm.Document.company_id==ids['company'],pm.Document.kind=='po'))==1
        assert po.data['auction_id']==str(ids['auction']) and D(po.total_amount)==expected_gross
        from app.procurement.sourcing import po_ancestry
        line=db.scalar(select(pm.Line).where(pm.Line.document_id==po.id));ancestor=po_ancestry(db,line)
        assert ancestor.document_id==db.get(m.Auction,ids['auction']).requisition_id and line.base_quantity==ancestor.base_quantity
