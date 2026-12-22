import uuid
from datetime import date
from decimal import Decimal as D
from sqlalchemy import delete, select
from app.core.security import fail
from app.masters import models as master
from app.masters.service import allocate_number, check_version
from app.sales import common as c
from . import common as p, models as m


def po_ancestry(db,line):
    if line.data.get('approved_source_pr_line_id'):return db.get(m.Line,uuid.UUID(line.data['approved_source_pr_line_id']))
    if line.data.get('auction_pr_line_id'):
        return db.get(m.Line,uuid.UUID(line.data['auction_pr_line_id']))
    quote_line = db.get(m.Line,line.source_line_id) if line.source_line_id else None
    rfq_line = db.get(m.Line,quote_line.source_line_id) if quote_line and quote_line.source_line_id else None
    return db.get(m.Line,rfq_line.source_line_id) if rfq_line and rfq_line.source_line_id else None


def commitment(db,requirement,user):
    claimed,fulfilled = D(0),D(0)
    req_lines=list(db.scalars(select(m.Line).join(m.Document,m.Document.id==m.Line.document_id).where(m.Line.company_id==user.company_id,m.Line.requirement_id==requirement.id,m.Document.kind=='requisition',m.Document.status.notin_(p.VOID))))
    pos=list(db.scalars(select(m.Line).join(m.Document,m.Document.id==m.Line.document_id).where(m.Line.company_id==user.company_id,m.Line.product_id==requirement.product_id,m.Document.kind=='po')))
    if requirement.product_id is None:
        pos=list(db.scalars(select(m.Line).join(m.Document,m.Document.id==m.Line.document_id).where(m.Line.company_id==user.company_id,m.Line.product_id.is_(None),m.Document.kind=='po')))
    for line in req_lines:
        ordered=[po for po in pos if (ancestor:=po_ancestry(db,po)) and ancestor.id==line.id]
        claimed+=max(D(0),line.base_quantity-sum((po.base_quantity for po in ordered),D(0)))
        for po in ordered:
            doc=p.doc(db,po.document_id,user)
            if doc.status in p.VOID:continue
            if po.data.get('item_type') in ('non_stock_goods','service'):
                accepted=sum((r.quantity for r in db.scalars(select(m.NonStockAcceptance).where(m.NonStockAcceptance.company_id==user.company_id,m.NonStockAcceptance.po_line_id==po.id))),D(0))
                claimed+=max(D(0),po.base_quantity-accepted);fulfilled+=accepted;continue
            receipts=list(db.scalars(select(m.ReceiptLine).where(m.ReceiptLine.company_id==user.company_id,m.ReceiptLine.po_line_id==po.id)))
            received=sum((r.received for r in receipts),D(0));putaway=sum((r.putaway for r in receipts),D(0))
            pending=sum((max(D(0),r.received-r.damaged-r.rejected-r.hold-r.putaway) for r in receipts),D(0))
            claimed+=max(D(0),po.base_quantity-received)+pending;fulfilled+=putaway
    gross=max(D(0),requirement.quantity-(fulfilled if requirement.reason in ('manual','adhoc','service_coverage') else 0))
    return gross,claimed,max(D(0),gross-claimed)


def requirement_output(db,row,user):
    gross,claimed,remaining = commitment(db,row,user)
    product = p.own(db,master.Product,row.product_id,user) if row.product_id else None;warehouse = p.own(db,master.Warehouse,row.warehouse_id,user)
    return c.encode({'id':row.id,'code':row.code or 'STOCK-'+str(row.id)[:8].upper(),'version':row.version,'product_id':row.product_id,
        'product_code':product.code if product else 'ADHOC','product_name':product.name if product else row.data.get('description','Non-catalogue requirement'),'item_type':product.item_type if product else row.data.get('item_type'),'catalogue_line':bool(product),'specification':row.data,'warehouse_id':row.warehouse_id,'warehouse_name':warehouse.name,
        'uom_id':row.uom_id,'uom_code':p.own(db,master.Uom,row.uom_id,user).code,'quantity':row.quantity,'gross_requirement':gross,
        'committed_quantity':claimed,'remaining_to_source':remaining,'reason':row.reason,'status':'resolved' if not gross else row.status,
        'needed_on':row.needed_on,'note':row.note,'created_at':row.created_at})


