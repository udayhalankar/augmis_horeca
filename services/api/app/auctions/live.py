"""Database-clock auction state, serialized bids and immutable acknowledgements."""
import re
import uuid
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_FLOOR
from types import SimpleNamespace
from sqlalchemy import select, func
from app.core.security import fail
from app.db.models import Company, User
from app.masters.service import audit
from app.migration.service import guard, opening_in_progress
from app.sales import common as c
from . import models as m, participants as p, service as v

POLICIES={'bid_coverage':'all_lots','reduction_basis':'own_previous_lot_bid','interruption_policy':'pause_remaining_time'}
BUYER_EXTENSION_SECONDS,BUYER_EXTENSIONS=120,10


def clock(db):return db.scalar(select(func.clock_timestamp()))


def supported(item):return all(item.config.get(k)==value for k,value in POLICIES.items())


def log(db,item,action,note='',actor=None):
    v.event(db,item,actor,action,note)


def broadcast(db,item,key,message):
    from app.work.service import notice
    notice(db,item.company_id,db.get(User,item.owner_id),f'auction-live:{item.id}:{item.revision}:{key}',f'{item.code}: auction update',message,path='/auctions',permission='auctions.view')
    for participant in db.scalars(select(m.Participant).where(m.Participant.auction_id==item.id,m.Participant.revision==item.revision,m.Participant.participation=='confirmed')):
        if p.contact_valid(db,participant):
            p.send(db,participant,item,'live:'+key,'Auction update',message)


def eligible(db,item):
    result={}
    for participant in db.scalars(select(m.Participant).where(m.Participant.auction_id==item.id,m.Participant.revision==item.revision,
        m.Participant.company_id==item.company_id,m.Participant.qualification=='qualified',m.Participant.participation=='confirmed')):
        if not p.eligibility(db,participant,item):result.setdefault(participant.supplier_id,[]).append(participant)
    return result


def bids(db,item):
    return list(db.scalars(select(m.Bid).where(m.Bid.auction_id==item.id,m.Bid.revision==item.revision,m.Bid.company_id==item.company_id).order_by(m.Bid.sequence)))


def standings(db,item,valid=None):
    latest={}
    for bid in bids(db,item):latest[bid.supplier_id]=bid
    allowed=eligible(db,item) if valid is None else valid
    ranked=sorted((bid for supplier,bid in latest.items() if supplier in allowed),key=lambda bid:(bid.total,bid.sequence))
    return latest,{bid.supplier_id:index+1 for index,bid in enumerate(ranked)}


def ensure(db,item):
    row=db.scalar(select(m.Round).where(m.Round.auction_id==item.id,m.Round.revision==item.revision).execution_options(populate_existing=True))
    if row or item.status not in ('scheduled','live','closed','cancelled'):return row
    phase='waiting' if supported(item) else 'blocked'
    if item.status in ('closed','cancelled'):phase=item.status
    row=m.Round(company_id=item.company_id,auction_id=item.id,revision=item.revision,phase=phase,
        closes_at=datetime.fromisoformat(item.config['closes_at']),outcome='' if supported(item) else 'rules_revision_required')
    db.add(row);db.flush();return row


def finish(db,item,row,at,outcome,actor=None,note=''):
    row.phase='closed';row.outcome=outcome;row.closed_at=at;row.sequence+=1
    item.status='closed';item.version+=1
    log(db,item,'bidding_closed',outcome+(': '+note if note else ''),actor)
    broadcast(db,item,f'closed:{row.sequence}','Bidding has closed. '+('Minimum eligible bidding participation was not met; no award is implied.' if outcome!='completed' else 'Offers will proceed to buyer evaluation; rank is not an award.'))
    db.flush()


def pause(db,item,row,at,outcome,actor=None,note=''):
    row.phase='paused';row.paused_at=at;row.remaining_seconds=Decimal(str(max(0,(row.closes_at-at).total_seconds())))
    row.outcome=outcome;row.sequence+=1
    log(db,item,'bidding_paused',outcome+(': '+note if note else ''),actor)
    broadcast(db,item,f'paused:{row.sequence}','Bidding is paused. Accepted bids are retained; remaining time is frozen. Refresh the bidding room for the resumed deadline.')
    db.flush()


