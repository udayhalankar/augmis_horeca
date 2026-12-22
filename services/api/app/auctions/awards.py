"""Frozen full-basket comparison and independently approved standard PO creation."""
import uuid
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace
from sqlalchemy import select
from app.core.security import fail
from app.db.models import User
from app.masters import models as master
from app.masters.service import check_version
from app.procurement import models as pm, common as p
from app.sales import common as c
from . import models as m, live, service as v, commercial


def awards(db,item):
    return list(db.scalars(select(m.Award).where(m.Award.company_id==item.company_id,m.Award.auction_id==item.id).order_by(m.Award.created_at,m.Award.id)))


def output(db,row):
    return c.encode({'id':row.id,'auction_id':row.auction_id,'revision':row.revision,'status':row.status,'version':row.version,
        'bid_id':row.bid_id,'supplier_id':row.supplier_id,'justification':row.justification,'created_at':row.created_at,
        'created_by':db.get(User,row.created_by).full_name,'purchase_order_id':row.purchase_order_id,
        'purchase_order_code':db.get(pm.Document,row.purchase_order_id).code if row.purchase_order_id else None,
        'evaluation':db.get(m.Evaluation,row.evaluation_id).snapshot})


def demand(db,item,user,exclude=None):
    """Count all active PO and pending/approved auction allocations, once each."""
    from app.procurement.sourcing import po_ancestry
    pr=p.doc(db,item.requisition_id,user,'requisition')
    if pr.status not in ('approved','sourcing','awarded','ordered'):fail(409,'auction_demand_state','The approved requisition is no longer available.')
    required={line.id:line for line in p.rows(db,pr)};used={key:D(0) for key in required}
    for line in db.scalars(select(pm.Line).join(pm.Document,pm.Document.id==pm.Line.document_id).where(pm.Line.company_id==item.company_id,
        pm.Document.kind=='po',pm.Document.status.notin_(p.VOID))):
        ancestor=po_ancestry(db,line)
        if ancestor and ancestor.id in used:used[ancestor.id]+=line.base_quantity
    for award in db.scalars(select(m.Award).join(m.Auction,m.Auction.id==m.Award.auction_id).where(m.Award.company_id==item.company_id,
        m.Auction.requisition_id==item.requisition_id,m.Award.status.in_(('pending_approval','approved')),m.Award.purchase_order_id.is_(None))):
        if award.id!=exclude:
            for line in item.config['lines']:
                src=p.own(db,pm.Line,uuid.UUID(line['id']),user);ident=src.source_line_id if item.config['source_kind']=='rfq' else src.id
                if ident in used:used[ident]+=D(line['base_quantity'])
    for frozen in item.config['lines']:
        src=p.own(db,pm.Line,uuid.UUID(frozen['id']),user);ident=src.source_line_id if item.config['source_kind']=='rfq' else src.id
        allowed=required.get(ident)
        if not allowed or src.product_id!=uuid.UUID(frozen['product_id']) or src.quantity!=D(frozen['quantity']) or src.factor!=D(frozen['factor']) or str(src.uom_id)!=frozen['uom_id']:
            fail(409,'auction_source_changed','Source item quantities or UOM changed after publication.')
        if D(frozen['base_quantity'])>allowed.base_quantity-used[ident]:fail(409,'auction_quantity_committed','Existing commitments already consume the authorized requisition quantity.')
    warehouse=p.own(db,master.Warehouse,uuid.UUID(item.config['warehouse_id']),user)
    if not warehouse.is_active:fail(409,'auction_warehouse','The receiving warehouse is inactive.')
    term=p.own(db,master.PaymentTerm,uuid.UUID(item.config['payment_term_id']),user)
    if not term.is_active or term.days!=item.config['payment_term_days'] or term.version!=item.config['payment_term_version']:
        fail(409,'auction_terms_changed','Published payment terms changed; resolve sourcing before awarding.')


def comparison(db,item,user):
    row=live.advance(db,item)
    result={'auction_id':str(item.id),'revision':item.revision,'awards':[output(db,a) for a in awards(db,item)],'offers':[],
        'can_recommend':False,'issue':'','published_rules':item.config.get('award_rules'),'basis':item.config['price_basis']}
    if not row or row.phase!='closed' or row.outcome!='completed':result['issue']='A normally completed bidding round is required before evaluation.';return result
    if not commercial.supported(item):result['issue']='This publication lacks the pre-bid evaluation and item-breakdown policy. Start a controlled approved revision; existing bids cannot be assigned new award terms.';return result
    latest,ranks=live.standings(db,item,live.historical_eligible(db,item))
    for bid in sorted(latest.values(),key=lambda b:(b.total,b.sequence)):
        supplier=db.get(master.Supplier,bid.supplier_id)
        result['offers'].append({'bid_id':str(bid.id),'supplier_id':str(bid.supplier_id),'supplier':supplier.name,'sequence':bid.sequence,
            'rank':ranks.get(bid.supplier_id),'eligible':bid.supplier_id in ranks,'accepted_at':bid.accepted_at.isoformat(),'net_total':str(bid.total),'commercial':bid.breakdown})
    result['leader_bid_id']=next((r['bid_id'] for r in result['offers'] if r['rank']==1),None)
    if len(ranks)<item.config['minimum_suppliers']:result['issue']='Current eligible bidding suppliers are below the published minimum; no award may proceed.'
    elif any(not a['commercial'] for a in result['offers'] if a['eligible']):result['issue']='Accepted item-price evidence is incomplete.'
    elif any(a.status in ('pending_approval','approved') and a.revision==item.revision for a in awards(db,item)):result['issue']='An award for this revision is already pending or approved.'
    else:result['can_recommend']=c.permitted(user,'auctions.award')
    return c.encode(result)