def requirement(db,data,user):
    product = p.product(db,data.product_id,user);warehouse = p.own(db,master.Warehouse,data.warehouse_id,user)
    if not warehouse.is_active:fail(409,'inactive_warehouse','Choose an active warehouse.')
    if data.needed_on < p.day(db,user):fail(422,'past_requirement','Choose today or a future requirement date.')
    from .replenishment import coverage,effective
    _,policy=effective(db,user,product,warehouse)
    existing=list(db.scalars(select(m.Requirement).where(m.Requirement.company_id==user.company_id,m.Requirement.product_id==product.id,m.Requirement.warehouse_id==warehouse.id,m.Requirement.reason=='manual',m.Requirement.status=='open')))
    if any(commitment(db,row,user)[0]>0 and row.data.get('purpose_reference','')==data.purpose_reference for row in existing):
        fail(409,'duplicate_catalogue_demand','An open catalogue exception already represents this purpose. Use it, or provide a distinct independently justified project reference.')
    covered,_=coverage(db,user,product,warehouse)
    if policy['auto_replenish'] and covered>=data.quantity:
        fail(409,'manual_demand_covered','Existing requisitions/orders already cover this quantity. Review their progress rather than duplicating catalogue demand.')
    p.precision(db,p.own(db,master.Uom,product.uom_id,user),data.quantity)
    code = allocate_number(db,user.company_id,'PURCHASE_REQUIREMENT','REQ')
    row = m.Requirement(company_id=user.company_id,product_id=product.id,warehouse_id=warehouse.id,uom_id=product.uom_id,
        source_key='manual:'+code,reason='manual',quantity=data.quantity,status='open',code=code,needed_on=data.needed_on,note=data.note,created_by=user.id,data={'purpose_reference':data.purpose_reference,'exception_reason':data.note})
    db.add(row);db.flush();return requirement_output(db,row,user)


def requisition(db,data,user):
    if data.needed_on < p.day(db,user):fail(422,'past_requirement','Choose today or a future requirement date.')
    seen = set();prepared = [];warehouse_id = None
    for value in data.lines:
        req = p.own(db,m.Requirement,value.requirement_id,user)
        product = p.line_product(db,req,user)
        if (req.product_id or req.id) in seen:fail(422,'duplicate_requisition_product','Use one requirement per product in a requisition.')
        seen.add(req.product_id or req.id)
        if warehouse_id and req.warehouse_id != warehouse_id:fail(422,'requisition_warehouse','A requisition must have one receiving warehouse.')
        warehouse_id = req.warehouse_id
        gross,claimed,free = commitment(db,req,user)
        if req.status != 'open' or value.quantity > free:fail(409,'requirement_already_committed','This requirement is already covered or changed. Refresh its remaining quantity.')
        if product.uom_id != req.uom_id:fail(409,'requirement_uom_changed','The requirement base UOM no longer matches its product.')
        prepared.append((req,product,value.quantity))
    item = p.new(db,user,'requisition',data,warehouse_id=warehouse_id)
    item.due_on = data.needed_on;item.data = {'required_on':data.needed_on.isoformat(),'requirements':[{'id':str(req.id),'code':req.code,'purpose':req.data.get('purpose',req.note),'department':req.data.get('department',''),'budget_reference':req.data.get('budget_reference',req.data.get('purpose_reference','')),'specification':req.data.get('description',product.name)} for req,product,qty in prepared]}
    for req,product,qty in prepared:
        p.line(db,user,item,product,p.own(db,master.Uom,req.uom_id,user),qty,D(1),requirement=req,unit_price=D(str(req.data.get('estimated_unit_cost',getattr(product,'standard_cost',0)))),tax=product.gst_rate if p.settings(db,user).gst_enabled else D(0))
    item.total_amount=sum((row.net_amount+row.tax_amount for row in p.rows(db,item)),D(0))
    return p.finish(db,item,user,'requisition.created',data)


