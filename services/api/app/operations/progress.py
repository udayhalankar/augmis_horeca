"""Read-only process projections: quantities keep their canonical base UOM.
A lifecycle is never collapsed into an invented completion percentage.
"""
from collections import defaultdict
from decimal import Decimal as D
from sqlalchemy import select
from app.db.models import User,utcnow
from app.core.security import fail
from app.sales import common as c,models as sales
from app.masters import models as master
from app.procurement import models as buy
from app.wms import models as stock
from app.logistics import models as logistics
from app.finance import models as finance
from app.customer_service import models as care
from app.approvals import models as approvals
from app.crm import models as crm
from app.documents.sources import external
ZERO=D(0)

def allowed(user,kind):
    return not external(user) and c.permitted(user,'operations.view') and (c.permitted(user,'sales.view') if kind=='sales' else c.permitted(user,'srm.internal') and c.permitted(user,'srm.view'))

class Snapshot:
    def __init__(self,db,user,kind):
        if not allowed(user,kind):fail(403,'progress_permission','This process is outside your authorized scope.')
        self.db,self.user,self.kind=db,user,kind
        self.cache={};self.people={r.id:r.full_name for r in self.own(User)};self.products={r.id:r for r in self.own(master.Product)};self.uoms={r.id:r.code for r in self.own(master.Uom)}
    def own(self,model):
        if model not in self.cache:self.cache[model]=list(self.db.scalars(select(model).where(model.company_id==self.user.company_id)))
        return self.cache[model]
    def node(self,row,kind,path):
        if isinstance(row,stock.Operation):path='/wms?operation='+str(row.id)
        return {'id':str(row.id),'kind':kind,'reference':getattr(row,'code',getattr(row,'title',getattr(row,'name',kind))),'status':getattr(row,'status','recorded'),'created_at':row.created_at,'path':path,'owner':self.people.get(getattr(row,'created_by',getattr(row,'executive_id',None)),'System')}
    def timeline(self,events):
        result=[]
        for row,action,actor,note in events:result.append({'id':str(row.id),'at':row.created_at,'stage':action.replace('.',' · ').replace('_',' '),'owner':self.people.get(actor,'System'),'note':note})
        result.sort(key=lambda r:(r['at'],r['id']))
        for index,event in enumerate(result):event['elapsed_hours']=round(((result[index+1]['at'] if index+1<len(result) else utcnow())-event['at']).total_seconds()/3600,2)
        return result
    def sales_orders(self):return list(self.db.scalars(c.query(sales.SalesOrder,self.user)))
    def purchasing_orders(self):
        docs=self.own(buy.Document);wide=c.permitted(self.user,'operations.procurement.leadership')
        if wide:return [d for d in docs if d.kind=='po']
        mine={d.id for d in docs if d.created_by==self.user.id}
        changed=True
        while changed:
            old=len(mine);mine.update(d.id for d in docs if d.parent_id in mine);changed=old!=len(mine)
        return [d for d in docs if d.kind=='po' and d.id in mine]
    def summary(self,item):
        if self.kind=='sales':
            customer=next((r for r in self.own(master.Customer) if r.id==item.customer_id),None)
            return {'id':item.id,'reference':item.code,'kind':'sales','stage':item.status,'commercial_status':item.commercial_status,'credit_status':item.credit_status,'owner_id':item.executive_id,'owner':self.people.get(item.executive_id,'Unassigned'),'customer_id':item.customer_id,'customer':customer.name if customer else '', 'territory_id':customer.territory_id if customer else None,'created_at':item.created_at,'updated_at':item.updated_at,'value':item.total_amount,'currency':item.currency,'due_on':item.input_data.get('delivery',{}).get('requested_date'),'path':'/operations?view=sales&record='+str(item.id)}
        supplier=next((r for r in self.own(master.Supplier) if r.id==item.supplier_id),None)
        return {'id':item.id,'reference':item.code,'kind':'purchasing','stage':item.status,'owner_id':item.created_by,'owner':self.people.get(item.created_by,'Unassigned'),'supplier_id':item.supplier_id,'supplier':supplier.name if supplier else '', 'warehouse_id':item.warehouse_id,'created_at':item.created_at,'updated_at':item.updated_at,'due_on':item.due_on,'value':item.total_amount,'currency':item.currency,'path':'/operations?view=purchasing&record='+str(item.id)}
    def detail(self,ident):
        candidates=self.sales_orders() if self.kind=='sales' else self.purchasing_orders()
        item=next((r for r in candidates if r.id==ident),None)
        if not item:fail(404,'progress_missing','This order is unavailable in your scope.')
        result=self.sales_detail(item) if self.kind=='sales' else self.purchase_detail(item)
        ids={node['id'] for node in result['documents']}
        requests=[r for r in self.own(approvals.Request) if str(r.source_id) in ids]
        result['approvals']=[{'id':r.id,'reference':r.code,'type':r.approval_type,'status':r.status,'level':r.level+1,'due_at':r.due_at,'path':'/approvals'} for r in requests]
        result['blockers']+=['Approval '+r.code+' '+r.status for r in requests if r.status in ('pending','clarification')]
        result['summary']=self.summary(item);result['as_of']=utcnow()
        from .models import Policy
        clock=None
        if self.kind=='sales':
            candidates=[e.created_at for e in self.own(sales.SalesEvent) if e.order_id==item.id and (e.action=='order.'+item.status or e.details.get('status')==item.status)]
            if item.status=='draft':candidates.append(item.created_at)
            if candidates:clock=max(candidates)
        else:
            candidates=[e.created_at for e in self.own(buy.Event) if e.document_id==item.id and (e.action=='po.'+item.status or e.data.get('status')==item.status)]
            if item.status=='draft':candidates.append(item.created_at)
            if candidates:clock=max(candidates)
        result['stage_started_at']=clock
        result['stage_elapsed_hours']=round((utcnow()-clock).total_seconds()/3600,2) if clock else None
        result['stage_clock_basis']='Recorded source stage event' if clock else 'No exact stage entry event recorded; current document update shown separately.'
        policy=self.db.get(Policy,self.user.company_id);config=policy.data if policy else {}
        limit=next((r['hours'] for r in config.get('stage_slas',[]) if r['process']==self.kind and r['stage']==item.status),None)
        result['sla_hours']=limit
        result['sla_breached']=result['stage_elapsed_hours']>limit if clock and limit else None
        result['stale_after_minutes']=config.get('stale_after_minutes',5)
        result['rules']={'quantities':'Canonical base UOM per line. Unrelated SKU quantities are never added as a completion percent.','payment':'Only posted allocations settle AR; PO payment is distinct from receipt completion.','closure':'Existing source services own confirmation, holds, cancellation, reopening and closure. This view cannot mutate them.','history':'Only recorded event times are shown; missing legacy milestones are not invented.','current_projection':True}
        return result
    def sales_detail(self,item):
        documents=[self.node(item,'sales_order','/sales')];events=[(r,r.action,r.actor_id,r.note) for r in self.own(sales.SalesEvent) if r.order_id==item.id or item.quotation_id and r.quotation_id==item.quotation_id]
        if item.quotation_id:
            documents += [self.node(r,'quotation','/sales') for r in self.own(sales.Quotation) if r.id==item.quotation_id]
            for revision in self.own(sales.QuotationRevision):
                if revision.quotation_id==item.quotation_id:documents.append({'id':str(revision.id),'kind':'quote_revision','reference':'Revision '+str(revision.revision_number),'status':'retained','created_at':revision.created_at,'path':'/sales','owner':self.people.get(revision.created_by,'')})
        if item.opportunity_id:
            for opportunity in self.own(crm.Opportunity):
                if opportunity.id==item.opportunity_id:
                    documents.append(self.node(opportunity,'opportunity','/crm'))
                    documents += [self.node(p,'prospect','/crm') for p in self.own(crm.Prospect) if p.id==opportunity.prospect_id]
        reservations=[r for r in self.own(stock.Reservation) if r.order_id==item.id]
        operations=[r for r in self.own(stock.Operation) if (str(r.data.get('order_id',''))==str(item.id) or r.reference==item.code)]
        documents += [self.node(r,r.kind,'/wms') for r in operations]
        deliveries=[r for r in self.own(logistics.Delivery) if r.order_id==item.id]
        documents += [self.node(r,'delivery','/logistics') for r in deliveries]
        attempts=[a for a in self.own(logistics.Attempt) if a.delivery_id in {r.id for r in deliveries}]
        for a in attempts:documents.append(self.node(a,'pod','/logistics'));events.append((a,'POD '+a.outcome,a.actor_id,a.reason))
        for op in operations:events.append((op,op.kind+' '+op.status,op.created_by,op.note))
        invoices=[r for r in self.own(finance.Document) if r.kind=='customer_invoice' and (str(r.data.get('order_id',''))==str(item.id) or r.reference==item.code)]
        posted=[r for r in invoices if r.status=='posted'];invoice_ids={r.id for r in posted}
        allocation=[a for a in self.own(finance.Allocation) if a.debit_id in invoice_ids]
        credit_ids={a.credit_id for a in allocation};credit_docs=[r for r in self.own(finance.Document) if r.id in credit_ids or r.parent_id in invoice_ids]
        documents += [self.node(r,r.kind,'/finance') for r in invoices+credit_docs]
        for r in invoices+credit_docs:events.append((r,r.kind+' '+r.status,r.created_by,r.reference))
        cases=[r for r in self.own(care.Case) if r.order_id==item.id]
        documents += [self.node(r,'case','/service') for r in cases]
        documents += [self.node(r,'rma','/service') for r in self.own(care.Rma) if r.case_id in {x.id for x in cases}]
        lines=[]
        for line in [r for r in self.own(sales.OrderLine) if r.order_id==item.id]:
            related=[r for r in reservations if r.order_line_id==line.id];reserved=sum((r.quantity for r in related if r.status in ('reserved','picked')),ZERO);picked=sum((r.quantity for r in related if r.status in ('picked','dispatched')),ZERO);shipped=sum((r.quantity for r in related if r.status=='dispatched'),ZERO)
            delivered=sum((D(str(l['quantity'])) for a in attempts for l in a.lines if l['order_line_id']==str(line.id)),ZERO)
            packed=sum((D(str(l['base_quantity'])) for op in operations if op.kind=='packing' and op.status not in ('cancelled','rejected') for l in op.data.get('lines',[]) if str(l.get('order_line_id'))==str(line.id)),ZERO)
            if not packed and any(op.kind=='packing' and op.status not in ('cancelled','rejected') for op in operations):packed=picked
            billed=sum((D(str(l.get('base_quantity',0))) for invoice in posted for l in invoice.data.get('lines',[]) if (l.get('order_line_id') or l.get('key'))==str(line.id)),ZERO)
            p=self.products[line.product_id]
            lines.append({'id':line.id,'product_id':p.id,'product':p.code+' · '+p.name,'variant':p.variant_description,'uom':self.uoms[line.base_uom_id],'ordered':line.base_quantity,'reserved':reserved,'picked':picked,'packed':packed,'shipped':shipped,'delivered':delivered,'invoiced':billed,'remaining_delivery':max(ZERO,line.base_quantity-delivered),'line_value':line.snapshot.get('total_amount',line.snapshot.get('line_total')),'allocation_basis':'Receipt allocation is invoice-level; no invented per-SKU paid quantity.'})
        billed=sum((r.amount for r in posted),ZERO);settled=sum((a.amount for a in allocation),ZERO)
        receipts=sum((a.amount for a in allocation if next((d.kind=='receipt' for d in credit_docs if d.id==a.credit_id),False)),ZERO)
        blockers=[]
        if item.credit_status in ('hold','pending_approval','blocked'):blockers.append('Credit release requires action')
        if item.commercial_status in ('pending_approval','rejected'):blockers.append('Commercial approval requires action')
        return {'documents':documents,'timeline':self.timeline(events),'lines':lines,'money':{'invoiced':billed,'allocated':settled,'receipt_allocated':receipts,'outstanding':max(ZERO,billed-settled),'currency':item.currency},'statuses':{'operational':item.status,'commercial':item.commercial_status,'credit':item.credit_status,'delivery':[r.status for r in deliveries],'payment':'not_invoiced' if not posted else 'settled' if settled>=billed else 'partially_allocated' if settled else 'uncollected'},'blockers':blockers,'next_action':{'draft':'Submit commercial order','confirmed':'Resolve commercial/credit release','credit_approved':'Reserve available stock','allocated':'Complete picking','picking':'Complete picking','packed':'Plan dispatch/delivery','dispatched':'Record POD / delivery exceptions','delivered':'Reconcile invoice and allocated collection','closed':'Review linked returns or credits','cancelled':'Review released commitments and retained history'}.get(item.status,'Review order')}
    def purchase_detail(self,item):
        all_docs=self.own(buy.Document);by_id={r.id:r for r in all_docs};ids={item.id};current=item
        while current.parent_id and current.parent_id not in ids:
            current=by_id.get(current.parent_id)
            if not current:break
            ids.add(current.id)
        # Award references its selected quotation separately from the parent RFQ.
        for ident in list(ids):
            quote=by_id[ident].data.get('quotation_id')
            if quote:ids.add(__import__('uuid').UUID(quote))
        for _ in range(5):ids.update(r.id for r in all_docs if r.parent_id in ids and (r.kind not in ('po',) or r.id==item.id))
        docs=[r for r in all_docs if r.id in ids];documents=[self.node(r,r.kind,'/procurement/purchasing?section='+{'po':'purchase-orders','requisition':'requisitions','rfq':'rfqs','quotation':'quotations','award':'awards','asn':'asns','invoice':'invoices','payment':'payments'}[r.kind]+'&reference='+r.code) for r in docs]
        if item.data.get('approved_source_id'):
            source=next((r for r in self.own(buy.SourceAgreement) if str(r.id)==item.data['approved_source_id']),None)
            if source:documents.append(self.node(source,'approved_source','/procurement/sourcing?section=agreements'))
        all_lines=self.own(buy.Line);po_lines=[r for r in all_lines if r.document_id==item.id];receipts=[r for r in self.own(buy.ReceiptLine) if r.po_line_id in {l.id for l in po_lines}]
        grn_ids={r.grn_id for r in receipts};documents += [self.node(r,'grn','/wms') for r in self.own(stock.Operation) if r.id in grn_ids]
        requirement_ids={r.requirement_id for r in all_lines if r.document_id in ids and r.requirement_id};documents += [self.node(r,'requirement','/procurement/purchasing?section=requirements&reference='+(r.code or '')) for r in self.own(buy.Requirement) if r.id in requirement_ids]
        events=[(r,r.action,r.actor_id,r.note) for r in self.own(buy.Event) if r.document_id in ids or r.receipt_line_id in {x.id for x in receipts}]
        lines=[];invoice_docs=[d for d in docs if d.kind=='invoice' and d.parent_id==item.id];invoice_ids={d.id for d in invoice_docs if d.status in ('approved','part_paid','paid')}
        for line in po_lines:
            received=[r for r in receipts if r.po_line_id==line.id];accepted=sum((r.accepted for r in received),ZERO);service=[r for r in self.own(buy.NonStockAcceptance) if r.po_line_id==line.id]
            if line.data.get('item_type') in ('service','non_stock_goods'):accepted=sum((r.quantity for r in service),ZERO)
            invoiced=sum((r.base_quantity for r in all_lines if r.source_line_id==line.id and r.document_id in invoice_ids),ZERO)
            asn_ids={d.id for d in docs if d.kind=='asn' and d.parent_id==item.id and d.status not in ('cancelled','rejected')}
            advised=sum((r.base_quantity for r in all_lines if r.source_line_id==line.id and r.document_id in asn_ids),ZERO)
            from app.procurement.sourcing import po_ancestry
            parent=po_ancestry(self.db,line);requirement=next((r for r in self.own(buy.Requirement) if parent and r.id==parent.requirement_id),None)
            lines.append({'id':line.id,'product_id':line.product_id,'product':line.data.get('product_name','Non-catalogue purchase'),'uom':self.uoms[line.base_uom_id],'requested':requirement.quantity if requirement else None,'requisitioned':parent.base_quantity if parent else None,'ordered':line.base_quantity,'advised':advised,'received':sum((r.received for r in received),ZERO),'accepted':accepted,'service_accepted':sum((r.quantity for r in service),ZERO),'rejected':sum((r.rejected+r.damaged for r in received),ZERO),'hold':sum((r.hold for r in received),ZERO),'putaway':sum((r.putaway for r in received),ZERO),'invoiced':invoiced,'remaining_acceptance':max(ZERO,line.base_quantity-accepted),'net':line.net_amount,'tax':line.tax_amount,'item_type':line.data.get('item_type','stock_goods')})
        if item.data.get('auction_id') and c.permitted(self.user,'auctions.view'):
            import uuid
            from app.auctions import models as auction
            for model,key,kind in [(auction.Auction,'auction_id','auction'),(auction.Bid,'bid_id','auction_bid'),(auction.Award,'auction_award_id','auction_award')]:
                ident=item.data.get(key)
                linked=next((r for r in self.own(model) if str(r.id)==str(ident)),None)
                if linked:documents.append(self.node(linked,kind,'/auctions'))
        acceptances=[r for r in self.own(buy.NonStockAcceptance) if r.po_line_id in {line.id for line in po_lines}]
        for accepted in acceptances:documents.append(self.node(accepted,'nonstock_acceptance','/procurement/purchasing'))
        finance_docs=[r for r in self.own(finance.Document) if str(r.source_id) in {str(d.id) for d in docs}]
        documents.extend(self.node(r,r.kind,'/finance') for r in finance_docs)
        if c.permitted(self.user,'finance.view'):
            journals={r.id:r for r in self.own(finance.Journal) if r.document_id in {d.id for d in finance_docs}}
            entries={r.id for r in self.own(finance.Entry) if r.journal_id in journals and r.reconcilable}
            for match in self.own(finance.Reconciliation):
                if match.is_active and match.entry_id in entries:documents.append(self.node(match,'bank_reconciliation','/finance'))
        payments=[r for r in all_docs if r.kind=='payment' and r.parent_id in invoice_ids and r.status=='posted'];billed=sum((r.total_amount for r in invoice_docs if r.id in invoice_ids),ZERO);paid=sum((r.total_amount for r in payments),ZERO)
        return {'documents':documents,'timeline':self.timeline(events),'lines':lines,'money':{'invoiced':billed,'paid':paid,'outstanding':max(ZERO,billed-paid),'currency':item.currency},'statuses':{'operational':item.status,'receiving':'accepted' if all(l['remaining_acceptance']==0 for l in lines) else 'partial' if any(l['accepted'] for l in lines) else 'not_accepted','payment':'not_invoiced' if not invoice_ids else 'paid' if paid>=billed else 'part_paid' if paid else 'unpaid','matching':[r.data.get('match_status','not_matched') for r in invoice_docs]},'blockers':['Invoice '+r.code+' requires matching/dispute resolution' for r in invoice_docs if r.status=='held'],'next_action':'Review receiving, matching and settlement separately; complete the earliest outstanding stage.'}