def recommend(db,item,data,user):
    check_version(item,data.version)
    view=comparison(db,item,user)
    if not view['can_recommend']:fail(409,'auction_award_unavailable',view['issue'] or 'Award recommendation authority is required.')
    selected=next((r for r in view['offers'] if r['bid_id']==str(data.bid_id) and r['eligible']),None)
    if not selected:fail(422,'auction_award_bid','Select the latest eligible supplier bid from this closed revision.')
    if not data.justification.strip():fail(422,'auction_award_justification','Record the selection justification for independent review.')
    demand(db,item,user)
    evaluation=m.Evaluation(company_id=item.company_id,auction_id=item.id,revision=item.revision,created_by=user.id,
        snapshot=c.encode({'auction_code':item.code,'revision':item.revision,'publication':item.config,'evaluated_at':live.clock(db),
            'offers':view['offers'],'leader_bid_id':view['leader_bid_id'],'selected_bid_id':str(data.bid_id),'justification':data.justification}))
    db.add(evaluation);db.flush()
    award=m.Award(company_id=item.company_id,auction_id=item.id,revision=item.revision,evaluation_id=evaluation.id,bid_id=data.bid_id,
        supplier_id=uuid.UUID(selected['supplier_id']),created_by=user.id,justification=data.justification.strip())
    db.add(award);item.status='evaluation';item.version+=1;v.event(db,item,user,'award_submitted',data.justification);db.flush()
    return output(db,award)


def validate_award(db,row,user):
    item=v.own(db,row.auction_id,user)
    if item.revision!=row.revision or item.status!='evaluation':fail(409,'auction_award_changed','This auction is no longer awaiting this award.')
    bid=p.own(db,m.Bid,row.bid_id,user)
    valid=live.historical_eligible(db,item);latest,ranks=live.standings(db,item,valid)
    if len(ranks)<item.config['minimum_suppliers'] or row.supplier_id not in ranks or latest[row.supplier_id].id!=bid.id:
        fail(409,'auction_award_eligibility','The selected offer or minimum competitive eligibility no longer satisfies the published rules.')
    if not bid.breakdown or not commercial.supported(item):fail(409,'auction_award_policy','Published evaluation and accepted item-price evidence are required.')
    if date.fromisoformat(item.config['required_on'])<p.day(db,user):fail(409,'auction_delivery_elapsed','The published required delivery date has elapsed; do not create an obsolete commitment.')
    demand(db,item,user,row.id)
    return item,bid


def review(db,row,data,user):
    if not db.info.get('approval_execution'):fail(403,'auction_common_approval','Review awards through the common approval inbox.')
    if row.created_by==user.id:fail(403,'auction_award_self','An independent reviewer must approve the award.')
    if row.status!='pending_approval':fail(409,'auction_award_state','The award is no longer pending.')
    item=v.own(db,row.auction_id,user)
    if data.decision=='reject':
        row.status='rejected';row.reviewed_by=user.id;row.version+=1;item.status='closed';item.version+=1
        v.event(db,item,user,'award_rejected',data.note);return
    item,bid=validate_award(db,row,user)
    from app.procurement.purchasing import auction_purchase_order
    po=auction_purchase_order(db,item,row,bid,user)
    row.purchase_order_id=po.id;row.status='approved';row.reviewed_by=user.id;row.version+=1
    item.status='awarded';item.version+=1;v.event(db,item,user,'award_approved',f'{data.note} · {po.code}')
    # The supplier's signed acceptance comes through a BIDNET contract (even for a plain PO), drafted now so it cannot be forgotten.
    from app.bidnet.service import draft_for_award
    draft_for_award(db,row,user)
    for participant in db.scalars(select(m.Participant).where(m.Participant.auction_id==item.id,m.Participant.revision==item.revision,m.Participant.participation!='revoked')):
        selected=participant.supplier_id==row.supplier_id
        live.p.send(db,participant,item,f'live:award:{row.id}', 'Auction outcome',
            'Your supplier was selected following independent award approval. The purchase order will be available through the normal PO process.' if selected else 'This sourcing round has concluded. Your supplier was not selected. No competitor offer information is disclosed.')
    db.flush()