def submit(db,item,data,user):
    check_version(item,data.version)
    if item.kind not in ('requisition','po') or item.status != 'draft':fail(409,'procurement_transition','Submit a draft requisition or Purchase Order.')
    if item.kind == 'po':p.supplier(db,item.supplier_id,user,new_business=True)
    if item.kind == 'po' and item.data.get('auction_award_id'):
        # No bypass: an auction PO is released only after the supplier's signed acceptance in BIDNET.
        from app.bidnet import models as bidnet
        contract=db.scalar(select(bidnet.Contract).where(bidnet.Contract.company_id==item.company_id,bidnet.Contract.award_id==uuid.UUID(item.data['auction_award_id'])))
        if not contract:
            fail(409,'po_contract_unsigned','Release this auction Purchase Order after the supplier signs it in BIDNET. Draft the contract from the award in BIDNET → POs & contracts.')
        if contract.status!='accepted':
            fail(409,'po_contract_unsigned',f'Release this Purchase Order after the supplier signs contract {contract.code} in BIDNET (BIDNET → POs & contracts). The PO is updated to the signed quantities and agreed extra items at signature.')
    automatic=item.kind=='requisition' and item.data.get('automatic')
    if item.data.get('automatic_service'):
        from .service_coverage import validate_draft as validate_service_draft
        validate_service_draft(db,item,user)
    if automatic:
        from .replenishment import validate_draft
        validate_draft(db,item,user)
    item.data={**item.data,'submitted_by':str(user.id)}
    item.status='pending_approval';result=p.finish(db,item,user,item.kind+'.submitted',data)
    if automatic or item.data.get('automatic_service'):
        from app.approvals.service import ensure,eligible
        from app.db.models import User
        request=ensure(db,'procurement',item)
        if not request or not any(eligible(db,request,person) for person in db.scalars(select(User).where(User.company_id==user.company_id,User.is_active))):
            fail(409,'automatic_approver_missing','No independent approver matches the configured route. Keep this request in the exception queue.')
    return result


def rfq(db,data,user):
    from app.auctions.service import active_for
    parent = p.doc(db,data.requisition_id,user,'requisition')
    if any(row.status not in p.VOID for row in p.children(db,parent,'po')):fail(409,'requisition_claimed','This requisition already has a repeat-source purchase commitment.')
    if active_for(db,parent.id):fail(409,'auction_source_claimed','This requisition is being sourced through an auction. Resolve that auction first.')
    if parent.status not in ('approved','sourcing','awarded','ordered'):fail(409,'requisition_not_approved','Approve the requisition before sourcing.')
    if p.children(db,parent,'rfq'):fail(409,'rfq_already_open','Cancel the existing RFQ and its unfulfilled documents before starting another sourcing round.')
    if data.closes_on < p.day(db,user) or data.closes_on > parent.due_on:fail(422,'rfq_dates','RFQ closing must be from today through the required delivery date.')
    if len(set(data.supplier_ids)) != len(data.supplier_ids):fail(422,'duplicate_supplier','Select each supplier once.')
    suppliers = [p.supplier(db,ident,user,new_business=True) for ident in data.supplier_ids]
    item = p.new(db,user,'rfq',data,parent=parent);item.due_on = parent.due_on
    warehouse = p.own(db,master.Warehouse,item.warehouse_id,user)
    item.data = {'supplier_ids':[str(row.id) for row in suppliers],'closes_on':data.closes_on.isoformat(),'required_on':parent.due_on.isoformat(),
        'terms':data.terms,'ship_to':warehouse.address,'warehouse_name':warehouse.name}
    for src in p.rows(db,parent):
        product = p.line_product(db,src,user);uom = p.own(db,master.Uom,product.purchase_uom_id if data.use_purchase_uom else product.uom_id,user)
        if not uom.is_active:fail(409,'inactive_purchase_uom','Choose an active purchase UOM on the product.')
        factor = product.conversion_factor if uom.id != product.uom_id else D(1)
        p.line(db,user,item,product,uom,src.base_quantity/factor,factor,source=src,tax=product.gst_rate if p.settings(db,user).gst_enabled else D(0))
    parent.status = 'sourcing';parent.version += 1
    return p.finish(db,item,user,'rfq.created',data)


def distribute(db,item,data,user):
    check_version(item,data.version)
    if item.kind != 'rfq' or item.status != 'draft':fail(409,'rfq_distribution_state','Publish a draft RFQ.')
    if item.data['closes_on'] < p.day(db,user).isoformat():fail(409,'rfq_closed','The RFQ closing date has passed.')
    for ident in item.data['supplier_ids']:
        subject = p.supplier(db,uuid.UUID(ident),user,new_business=True)
        db.add(m.Invitation(company_id=user.company_id,rfq_id=item.id,supplier_id=subject.id,published_by=user.id))
    item.status = 'published';item.data = {**item.data,'published_at':p.utcnow().isoformat(),'distribution':'supplier_portal_inbox'}
    return p.finish(db,item,user,'rfq.distributed',data)