def advance(db,item):
    row=ensure(db,item)
    if not row or row.phase in ('closed','cancelled','blocked','paused'):return row
    at=clock(db)
    if item.status=='cancelled':row.phase='cancelled';row.closed_at=at;row.sequence+=1;return row
    if item.status not in ('scheduled','live'):return row
    if at<datetime.fromisoformat(item.config['opens_at']):return row
    valid=eligible(db,item)
    if row.phase=='waiting':
        if len(valid)<item.config['minimum_suppliers']:
            finish(db,item,row,at,'insufficient_participation');return row
        row.phase='live';row.sequence+=1;item.status='live';item.version+=1
        log(db,item,'bidding_opened','Minimum distinct qualified suppliers verified at opening.')
    at=clock(db)
    if at>=row.closes_at:
        latest,_=standings(db,item,valid)
        count=len(set(latest)&set(valid))
        finish(db,item,row,at,'completed' if count>=item.config['minimum_suppliers'] else 'insufficient_bids')
    elif len(valid)<item.config['minimum_suppliers']:
        pause(db,item,row,at,'insufficient_eligibility')
    db.flush();return row


def access(db,ident,user):
    participant,item=p.portal_access(db,ident,user)
    if participant.revision!=item.revision or participant.participation=='revoked':fail(404,'auction_room_unavailable','This bidding room is unavailable.')
    return participant,item


def state(db,item,row):
    return c.encode({'auction_id':item.id,'revision':item.revision,'phase':row.phase if row else item.status,
        'sequence':row.sequence if row else 0,'server_at':clock(db),'opens_at':item.config['opens_at'],
        'closes_at':row.closes_at if row else item.config['closes_at'],'timezone':item.config['timezone'],
        'extensions':row.extensions if row else 0,'maximum_extensions':item.config['maximum_extensions'],
        'outcome':row.outcome if row else '', 'closed_at':row.closed_at if row else None,
        'remaining_seconds':str(row.remaining_seconds) if row and row.phase=='paused' else None,
        'rules_supported':supported(item),'minimum_suppliers':item.config['minimum_suppliers'],'visibility':item.config.get('visibility','rank_only')})


def step_below(item,amount):
    reduction=Decimal(item.config['minimum_reduction'])
    return (amount-reduction if item.config['reduction_type']=='amount' else amount*(1-reduction/100)).quantize(Decimal('.01'),rounding=ROUND_FLOOR)


def ladder(item):return (item.config.get('auto_sourcing') or {}).get('reduction_basis')=='market_lowest_lot_bid'


def market_view(item,latest,valid,own,rank):
    """What a bidder may see besides their own bid: the current lowest total (never who placed it or how many bid),
    and the most they may bid next to keep their own reduction rule and to take rank 1."""
    if item.config.get('visibility')!='best_price_and_rank':return None
    totals=[bid.total for supplier,bid in latest.items() if supplier in valid]
    best=min(totals) if totals else None
    lots=item.config['lots']
    prior={price['lot']:Decimal(price['amount']) for price in own.prices} if own else {i:Decimal(lot['starting_price']) for i,lot in enumerate(lots)}
    lot_max=[{'lot':i,'amount':step_below(item,prior[i])} for i in range(len(lots))]
    most=sum((x['amount'] for x in lot_max),Decimal(0))
    leading=bool(own and rank==1)
    if ladder(item):target,message=None,''
    elif best is None:target,message=most,f'No bids yet. Your opening bid can be up to INR {most:,.2f}.'
    elif leading:target,message=most,f'You hold rank 1. To improve further, bid INR {most:,.2f} or less.'
    else:
        beat=min(most,step_below(item,best))
        target,message=beat,f'To take rank 1, bid INR {beat:,.2f} or less.'
    return c.encode({'best_total':best,'rank':rank,'leading':leading,'lot_max':lot_max,'max_total':most,'suggested_total':target,'suggestion':message})


