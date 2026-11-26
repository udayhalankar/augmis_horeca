"""Company-scoped auction analytics and report datasets; never mutate bidding state."""
from collections import Counter,defaultdict
from datetime import datetime
from decimal import Decimal as D,ROUND_HALF_UP
from zoneinfo import ZoneInfo
from sqlalchemy import select
from app.core.security import fail
from app.db.models import User
from app.admin.models import CompanySettings
from app.procurement.models import Document
from app.reporting.catalog import Definition,columns
from app.sales import common as c
from . import models as m,live,participants


def saving(baseline,net):
    if not baseline:return None
    amount=D(baseline['amount']);difference=amount-D(net)
    return {'baseline':str(amount),'net':str(net),'amount':str(difference),'percent':str((difference/amount*100).quantize(D('.01'),rounding=ROUND_HALF_UP)),
        'reference':baseline['reference'],'recorded_on':baseline['recorded_on']}


class Dataset:
    def __init__(self,db,user,starts_on=None,ends_on=None,status='',auction_id=None):
        if starts_on and ends_on and starts_on>ends_on:fail(422,'auction_report_dates','Start date must not follow end date.')
        self.db=db;self.user=user;self.at=live.clock(db)
        self.settings=db.get(CompanySettings,user.company_id);self.zone=self.settings.timezone if self.settings else 'Asia/Kolkata'
        self.starts_on=starts_on;self.ends_on=ends_on
        query=select(m.Auction).where(m.Auction.company_id==user.company_id)
        if auction_id:query=query.where(m.Auction.id==auction_id)
        if status:
            from .service import LIFECYCLE
            if status not in LIFECYCLE:fail(422,'auction_report_status','Choose a known auction status.')
            query=query.where(m.Auction.status==status)
        self.auctions=list(db.scalars(query.order_by(m.Auction.created_at,m.Auction.id).execution_options(populate_existing=True)))
        if auction_id and not self.auctions:fail(404,'auction_report_missing','This auction is unavailable.')
        self.auctions=[a for a in self.auctions if self.in_period(datetime.fromisoformat(a.config['opens_at']))]
        ids=[a.id for a in self.auctions];self.by_id={a.id:a for a in self.auctions}
        self.groups={}
        for name,model in [('parts',m.Participant),('bids',m.Bid),('attempts',m.Attempt),('events',m.Event),('awards',m.Award),('evaluations',m.Evaluation),('rounds',m.Round)]:
            groups=defaultdict(list)
            if ids:
                for row in db.scalars(select(model).where(model.company_id==user.company_id,model.auction_id.in_(ids)).order_by(model.created_at,model.id)):
                    groups[row.auction_id].append(row)
            self.groups[name]=groups
        self.people={r.id:r.full_name for r in db.scalars(select(User).where(User.company_id==user.company_id))} if ids else {}
        self.pos={r.id:r for r in db.scalars(select(Document).where(Document.company_id==user.company_id,Document.kind=='po'))} if ids else {}

    def in_period(self,at):
        day=at.astimezone(ZoneInfo(self.zone)).date()
        return (not self.starts_on or day>=self.starts_on) and (not self.ends_on or day<=self.ends_on)

    def current(self,key,item):return [r for r in self.groups[key][item.id] if r.revision==item.revision]

    def row(self,item):
        cfg=item.config;parts=self.current('parts',item);bids=self.current('bids',item);rounds=self.current('rounds',item)
        row=rounds[0] if rounds else None;phase=row.phase if row else item.status
        stage='other'
        if item.status=='scheduled' and self.at<datetime.fromisoformat(cfg['opens_at']):stage='upcoming'
        elif row and phase=='live' and self.at<row.closes_at:stage='live'
        elif row and phase=='paused':stage='paused'
        elif item.status in ('closed','evaluation','awarded') or row and phase=='closed':stage='completed'
        elif item.status=='cancelled':stage='cancelled'
        elif item.status in ('scheduled','live'):stage='clock_pending'
        confirmed={p.supplier_id for p in parts if p.participation=='confirmed' and p.qualification=='qualified' and p.acceptance.get('terms_digest')==participants.terms_digest(item)}
        current_awards=self.current('awards',item);approved=next((a for a in current_awards if a.status=='approved'),None)
        evaluations={e.id:e for e in self.groups['evaluations'][item.id]}
        savings=None;selected=None;po=None
        if approved:
            snapshot=evaluations[approved.evaluation_id].snapshot
            selected=next(o for o in snapshot['offers'] if o['bid_id']==str(approved.bid_id))
            savings=saving(snapshot['publication'].get('savings_baseline'),selected['net_total'])
            po=self.pos.get(approved.purchase_order_id)
        attempts=[a for a in self.groups['attempts'][item.id] if a.acknowledgement.get('revision')==item.revision]
        return {'id':str(item.id),'code':item.code,'title':item.title,'revision':item.revision,'status':item.status,'stage':stage,'phase':phase,
            'owner':self.people.get(item.owner_id,''),'source':cfg['source_code'],'requisition':cfg['requisition_code'],
            'opens_at':cfg['opens_at'],'effective_closes_at':row.closes_at.isoformat() if row else cfg['closes_at'],'timezone':cfg['timezone'],
            'outcome':row.outcome if row else '', 'extensions':row.extensions if row else 0,
            'invited_suppliers':len({p.supplier_id for p in parts}),'invited_contacts':len(parts),'qualified_suppliers':len({p.supplier_id for p in parts if p.qualification=='qualified' and p.participation!='revoked'}),
            'confirmed_suppliers':len(confirmed),'bidding_suppliers':len({b.supplier_id for b in bids}),'accepted_bids':len(bids),
            'rejected_attempts':sum(not a.acknowledgement.get('accepted') for a in attempts),
            'awaiting_evaluation':item.status=='closed' and bool(row and row.outcome=='completed'),
            'awaiting_award_approval':any(a.status=='pending_approval' for a in current_awards),
            'starting_net':str(sum(D(l['starting_price']) for l in cfg['lots'])),
            'lowest_submitted_net':str(min(b.total for b in bids)) if bids else None,
            'negotiated_savings':savings,'selected_supplier':selected['supplier'] if selected else None,
            'po_code':po.code if po else None,'po_status':po.status if po else None,
            'movements':[{'sequence':b.sequence,'at':b.accepted_at.isoformat(),'net':str(b.total)} for b in sorted(bids,key=lambda b:b.sequence)]}

    def dashboard(self):
        rows=[self.row(item) for item in self.auctions];stages=Counter(r['stage'] for r in rows)
        savings=[r['negotiated_savings'] for r in rows if r['negotiated_savings'] is not None]
        baseline=sum((D(r['baseline']) for r in savings),D(0));net=sum((D(r['net']) for r in savings),D(0))
        return c.encode({'as_of':self.at,'timezone':self.zone,'currency':'INR','all_history':not self.starts_on and not self.ends_on,
            'basis':'Opening date in company timezone. Counts use the current auction revision; accepted/rejected submissions exclude exact retries. Confirmed counts are recorded qualification/acceptance, not a new live eligibility decision.',
            'savings_basis':'Approved award net delivered basket versus its pre-published same-quantity baseline, excluding GST. Negative values are price increases. Negotiated amounts are not realized savings; cancelled POs are disclosed.',
            'metrics':{'auctions':len(rows),'upcoming':stages['upcoming'],'live':stages['live'],'paused':stages['paused'],'completed':stages['completed'],
                'clock_pending':stages['clock_pending'],'awaiting_evaluation':sum(r['awaiting_evaluation'] for r in rows),
                'awaiting_award_approval':sum(r['awaiting_award_approval'] for r in rows),'awaiting_configuration_approval':sum(r['status']=='pending_approval' for r in rows),
                'accepted_bids':sum(r['accepted_bids'] for r in rows),'rejected_attempts':sum(r['rejected_attempts'] for r in rows),
                'supplier_participations':sum(r['invited_suppliers'] for r in rows),'bidding_participations':sum(r['bidding_suppliers'] for r in rows),
                'baseline_awards':len(savings),'baseline_net':baseline,'awarded_net':net,'negotiated_savings':baseline-net,
                'savings_percent':((baseline-net)/baseline*100).quantize(D('.01'),rounding=ROUND_HALF_UP) if baseline else None},'items':rows})

    def report(self,kind):
        if kind not in ('history','comparison','awards'):fail(404,'auction_export','Choose history, comparison or awards.')
        rows=[]
        for item in self.auctions:
            if kind=='history':
                for event in self.groups['events'][item.id]:rows.append({'auction':item.code,'revision':event.revision,'date':event.created_at,'action':event.action,'actor':self.people.get(event.actor_id,'System auction clock'),'reason':event.note})
            elif kind=='comparison':
                for evaluation in self.groups['evaluations'][item.id]:
                    snapshot=evaluation.snapshot
                    for offer in snapshot['offers']:
                        for lot in offer.get('commercial',{}).get('lots',[]):
                            for line in lot['lines']:rows.append({'auction':item.code,'revision':evaluation.revision,'evaluation_id':str(evaluation.id),'date':snapshot['evaluated_at'],
                                'supplier':offer['supplier'],'rank':offer['rank'],'eligible':offer['eligible'],'selected':offer['bid_id']==snapshot['selected_bid_id'],
                                'bid_id':offer['bid_id'],'lot':lot['name'],'product':line['product_code']+' · '+line['product'],'quantity':D(line['quantity']),'uom':line['uom'],
                                'unit_price':D(line['unit_price']),'line_net':D(line['net_amount']),'line_tax':D(line['tax_amount']),
                                'lot_net':D(lot['delivered_net']),'freight':D(lot['freight']),'other_charges':D(lot['other_charges']),
                                'gross':D(offer['commercial']['gross_total']),'delivery_on':offer['commercial']['delivery_on']})
            else:
                evaluations={e.id:e for e in self.groups['evaluations'][item.id]}
                for award in self.groups['awards'][item.id]:
                    snap=evaluations[award.evaluation_id].snapshot;offer=next(o for o in snap['offers'] if o['bid_id']==str(award.bid_id));po=self.pos.get(award.purchase_order_id)
                    savings=saving(snap['publication'].get('savings_baseline'),offer['net_total']) if award.status=='approved' else None
                    rows.append({'auction':item.code,'revision':award.revision,'award_id':str(award.id),'evaluation_id':str(award.evaluation_id),'bid_id':str(award.bid_id),
                        'date':award.created_at,'supplier':offer['supplier'],'status':award.status,'justification':award.justification,
                        'net':D(offer['net_total']),'gross':D(offer['commercial']['gross_total']),'baseline':D(savings['baseline']) if savings else None,
                        'savings':D(savings['amount']) if savings else None,'baseline_reference':savings['reference'] if savings else '',
                        'po':po.code if po else '', 'po_status':po.status if po else '', 'requisition':snap['publication']['requisition_code'],'source':snap['publication']['source_code']})
        specs={
            'history':[('auction','Auction'),('revision','Revision'),('date','Timestamp'),('action','Action'),('actor','Actor'),('reason','Reason')],
            'comparison':[(k,label) for k,label in [('auction','Auction'),('revision','Revision'),('evaluation_id','Evaluation'),('date','Evaluated at'),('supplier','Supplier'),('rank','Eligible rank'),('eligible','Eligible'),('selected','Selected'),('bid_id','Accepted bid'),('lot','Lot'),('product','Product'),('quantity','Quantity'),('uom','UOM'),('unit_price','Unit price'),('line_net','Item net'),('line_tax','Item GST'),('lot_net','Lot net (repeated per item; do not sum)'),('freight','Included lot freight (repeated; do not sum)'),('other_charges','Included lot charges (repeated; do not sum)'),('gross','Basket gross (repeated; do not sum)'),('delivery_on','Delivery commitment')]],
            'awards':[(k,label) for k,label in [('auction','Auction'),('revision','Revision'),('award_id','Award'),('evaluation_id','Evaluation'),('bid_id','Accepted bid'),('date','Submitted at'),('supplier','Supplier'),('status','Award status'),('justification','Selection justification'),('net','Award net'),('gross','Award gross'),('baseline','Comparable baseline'),('savings','Negotiated award savings'),('baseline_reference','Baseline evidence'),('po','Standard PO'),('po_status','PO status'),('requisition','PR'),('source','RFQ / source')]]}
        definition=Definition('auction-'+kind,'Auction '+kind,'srm',(),columns(*specs[kind]),
            'All matching opening dates, all revisions. Comparison uses immutable evaluation snapshots only; no snapshot means no invented final comparison. Repeated lot/basket amounts must not be summed. Award savings require an approved award and published comparable baseline.')
        metadata={'generated_at':self.at.isoformat(),'timezone':self.zone,'starts_on':self.starts_on,'ends_on':self.ends_on,'all_history':not self.starts_on and not self.ends_on,'company_name':self.user.company.name,'totals':[]}
        return definition,rows,metadata