def quote(db,data,user,portal=False):
    for value in (data.freight,data.other_charges):
        if value != p.money(db,user,value):fail(422,'commercial_money_precision','Use company currency precision for quoted charges.')
    subject = p.identity(db,user,True) if portal else p.supplier(db,data.supplier_id,user,new_business=True)
    from app.onboarding.service import require_eligible
    require_eligible(db,subject)
    if portal and data.supplier_id and data.supplier_id != subject.id:fail(403,'supplier_identity','Use your linked supplier account.')
    rfq = p.portal_doc(db,data.rfq_id,user,'rfq',True) if portal else p.doc(db,data.rfq_id,user,'rfq')
    if not db.scalar(select(m.Invitation.id).where(m.Invitation.company_id == user.company_id,m.Invitation.rfq_id == rfq.id,m.Invitation.supplier_id == subject.id)):
        fail(403,'supplier_not_invited','Only an invited supplier may quote on this RFQ.')
    if rfq.status != 'published' or rfq.data['closes_on'] < p.day(db,user).isoformat():fail(409,'rfq_closed','This RFQ is closed to supplier responses.')
    if data.valid_until < max(p.day(db,user),date.fromisoformat(rfq.data['closes_on'])) or data.delivery_on < p.day(db,user):fail(422,'quotation_dates','Offer validity must cover RFQ closing, and delivery cannot be in the past.')
    term = p.own(db,master.PaymentTerm,data.payment_term_id,user)
    if not term.is_active:fail(409,'inactive_terms','Use active payment terms.')
    item = db.scalar(select(m.Document).where(m.Document.company_id == user.company_id,m.Document.kind == 'quotation',m.Document.parent_id == rfq.id,m.Document.supplier_id == subject.id))
    if item:
        check_version(item,data.version)
        if item.status != 'submitted':fail(409,'quotation_locked','The quotation is already in an award process.')
        p.event(db,user,item,'quotation.previous_revision',data={'snapshot':p.output(db,item,user) | {'history':[]}})
        db.execute(delete(m.Line).where(m.Line.document_id == item.id,m.Line.company_id == user.company_id))
    elif data.version is not None:fail(409,'quotation_changed','Reload the current supplier quotation.')
    else:item = p.new(db,user,'quotation',data,parent=rfq,supplier_id=subject.id,status='submitted',reference=data.supplier_reference)
    sources = {row.id:row for row in p.rows(db,rfq)}
    if len(set(v.rfq_line_id for v in data.lines)) != len(data.lines) or set(v.rfq_line_id for v in data.lines) != set(sources):fail(422,'quotation_lines','Quote every RFQ line exactly once.')
    for value in data.lines:
        src = sources[value.rfq_line_id]
        if src.quantity < data.minimum_order_quantity:fail(422,'quotation_moq','The minimum quantity exceeds a requested line quantity.')
        p.line(db,user,item,p.line_product(db,src,user),p.own(db,master.Uom,src.uom_id,user),src.quantity,src.factor,
            source=src,unit_price=value.unit_price,discount=value.discount_percent,tax=value.tax_rate)
    net = sum((r.net_amount for r in p.rows(db,item)),D(0));tax = sum((r.tax_amount for r in p.rows(db,item)),D(0))
    charges_tax = p.money(db,user,(data.freight+data.other_charges)*data.charges_tax_rate/100)
    total = net+tax+p.money(db,user,data.freight)+p.money(db,user,data.other_charges)+charges_tax
    if total > D('999999999999'):fail(422,'procurement_amount_limit','This offer exceeds the supported amount limit.')
    item.total_amount = total;item.due_on = data.delivery_on;item.reference = data.supplier_reference
    item.data = {key:str(getattr(data,key)) for key in ('valid_until','delivery_on','minimum_order_quantity','freight','other_charges','charges_tax_rate')}
    item.data.update(supplier_reference=data.supplier_reference,payment_term_id=str(term.id),payment_term_name=term.name,payment_term_days=term.days,
        lead_time_days=data.lead_time_days,net_amount=str(net),tax_amount=str(tax),charges_tax=str(charges_tax),landed_cost=str(total),
        capture_source='supplier_portal' if portal else 'buyer_recorded_supplier_offer')
    return p.finish(db,item,user,'quotation.submitted',data)


def comparison(db,rfq,user):
    if rfq.kind != 'rfq':fail(404,'rfq_unavailable','Open an RFQ for commercial comparison.')
    quotes = p.children(db,rfq,'quotation')
    return [dict(p.output(db,row,user),base_unit_landed_cost=str(row.total_amount/p.rows(db,row)[0].base_quantity) if len(p.rows(db,row)) == 1 else None,
        delivery_meets_requirement=row.due_on <= rfq.due_on,offer_current=row.data['valid_until'] >= p.day(db,user).isoformat()) for row in sorted(quotes,key=lambda r:r.total_amount)]