def rules_locked(db,item):
    """The published rules every bidder accepted, frozen with this revision."""
    cfg=item.config
    return c.encode({'revision':item.revision,'terms_digest':p.terms_digest(item),'visibility':cfg.get('visibility','rank_only'),
        'reduction_type':cfg['reduction_type'],'minimum_reduction':cfg['minimum_reduction'],'minimum_suppliers':cfg['minimum_suppliers'],
        'extension_window_seconds':cfg['extension_window_seconds'],'extension_duration_seconds':cfg['extension_duration_seconds'],
        'maximum_extensions':cfg['maximum_extensions'],'tie_break':cfg.get('tie_break'),'payment_term':cfg.get('payment_term'),
        'payment_term_days':cfg.get('payment_term_days'),'required_on':cfg.get('required_on'),'commercial_terms':cfg.get('commercial_terms',''),
        'contract_type':cfg.get('contract_type','contract'),'delivery_terms':cfg.get('delivery_terms','FOR destination'),'warranty':cfg.get('warranty',''),
        'scope':cfg.get('scope',''),'conditions':cfg.get('conditions',''),'effective_on':cfg.get('effective_on'),
        'bid_commitment':cfg.get('bid_commitment',''),'bidnet':bidnet_rules(db,item)})


def bidnet_rules(db,item):
    from app.bidnet import rules,commitment
    values=rules.for_auction(db,item)
    return {'bid_validity_days':values['bid_validity_days'],'respond_days':values['respond_days'],'deposit':commitment.deposit_terms(db,item)}


def bid_output(bid,rank=None):
    return c.encode({'id':bid.id,'sequence':bid.sequence,'accepted_at':bid.accepted_at,'prices':bid.prices,'total':bid.total,'rank':rank,'breakdown':bid.breakdown})


def supplier_room(db,participant,item,row):
    valid=eligible(db,item) if item.status in ('scheduled','live') else historical_eligible(db,item)
    latest,ranks=standings(db,item,valid)
    own=latest.get(participant.supplier_id)
    reasons=p.eligibility(db,participant,item)
    result=state(db,item,row)
    result.update(code=item.code,title=item.title,bid_coverage=item.config.get('bid_coverage'),reduction_basis=item.config.get('reduction_basis'),
        interruption_policy=item.config.get('interruption_policy'),currency=item.config['currency'],
        can_bid=bool(row and row.phase=='live' and not reasons),eligibility_reasons=reasons,
        own_bid=bid_output(own,ranks.get(participant.supplier_id)) if own else None,
        lots=[{'lot':index,'name':lot['name'],'starting_price':lot['starting_price'],'lines':[line for line in item.config['lines'] if line['id'] in lot['source_line_ids']]} for index,lot in enumerate(item.config['lots'])],
        evaluation_policy=item.config.get('evaluation_policy'),award_rules=item.config.get('award_rules'),
        reduction_type=item.config['reduction_type'],minimum_reduction=item.config['minimum_reduction'],
        history=[bid_output(bid) for bid in bids(db,item) if bid.supplier_id==participant.supplier_id],
        market=market_view(item,latest,valid,own,ranks.get(participant.supplier_id)),rules=rules_locked(db,item))
    # Never include competitor offers, identifiers, names or activity counts. With best-price visibility only the
    # current lowest total is shown, never who placed it.
    return result


def historical_eligible(db,item):
    # Eligibility uses the active status solely as a qualification gate. Do not
    # mutate the frozen auction or pretend that the closed room is open.
    proxy=SimpleNamespace(**{k:getattr(item,k) for k in ('id','company_id','revision','title','config')},status='live')
    return eligible(db,proxy)


def buyer_room(db,item,row):
    valid=eligible(db,item) if item.status in ('scheduled','live') else historical_eligible(db,item)
    latest,ranks=standings(db,item,valid);result=state(db,item,row)
    from app.masters.models import Supplier
    history=bids(db,item)
    participants=list(db.scalars(select(m.Participant).where(m.Participant.auction_id==item.id,m.Participant.revision==item.revision)))
    result.update(code=item.code,title=item.title,eligible_suppliers=len(valid),bidding_suppliers=len(set(latest)&set(valid)),
        participants=[{'supplier':db.get(Supplier,part.supplier_id).name,'contact':db.get(User,part.contact_id).full_name,
            'qualification':part.qualification,'participation':part.participation,'eligible':part.supplier_id in valid} for part in participants],
        offers=[{'supplier':db.get(Supplier,bid.supplier_id).name,'eligible':bid.supplier_id in valid,**bid_output(bid,ranks.get(bid.supplier_id))} for bid in sorted(latest.values(),key=lambda b:(b.total,b.sequence))],
        history=[{'supplier':db.get(Supplier,bid.supplier_id).name,**bid_output(bid)} for bid in history],
        price_movements=[{'sequence':bid.sequence,'at':bid.accepted_at,'total':str(bid.total),
            'reduction_from_start':str(sum(Decimal(lot['starting_price']) for lot in item.config['lots'])-bid.total)} for bid in history],
        buyer_extensions=buyer_extensions(db,item),maximum_buyer_extensions=BUYER_EXTENSIONS,rules=rules_locked(db,item),
        history_events=[c.encode({'action':e.action,'note':e.note,'at':e.created_at}) for e in db.scalars(select(m.Event).where(m.Event.auction_id==item.id,m.Event.revision==item.revision,m.Event.action.like('bidding_%')).order_by(m.Event.created_at,m.Event.id))])
    return result


def buyer_extensions(db,item):
    return db.scalar(select(func.count()).select_from(m.Event).where(m.Event.auction_id==item.id,m.Event.revision==item.revision,
        m.Event.action=='bidding_extended_by_buyer')) or 0


def get_room(db,user,ident,internal=False):
    c.lock(db,user)
    if internal:
        item=v.own(db,ident,user);db.refresh(item)
    else:participant,item=access(db,ident,user)
    row=advance(db,item)
    result=buyer_room(db,item,row) if internal else supplier_room(db,participant,item,row)
    db.commit();return result


def submit(db,user,ident,data,request_id):
    c.lock(db,user)
    participant,item=access(db,ident,user)
    fingerprint=c.digest({'participant':str(ident),'body':data.model_dump(mode='json')})
    receipt=db.scalar(select(m.Attempt).where(m.Attempt.company_id==user.company_id,m.Attempt.actor_id==user.id,m.Attempt.command_id==data.command_id))
    if receipt:
        legacy=data.model_dump(mode='json');legacy.pop('breakdown',None)
        compatible=not data.breakdown and receipt.fingerprint==c.digest({'participant':str(ident),'body':legacy})
        if receipt.fingerprint!=fingerprint and not compatible:
            return {'accepted':False,'code':'command_conflict','message':'This submission ID already belongs to different bid data. Refresh and use a new submission.','server_at':clock(db).isoformat()}
        return receipt.acknowledgement
    guard(db,user,'auctions.bid')
    row=advance(db,item)
    at=clock(db)
    def reject(code,message):
        return complete({'accepted':False,'code':code,'message':message,'server_at':clock(db),'sequence':row.sequence if row else 0})
    def complete(ack):
        ack=c.encode({**ack,'command_id':data.command_id,'auction_id':item.id,'revision':item.revision})
        db.add(m.Attempt(company_id=user.company_id,auction_id=item.id,participant_id=participant.id,actor_id=user.id,command_id=data.command_id,fingerprint=fingerprint,acknowledgement=ack))
        audit(db,user,request_id,'auction.bid.accepted' if ack['accepted'] else 'auction.bid.rejected','auction',item.id,after={'command_id':str(data.command_id),'accepted':ack['accepted'],'code':ack['code']})
        db.commit();return ack
    if not row or row.phase!='live':return reject('auction_not_live','Bidding is not open. Refresh the room for the current server status.')
    if data.revision!=item.revision:return reject('revision_changed','This bid is for a different approved revision.')
    reasons=p.eligibility(db,participant,item)
    if reasons:return reject('supplier_ineligible',' '.join(reasons))
    if data.sequence!=row.sequence:return reject('stale_room','The auction changed since your last refresh. Refresh the room and review your bid before submitting again.')
    lots=item.config['lots'];indices=[price.lot for price in data.prices]
    if sorted(indices)!=list(range(len(lots))):return reject('lot_coverage','Submit exactly one net delivered INR total for every published lot.')
    if any(not re.fullmatch(r'(?:0|[1-9][0-9]{0,15})(?:\.[0-9]{1,2})?',price.amount) or Decimal(price.amount)<=0 for price in data.prices):
        return reject('price_precision','Use positive INR amounts with at most two decimal places; do not use rounding, separators or scientific notation.')
    latest,_=standings(db,item)
    previous=latest.get(participant.supplier_id)
    prior={price['lot']:Decimal(price['amount']) for price in previous.prices} if previous else {i:Decimal(lot['starting_price']) for i,lot in enumerate(lots)}
    reduction=Decimal(item.config['minimum_reduction'])
    for price in data.prices:
        basis=prior[price.lot]
        maximum=(basis-reduction if item.config['reduction_type']=='amount' else basis*(1-reduction/100)).quantize(Decimal('.01'),rounding=ROUND_FLOOR)
        if Decimal(price.amount)>maximum:return reject('minimum_reduction','Each lot must improve on your own previous lot bid (or its starting price) by the published minimum reduction.')
    auto=item.config.get('auto_sourcing') or {}
    if auto.get('reduction_basis')=='market_lowest_lot_bid':
        # Auto-sourced auctions only: each bid must undercut the current lowest bid of any
        # supplier by the published step, and never fall below the published floor.
        from app.auto_sourcing.service import ladder_limits
        market={}
        for other in latest.values():
            for price in other.prices:market[price['lot']]=min(market.get(price['lot'],Decimal(price['amount'])),Decimal(price['amount']))
        for price in data.prices:
            ceiling,floor=ladder_limits(Decimal(lots[price.lot]['starting_price']),market.get(price.lot),auto['step_percent'],auto['floor_percent'])
            if Decimal(price.amount)<floor:return reject('floor_price',f'Bids below INR {floor} are not accepted for lot {price.lot+1}.')
            if Decimal(price.amount)>ceiling:return reject('ladder_step',f'Bid INR {ceiling} or less for lot {price.lot+1}: one step below the current lowest bid.')
    from .commercial import breakdown
    from fastapi import HTTPException
    try:commercial=breakdown(item,data)
    except HTTPException as error:
        return reject(error.detail['code'],error.detail['message'])
    # Time is read AFTER lock acquisition and all eligibility/price validation.
    at=clock(db)
    if at>=row.closes_at:
        advance(db,item);return reject('auction_closed','The server deadline passed before this bid could be accepted.')
    row.sequence+=1
    prices=[{'lot':price.lot,'amount':format(Decimal(price.amount),'.2f')} for price in sorted(data.prices,key=lambda value:value.lot)]
    bid=m.Bid(company_id=user.company_id,auction_id=item.id,revision=item.revision,sequence=row.sequence,participant_id=participant.id,
        supplier_id=participant.supplier_id,actor_id=user.id,accepted_at=at,prices=prices,total=sum(Decimal(price['amount']) for price in prices),breakdown=commercial)
    db.add(bid);db.flush()
    if row.extensions<item.config['maximum_extensions'] and (row.closes_at-at).total_seconds()<=item.config['extension_window_seconds']:
        row.closes_at+=timedelta(seconds=item.config['extension_duration_seconds']);row.extensions+=1
        log(db,item,'bidding_extended',f'Extension {row.extensions}; effective close {row.closes_at.isoformat()}',user)
    log(db,item,'bidding_accepted',f'Accepted bid sequence {bid.sequence}',user)
    _,ranks=standings(db,item)
    return complete({'accepted':True,'code':'bid_accepted','message':'Bid accepted by the server.','server_at':at,'accepted_at':at,
        'bid':bid_output(bid,ranks.get(participant.supplier_id)),'sequence':row.sequence,'closes_at':row.closes_at,'extensions':row.extensions})