def award(db,data,user):
    from app.auctions.service import active_for
    quote = p.doc(db,data.quotation_id,user,'quotation')
    rfq = p.doc(db,quote.parent_id,user,'rfq')
    if active_for(db,rfq.parent_id):fail(409,'auction_source_claimed','Use the auction award workflow for this demand, or cancel its auction first.')
    p.note(data);quote = p.doc(db,data.quotation_id,user,'quotation');rfq = p.doc(db,quote.parent_id,user,'rfq')
    if rfq.status not in ('published','evaluation') or quote.status != 'submitted':fail(409,'award_state','Recommend a submitted quotation on an active RFQ.')
    if p.children(db,rfq,'award'):fail(409,'award_exists','Review the existing award recommendation first.')
    p.supplier(db,quote.supplier_id,user,new_business=True)
    if quote.data['valid_until'] < p.day(db,user).isoformat():fail(409,'offer_expired','Obtain a current offer before recommending an award.')
    item = p.new(db,user,'award',data,parent=rfq,supplier_id=quote.supplier_id,status='pending_approval')
    item.data = {'quotation_id':str(quote.id),'quotation_version':quote.version,'offer':{**quote.data,'total_amount':str(quote.total_amount)}}
    item.total_amount = quote.total_amount;item.due_on = quote.due_on;rfq.status = 'evaluation';rfq.version += 1
    quote.status = 'recommended';quote.version += 1
    return p.finish(db,item,user,'award.recommended',data)


def adhoc_requirement(db,data,user):
    p.own(db,master.ProductCategory,data.category_id,user)
    warehouse=p.own(db,master.Warehouse,data.warehouse_id,user)
    uom=p.own(db,master.Uom,data.uom_id,user)
    if not warehouse.is_active or not uom.is_active:fail(409,'inactive_request_reference','Use an active site and UOM.')
    if data.needed_on<p.day(db,user):fail(422,'past_requirement','Choose today or a future need date.')
    if data.item_type=='service' and len(data.service_scope.strip())<5:fail(422,'service_scope_required','Describe the service scope/milestones and acceptance criteria.')
    matches=matching_products(db,user,data.description)
    if matches and len(data.duplicate_override_reason.strip())<10:fail(409,'catalogue_matches_found','Similar catalogue items exist. Select a canonical item or record why this request is distinct.')
    p.precision(db,uom,data.quantity)
    code=allocate_number(db,user.company_id,'PURCHASE_REQUIREMENT','REQ')
    row=m.Requirement(company_id=user.company_id,product_id=None,warehouse_id=data.warehouse_id,uom_id=data.uom_id,source_key='manual:'+code,reason='adhoc',quantity=data.quantity,status='open',code=code,needed_on=data.needed_on,note=data.note,created_by=user.id,data=c.encode(data.model_dump(exclude={'command_id'})))
    db.add(row);db.flush();return requirement_output(db,row,user)


def matching_products(db,user,text):
    from difflib import SequenceMatcher
    query=text.casefold().strip();words=[w for w in query.split() if len(w)>2]
    result=[]
    for row in db.scalars(select(master.Product).where(master.Product.company_id==user.company_id,master.Product.is_active)):
        score=SequenceMatcher(None,query,row.name.casefold()).ratio()
        if score>=.6 or query==row.code.casefold() or any(w in row.name.casefold() for w in words):
            result.append({'id':str(row.id),'code':row.code,'name':row.name,'similarity':round(score,3)})
    return sorted(result,key=lambda r:-r['similarity'])[:10]


def map_requirement(db,data,user):
    req=p.own(db,m.Requirement,data.requirement_id,user)
    if req.product_id or req.reason!='adhoc':fail(409,'requirement_mapping_state','Map an unmapped ad hoc requirement.')
    if db.scalar(select(m.Line.id).where(m.Line.requirement_id==req.id)):fail(409,'requirement_mapping_in_use','Map stock goods before creating their requisition.')
    product=p.product(db,data.product_id,user)
    if product.item_type!=req.data['item_type'] or product.uom_id!=req.uom_id:fail(422,'requirement_mapping_classification','Use an approved canonical item with the same classification and base UOM.')
    req.product_id=product.id;req.version+=1;req.note+='\nCanonical mapping: '+data.note
    req.data={**req.data,'canonical_mapped_by':str(user.id),'canonical_item_id':str(product.id),'mapping_reason':data.note}
    return requirement_output(db,req,user)