def cancel(db,item,row,user,note):
    if not row or row.phase in ('closed','cancelled'):fail(409,'auction_control_state','This round is already closed or cancelled.')
    row.phase='cancelled';row.outcome='buyer_cancelled';row.closed_at=clock(db);row.sequence+=1
    item.status='cancelled';item.version+=1;log(db,item,'bidding_cancelled',note,user)
    broadcast(db,item,f'cancelled:{row.sequence}','The buyer cancelled this auction. Accepted bids are retained for audit; no award will be made from this cancelled round.')
    db.flush()


def control(db,user,ident,data,request_id):
    def execute():
        actor=db.scalar(select(User).where(User.id==user.id,User.company_id==user.company_id,User.is_active).execution_options(populate_existing=True))
        if not actor or not c.permitted(actor,'auctions.manage'):fail(403,'auction_control_permission','Current auction management authority is required.')
        item=v.own(db,ident,user);db.refresh(item);row=advance(db,item)
        if not row or data.revision!=item.revision or row.sequence!=data.sequence:fail(409,'auction_control_conflict','Refresh the buyer console before changing controls.')
        if not data.note.strip():fail(422,'auction_control_reason','Record the operational reason.')
        at=clock(db)
        if data.action=='pause':
            if row.phase!='live':fail(409,'auction_control_state','Only a live auction can be paused.')
            pause(db,item,row,at,'technical_interruption',user,data.note)
        elif data.action=='resume':
            if row.phase!='paused':fail(409,'auction_control_state','Only a paused auction can resume.')
            if len(eligible(db,item))<item.config['minimum_suppliers']:fail(409,'auction_insufficient','Restore minimum distinct eligible suppliers before resuming, or cancel the round.')
            from zoneinfo import ZoneInfo
            deadline=at+timedelta(seconds=float(row.remaining_seconds))
            latest=deadline+timedelta(seconds=(item.config['maximum_extensions']-row.extensions)*item.config['extension_duration_seconds'])
            if latest.astimezone(ZoneInfo(item.config['timezone'])).date()>datetime.fromisoformat(item.config['required_on']).date():
                fail(409,'auction_delivery_window','The resumed window would exceed the approved delivery date. Cancel and obtain a newly approved sourcing schedule.')
            row.closes_at=deadline;row.phase='live';row.paused_at=None;row.remaining_seconds=None;row.outcome='';row.sequence+=1
            log(db,item,'bidding_resumed',data.note,user)
            broadcast(db,item,f'resumed:{row.sequence}','Bidding resumed with the previously remaining time. Refresh the room to obtain the authoritative new deadline.')
        elif data.action=='extend':
            if row.phase!='live':fail(409,'auction_control_state','Only a live auction can be extended.')
            if buyer_extensions(db,item)>=BUYER_EXTENSIONS:fail(409,'auction_extension_limit',f'The buyer can extend at most {BUYER_EXTENSIONS} times.')
            from zoneinfo import ZoneInfo
            deadline=row.closes_at+timedelta(seconds=BUYER_EXTENSION_SECONDS)
            latest=deadline+timedelta(seconds=(item.config['maximum_extensions']-row.extensions)*item.config['extension_duration_seconds'])
            if latest.astimezone(ZoneInfo(item.config['timezone'])).date()>datetime.fromisoformat(item.config['required_on']).date():
                fail(409,'auction_delivery_window','Extending would let bidding run past the approved delivery date.')
            row.closes_at=deadline
            log(db,item,'bidding_extended_by_buyer',f'+{BUYER_EXTENSION_SECONDS // 60} min; effective close {deadline.isoformat()}: {data.note}',user)
            broadcast(db,item,f'extended:{row.sequence}:{deadline.isoformat()}',f'The buyer extended bidding by {BUYER_EXTENSION_SECONDS // 60} minutes. Reason: {data.note.strip()}')
            db.flush()
        elif data.action=='close':
            if row.phase not in ('live','paused'):fail(409,'auction_control_state','Only a live or paused auction can be closed early.')
            latest,_=standings(db,item,eligible(db,item))
            count=len(set(latest)&set(eligible(db,item)))
            log(db,item,'bidding_closed_early',data.note,user)
            finish(db,item,row,at,'completed' if count>=item.config['minimum_suppliers'] else 'insufficient_bids',user,'Closed early by buyer: '+data.note.strip())
        else:cancel(db,item,row,user,data.note)
        return buyer_room(db,item,row)
    return c.command(db,user,request_id,f'auctions.{ident}.control',data,execute)


def sweep(company_id=None):
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        query=select(m.Auction.company_id).where(m.Auction.status.in_(['scheduled','live']))
        if company_id:query=query.where(m.Auction.company_id==company_id)
        companies=list(db.scalars(query.distinct()))
    for company in companies:
        with SessionLocal() as db:
            # One worker per company; skip a company currently handling a bid.
            if not db.scalar(select(Company.id).where(Company.id==company,Company.is_active).with_for_update(skip_locked=True)):continue
            if opening_in_progress(db,company):continue
            for item in db.scalars(select(m.Auction).where(m.Auction.company_id==company,m.Auction.status.in_(['scheduled','live']))):advance(db,item)
            db.commit()
