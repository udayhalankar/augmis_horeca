from app.approvals.service import bridge as approval_bridge
import uuid
from datetime import date, timedelta
from decimal import Decimal as D
from sqlalchemy import select
from app.core.security import fail
from app.masters import models as master
from app.masters.service import check_version
from . import common as p, models as m


def auction_purchase_order(db,auction,award,bid,user):
    """Materialize the independently approved, supplier-authored basket as a standard PO."""
    from app.auctions import models as am
    from app.sales import common as c
    if not db.info.get('approval_execution'):fail(403,'auction_po_authority','Auction PO creation requires final common award approval.')
    existing=db.scalar(select(m.Document).where(m.Document.company_id==user.company_id,m.Document.kind=='po',m.Document.external_key=='auction-award:'+str(award.id)))
    if existing:return existing
    data=type('Evidence',(),{'note':award.justification})()
    source=p.doc(db,auction.source_id,user)
    if source.kind=='rfq':rfq=source;source_map={line.id:line for line in p.rows(db,source)}
    else:
        rfq=p.new(db,user,'rfq',data,parent=source,status='awarded',reference=auction.code)
        rfq.due_on=source.due_on;rfq.data={'auction_id':str(auction.id),'capture_source':'approved_auction_source','terms':auction.config['commercial_terms'],'required_on':auction.config['required_on']}
        source_map={}
        for line in p.rows(db,source):
            copied=p.line(db,user,rfq,p.product(db,line.product_id,user),p.own(db,master.Uom,line.uom_id,user),line.quantity,line.factor,source=line)
            source_map[line.id]=copied
    standard_award=p.new(db,user,'award',data,parent=rfq,supplier_id=bid.supplier_id,status='approved',reference=auction.code)
    standard_award.reviewed_by=user.id;standard_award.total_amount=D(bid.breakdown['gross_total'])
    standard_award.data={'auction_id':str(auction.id),'auction_award_id':str(award.id),'evaluation_id':str(award.evaluation_id),'bid_id':str(bid.id),'capture_source':'approved_reverse_auction'}
    item=p.new(db,user,'po',data,parent=standard_award,reference=auction.code,external_key='auction-award:'+str(award.id))
    item.due_on=date.fromisoformat(auction.config['required_on']);item.total_amount=standard_award.total_amount
    supplier=p.supplier(db,bid.supplier_id,user,new_business=True);warehouse=p.own(db,master.Warehouse,item.warehouse_id,user);company=p.settings(db,user)
    item.data={**bid.breakdown,**standard_award.data,'rfq_id':str(rfq.id),'valid_until':auction.config['required_on'],'payment_term_name':auction.config['payment_term'],
        'payment_term_id':auction.config['payment_term_id'],'payment_term_days':auction.config['payment_term_days'],'landed_cost':bid.breakdown['gross_total'],
        'supplier_snapshot':{'code':supplier.code,'name':supplier.name,'legal_name':supplier.legal_name,'gstin':supplier.gstin,'address':supplier.address},
        'ship_to':warehouse.address,'warehouse_name':warehouse.name,'company_snapshot':{'name':company.legal_name or user.company.name,'gstin':company.gstin,'address':company.address,'email':company.email,'phone':company.phone}}
    for lot in bid.breakdown['lots']:
        for value in lot['lines']:
            frozen_source=source_map[uuid.UUID(value['id'])]
            product=p.product(db,frozen_source.product_id,user)
            if str(product.uom_id)!=value.get('base_uom_id',str(frozen_source.base_uom_id)):fail(409,'auction_uom_changed','Product base UOM changed after bidding.')
            row=p.line(db,user,item,product,p.own(db,master.Uom,frozen_source.uom_id,user),D(value['quantity']),D(value['factor']),source=frozen_source,
                unit_price=D(value['unit_price']),tax=D(value['tax_rate']))
            if (row.net_amount,row.tax_amount)!=(D(value['net_amount']),D(value['tax_amount'])):fail(409,'auction_rounding_changed','Current money rounding differs from the accepted bid evidence.')
            pr_line=frozen_source.source_line_id
            row.data={**row.data,'auction_id':str(auction.id),'auction_award_id':str(award.id),'bid_id':str(bid.id),'lot':lot['lot'],'auction_pr_line_id':str(pr_line)}
    net=sum((line.net_amount for line in p.rows(db,item)),D(0));tax=sum((line.tax_amount for line in p.rows(db,item)),D(0))
    if net+D(item.data['freight'])+D(item.data['other_charges'])+tax+p.money(db,user,(D(item.data['freight'])+D(item.data['other_charges']))*D(item.data['charges_tax_rate'])/100)!=item.total_amount:
        fail(409,'auction_po_reconciliation','The standard PO does not reconcile to the approved accepted bid.')
    rfq.status='awarded';rfq.version+=1
    req=p.doc(db,auction.requisition_id,user,'requisition');req.status='awarded';req.version+=1
    p.event(db,user,standard_award,'award.approved',data={'auction_award_id':str(award.id),'bid_id':str(bid.id)})
    p.finish(db,item,user,'po.created',data)
    return item


def purchase_order(db,data,user):
    award = p.doc(db,data.award_id,user,'award')
    if award.data.get('auction_award_id'):
        existing=p.children(db,award,'po',active=False)
        if existing:return p.output(db,existing[0],user)
        fail(409,'auction_po_controlled','Create the PO through the independently approved auction award.')
    if award.status != 'approved':fail(409,'award_not_approved','Approve the award before creating a Purchase Order.')
    if p.children(db,award,'po'):fail(409,'purchase_order_exists','This award already has a Purchase Order.')
    quote = p.doc(db,uuid.UUID(award.data['quotation_id']),user,'quotation')
    p.supplier(db,quote.supplier_id,user,new_business=True)
    if quote.data['valid_until'] < p.day(db,user).isoformat():fail(409,'offer_expired','Obtain a current approved offer before ordering.')
    item = p.new(db,user,'po',data,parent=award);item.due_on = quote.due_on;item.total_amount = quote.total_amount
    supplier = p.supplier(db,item.supplier_id,user);warehouse = p.own(db,master.Warehouse,item.warehouse_id,user)
    item.data = {**quote.data,'quotation_id':str(quote.id),'quotation_version':quote.version,'rfq_id':str(quote.parent_id),
        'supplier_snapshot':{'code':supplier.code,'name':supplier.name,'legal_name':supplier.legal_name,'gstin':supplier.gstin,'address':supplier.address},
        'ship_to':warehouse.address,'warehouse_name':warehouse.name}
    company = p.settings(db,user)
    item.data['company_snapshot'] = {'name':company.legal_name or user.company.name,'gstin':company.gstin,'address':company.address,'email':company.email,'phone':company.phone}
    p.copy_lines(db,quote,item,user)
    return p.finish(db,item,user,'po.created',data)


@approval_bridge('procurement')
def review(db,item,data,user):
    check_version(item,data.version);p.note(data);p.independent(item,user)
    if item.status != 'pending_approval' or item.kind not in ('requisition','award','po','invoice','payment'):fail(409,'procurement_review_state','Review a document pending approval.')
    if data.decision == 'reject':
        item.status = 'rejected';item.reviewed_by = user.id
        if item.kind == 'award':
            quote = p.doc(db,uuid.UUID(item.data['quotation_id']),user,'quotation');quote.status = 'submitted';quote.version += 1
        return p.finish(db,item,user,item.kind+'.rejected',data)
    if item.kind == 'award':
        quote = p.doc(db,uuid.UUID(item.data['quotation_id']),user,'quotation');p.supplier(db,quote.supplier_id,user,new_business=True)
        if quote.status != 'recommended' or quote.data['valid_until'] < p.day(db,user).isoformat():fail(409,'award_offer_changed','The selected supplier offer is unavailable or expired.')
        rfq = p.doc(db,item.parent_id,user,'rfq');rfq.status = 'awarded';rfq.version += 1
        quote.status = 'awarded';quote.version += 1
        req = p.doc(db,rfq.parent_id,user,'requisition');req.status = 'awarded';req.version += 1
    elif item.kind == 'po':
        p.supplier(db,item.supplier_id,user,new_business=True)
        if item.data['valid_until'] < p.day(db,user).isoformat():fail(409,'offer_expired','This supplier offer expired before PO approval.')
        item.data = {**item.data,'approved_at':p.utcnow().isoformat()}
        if item.data.get('approved_source_id'):
            from .agreements import validate_live
            source=p.own(db,m.SourceAgreement,uuid.UUID(item.data['approved_source_id']),user);validate_live(db,source,user)
            if source.status!='approved' or source.version!=item.data['approved_source_version']:fail(409,'approved_source_changed','The approved source changed; re-source this purchase.')
            req=p.doc(db,item.parent_id,user,'requisition')
        else:
            award = p.doc(db,item.parent_id,user,'award');rfq = p.doc(db,award.parent_id,user,'rfq');req = p.doc(db,rfq.parent_id,user,'requisition')
        req.status = 'ordered';req.version += 1
    elif item.kind == 'invoice':
        result = match_result(db,item,user)
        if not result['matched']:fail(409,'invoice_match_required','The invoice no longer passes three-way match. Recheck its matching evidence.')
        item.data = {**item.data,'match_result':result,'match_status':'matched','approved_at':p.utcnow().isoformat()}
    elif item.kind == 'payment':
        invoice = p.doc(db,item.parent_id,user,'invoice');p.supplier(db,invoice.supplier_id,user)
        if invoice.status not in ('approved','part_paid') or item.total_amount > payable(db,invoice):fail(409,'payment_balance_changed','The invoice is not payable for this amount. Refresh its verified balance.')
        if not match_result(db,invoice,user)['matched']:fail(409,'payment_match_changed','Resolve the invoice three-way match before recording settlement.')
        item.status = 'posted';item.reviewed_by = user.id
        db.flush();invoice.status = 'paid' if payable(db,invoice) == 0 else 'part_paid';invoice.version += 1
        invoice.data = {**invoice.data,'payment_balance':str(payable(db,invoice))}
        p.event(db,user,invoice,'invoice.payment_recorded',data={'payment_id':str(item.id),'amount':str(item.total_amount),'evidence_reference':item.reference})
        return p.finish(db,item,user,'payment.posted',data)
    item.status = 'approved';item.reviewed_by = user.id
    return p.finish(db,item,user,item.kind+'.approved',data)


def acknowledge(db,item,data,user):
    check_version(item,data.version)
    if item.kind != 'po' or item.status != 'approved':fail(409,'po_acknowledgement_state','Acknowledge an approved Purchase Order.')
    p.supplier(db,item.supplier_id,user)
    from app.sales.common import permitted
    if not permitted(user,'srm.portal'):p.note(data)
    if data.decision == 'accept' and not data.promised_delivery_on:fail(422,'promised_delivery_required','Confirm the supplier promised delivery date.')
    if data.promised_delivery_on and data.promised_delivery_on < p.day(db,user):fail(422,'past_delivery','Promise today or a future delivery date.')
    if data.decision == 'reject':p.note(data)
    item.status = 'acknowledged' if data.decision == 'accept' else 'supplier_rejected'
    item.data = {**item.data,'promised_delivery_on':str(data.promised_delivery_on) if data.promised_delivery_on else None,'acknowledged_at':p.utcnow().isoformat(),
        'acknowledgement_source':'supplier_portal' if permitted(user,'srm.portal') else 'staff_recorded_supplier_confirmation'}
    return p.finish(db,item,user,'po.'+item.status,data)


def asn(db,data,user):
    po = p.doc(db,data.purchase_order_id,user,'po');p.supplier(db,po.supplier_id,user)
    if po.status not in ('acknowledged','in_transit','part_received'):fail(409,'asn_po_state','Dispatch advice requires an acknowledged, unfulfilled PO.')
    if data.dispatch_on > p.day(db,user) or data.estimated_arrival < data.dispatch_on:fail(422,'asn_dates','Dispatch cannot be in the future and arrival cannot precede dispatch.')
    sources = {r.id:r for r in p.rows(db,po)}
    if len(set(v.po_line_id for v in data.lines)) != len(data.lines):fail(422,'duplicate_asn_line','Use each PO line once.')
    prepared = []
    for value in data.lines:
        src = sources.get(value.po_line_id)
        if src and src.data.get('item_type') in ('service','non_stock_goods'):fail(422,'nonstock_asn','Non-stock goods and services use verified acceptance, not a stock ASN.')
        if not src:fail(422,'asn_po_line','Use lines from this Purchase Order.')
        received = sum((r.received for r in db.scalars(select(m.ReceiptLine).where(m.ReceiptLine.company_id == user.company_id,m.ReceiptLine.po_line_id == src.id))),D(0))
        pending = D(0)
        for other in db.scalars(select(m.Line).join(m.Document,m.Document.id == m.Line.document_id).where(m.Line.company_id == user.company_id,
            m.Line.source_line_id == src.id,m.Document.kind == 'asn',m.Document.status.in_(['in_transit','part_received']))):
            delivered = sum((r.received for r in db.scalars(select(m.ReceiptLine).where(m.ReceiptLine.company_id == user.company_id,m.ReceiptLine.asn_line_id == other.id))),D(0))
            pending += max(D(0),other.base_quantity-delivered)
        if value.quantity*src.factor > src.base_quantity-received-pending:fail(409,'asn_over_advice','This quantity is already advised or received. Refresh the outstanding PO quantity.')
        prepared.append((value,src))
    item = p.new(db,user,'asn',data,parent=po,status='in_transit',reference=data.tracking_reference);item.due_on = data.estimated_arrival
    item.data = {key:str(getattr(data,key)) for key in ('dispatch_on','estimated_arrival','carrier','tracking_reference')}
    item.data['location'] = 'Supplier dispatched'
    for value,src in prepared:p.line(db,user,item,p.line_product(db,src,user),p.own(db,master.Uom,src.uom_id,user),value.quantity,src.factor,source=src)
    po.status = 'in_transit';po.version += 1
    return p.finish(db,item,user,'asn.dispatched',data)


def track(db,item,data,user):
    check_version(item,data.version)
    if item.kind != 'asn' or item.status not in ('in_transit','part_received'):fail(409,'inbound_tracking_state','Update an open inbound dispatch.')
    item.due_on = data.estimated_arrival;item.data = {**item.data,'location':data.location,'estimated_arrival':str(data.estimated_arrival)}
    return p.finish(db,item,user,'asn.tracking_updated',data)


def invoice(db,data,user):
    for value in (data.freight,data.other_charges,data.declared_total):
        if value != p.money(db,user,value):fail(422,'commercial_money_precision','Use company currency precision for invoice totals and charges.')
    po = p.doc(db,data.purchase_order_id,user,'po');p.supplier(db,po.supplier_id,user)
    if po.status in ('draft','pending_approval',*p.VOID):fail(409,'invoice_po_not_approved','An invoice must reference an approved Purchase Order.')
    if data.invoice_date > p.day(db,user):fail(422,'future_invoice','Supplier invoice date cannot be in the future.')
    key = data.supplier_invoice_number.casefold()
    existing = db.scalar(select(m.Document).where(m.Document.company_id == user.company_id,m.Document.kind == 'invoice',m.Document.supplier_id == po.supplier_id,m.Document.external_key == key))
    sources = {r.id:r for r in p.rows(db,po)}
    if len(set(v.po_line_id for v in data.lines)) != len(data.lines):fail(422,'duplicate_invoice_line','Use each PO line once.')
    if existing:
        if data.version is None:fail(409,'duplicate_supplier_invoice','This supplier invoice number is already registered. Open it and revise the unapproved invoice with its current version.')
        check_version(existing,data.version)
        if existing.parent_id != po.id or existing.status not in ('received','held','rejected'):fail(409,'invoice_locked','Only an unapproved received/held/rejected invoice can be corrected.')
        p.event(db,user,existing,'invoice.previous_revision',data={'snapshot':p.output(db,existing,user) | {'history':[]}})
        from sqlalchemy import delete
        db.execute(delete(m.Line).where(m.Line.company_id == user.company_id,m.Line.document_id == existing.id))
        item = existing;item.status = 'received';item.note = data.note
    else:
        if data.version is not None:fail(409,'invoice_changed','Reload this supplier invoice before revision.')
        item = p.new(db,user,'invoice',data,parent=po,status='received',reference=data.supplier_invoice_number,external_key=key)
    for value in data.lines:
        src = sources.get(value.po_line_id)
        if not src:fail(422,'invoice_po_line','Use lines belonging to this Purchase Order.')
        p.line(db,user,item,p.line_product(db,src,user),p.own(db,master.Uom,src.uom_id,user),value.quantity,src.factor,source=src,
            unit_price=value.unit_price,discount=value.discount_percent,tax=value.tax_rate)
    net = sum((r.net_amount for r in p.rows(db,item)),D(0));tax = sum((r.tax_amount for r in p.rows(db,item)),D(0))
    charges_tax = p.money(db,user,(data.freight+data.other_charges)*data.charges_tax_rate/100)
    item.total_amount = net+tax+p.money(db,user,data.freight)+p.money(db,user,data.other_charges)+charges_tax
    if item.total_amount > D('999999999999'):fail(422,'procurement_amount_limit','This invoice exceeds the supported amount limit.')
    item.due_on = data.invoice_date+timedelta(days=po.data['payment_term_days'])
    item.data = {key:str(getattr(data,key)) for key in ('invoice_date','declared_total','freight','other_charges','charges_tax_rate')}
    item.data.update(net_amount=str(net),tax_amount=str(tax),charges_tax=str(charges_tax),payment_balance=str(item.total_amount),match_status='unchecked')
    item.data['match_result'] = match_result(db,item,user)
    return p.finish(db,item,user,'invoice.received',data)


def match_result(db,item,user):
    po = p.doc(db,item.parent_id,user,'po');reasons = [];evidence = []
    if po.status in ('draft','pending_approval',*p.VOID):reasons.append('purchase_order_not_approved')
    if item.currency != po.currency:reasons.append('currency_mismatch')
    if p.money(db,user,D(item.data['declared_total'])) != item.total_amount:reasons.append('declared_total_mismatch')
    if D(item.data['charges_tax_rate']) != D(po.data['charges_tax_rate']):reasons.append('charges_tax_rate_mismatch')
    other_invoices = [r for r in p.children(db,po,'invoice') if r.id != item.id and r.status in p.INVOICE_CLAIM+('pending_approval',)]
    others = [line for other in other_invoices for line in p.rows(db,other)]
    for line in p.rows(db,item):
        src = p.own(db,m.Line,line.source_line_id,user)
        receipts = list(db.scalars(select(m.ReceiptLine).where(m.ReceiptLine.company_id == user.company_id,m.ReceiptLine.po_line_id == src.id)))
        accepted = sum((r.accepted for r in receipts),D(0))
        nonstock=src.data.get('item_type') in ('service','non_stock_goods')
        acceptances=[]
        if nonstock:
            acceptances=list(db.scalars(select(m.NonStockAcceptance).where(m.NonStockAcceptance.company_id==user.company_id,m.NonStockAcceptance.po_line_id==src.id)))
            accepted=sum((r.quantity for r in acceptances),D(0))
        used = sum((r.base_quantity for r in others if r.source_line_id == src.id),D(0))
        if line.base_quantity > accepted-used:reasons.append('accepted_service_or_nonstock_quantity_exceeded' if nonstock else 'accepted_grn_quantity_exceeded')
        if line.base_quantity+used > src.base_quantity:reasons.append('po_quantity_exceeded')
        if (line.unit_price,line.discount_percent,line.tax_rate,line.factor,line.uom_id) != (src.unit_price,src.discount_percent,src.tax_rate,src.factor,src.uom_id):reasons.append('po_price_or_tax_variance')
        evidence.append({'po_line_id':str(src.id),'invoice_base_quantity':str(line.base_quantity),'accepted_base_quantity':str(accepted),
            'previously_claimed_base_quantity':str(used),'grn_ids':sorted({str(r.grn_id) for r in receipts}),'receipt_basis':'independent_acceptance' if nonstock else 'qc_grn','acceptance_ids':[str(r.id) for r in acceptances]})
    for key in ('freight','other_charges'):
        used = sum((D(other.data[key]) for other in other_invoices),D(0))
        if D(item.data[key])+used > D(po.data[key]):reasons.append(key+'_exceeds_purchase_order')
    return {'matched':not reasons,'reasons':sorted(set(reasons)),'checked_at':p.utcnow().isoformat(),'purchase_order_id':str(po.id),'lines':evidence,'tolerance':'zero'}


def match(db,item,data,user):
    check_version(item,data.version)
    if item.kind != 'invoice' or item.status not in ('received','held','matched'):fail(409,'invoice_match_state','Recheck a received or held supplier invoice.')
    result = match_result(db,item,user);item.status = 'matched' if result['matched'] else 'held'
    item.data = {**item.data,'match_result':result,'match_status':'matched' if result['matched'] else 'held'}
    return p.finish(db,item,user,'invoice.matched' if result['matched'] else 'invoice.held',data)


def submit_invoice(db,item,data,user):
    check_version(item,data.version)
    if item.kind != 'invoice' or item.status != 'matched' or not match_result(db,item,user)['matched']:fail(409,'invoice_match_required','Complete a valid three-way match before requesting invoice approval.')
    item.status = 'pending_approval';return p.finish(db,item,user,'invoice.submitted',data)


def payment(db,data,user):
    from app.finance.posting import control,period
    if control(db,user,False):period(db,user,data.paid_on)
    p.note(data);invoice = p.doc(db,data.invoice_id,user,'invoice');p.supplier(db,invoice.supplier_id,user)
    if invoice.status not in ('approved','part_paid') or not match_result(db,invoice,user)['matched']:fail(409,'invoice_not_payable','Pay only an approved invoice with a current three-way match.')
    if data.paid_on > p.day(db,user):fail(422,'future_payment','Record a completed settlement date, not a future bank instruction.')
    amount = p.money(db,user,data.amount)
    if amount != data.amount:fail(422,'payment_precision','Use the company currency rounding precision.')
    if amount > payable(db,invoice,True):fail(409,'payment_exceeds_balance','Posted and pending payments already cover this invoice balance.')
    key = data.method+':'+data.evidence_reference.casefold()
    if db.scalar(select(m.Document.id).where(m.Document.company_id == user.company_id,m.Document.kind == 'payment',m.Document.external_key == key,m.Document.status != 'rejected')):
        fail(409,'duplicate_payment_evidence','This payment evidence reference has already been recorded.')
    item = p.new(db,user,'payment',data,parent=invoice,status='pending_approval',reference=data.evidence_reference,external_key=key)
    item.total_amount = amount;item.due_on = data.paid_on
    item.data = {'paid_on':str(data.paid_on),'amount':str(amount),'method':data.method,'evidence_reference':data.evidence_reference,
        'source':'verified_external_settlement','bank_execution_requested':False,'general_ledger_posted':False}
    return p.finish(db,item,user,'payment.recorded_for_review',data)


def cancel(db,item,data,user):
    if item.kind in ('requisition','rfq'):
        from app.auctions.service import active_for
        if active_for(db,item.id if item.kind == 'requisition' else item.parent_id):
            fail(409,'auction_source_claimed','Cancel the linked auction before cancelling its source document.')
    check_version(item,data.version);p.note(data)
    if item.kind not in ('requisition','rfq','award','po','invoice','asn') or item.status in ('cancelled','paid','part_paid','received') and item.kind != 'invoice':fail(409,'procurement_cancellation_state','This document cannot be cancelled here.')
    from app.sales.common import permitted
    if item.kind in ('requisition','rfq','award','po') and item.status != 'draft' and not permitted(user,'srm.approve'):
        fail(403,'procurement_cancellation_permission','A procurement approver must withdraw an approved or distributed commitment.')
    if item.kind == 'po' and item.data.get('auction_award_id'):
        # The award, its BIDNET contract and this PO end together.
        from app.bidnet.commitment import on_po_cancelled
        on_po_cancelled(db,item,user)
    if item.kind == 'award':
        if item.data.get('auction_award_id'):fail(409,'auction_award_controlled','Auction awards retain their approved allocation; use the controlled auction workflow.')
        if p.children(db,item,'po'):fail(409,'award_po_exists','Cancel the unfulfilled PO before withdrawing its award.')
        quote = p.doc(db,uuid.UUID(item.data['quotation_id']),user,'quotation');quote.status = 'submitted';quote.version += 1
    if item.kind == 'invoice':
        if item.status in ('approved','part_paid','paid') or p.children(db,item,'payment'):fail(409,'invoice_reversal_required','Approved or settled invoices require a finance reversal workflow.')
    if item.kind == 'po':
        line_ids = [r.id for r in p.rows(db,item)]
        if db.scalar(select(m.ReceiptLine.id).where(m.ReceiptLine.company_id == user.company_id,m.ReceiptLine.po_line_id.in_(line_ids))) or db.scalar(select(m.NonStockAcceptance.id).where(m.NonStockAcceptance.company_id==user.company_id,m.NonStockAcceptance.po_line_id.in_(line_ids))) or p.children(db,item,'invoice') or p.children(db,item,'asn'):
            fail(409,'po_fulfilment_exists','A PO with dispatch, receipt or invoice history requires a procurement exception workflow.')
    if item.kind == 'asn':
        line_ids = [r.id for r in p.rows(db,item)]
        if db.scalar(select(m.ReceiptLine.id).where(m.ReceiptLine.company_id == user.company_id,m.ReceiptLine.asn_line_id.in_(line_ids))):fail(409,'asn_receipt_exists','An ASN with receipts cannot be cancelled.')
    if item.kind=='requisition' and any(row.status not in p.VOID for row in p.children(db,item,'po')):fail(409,'requisition_po_exists','Resolve the linked repeat-source PO before cancelling the requisition.')
    if item.kind in ('rfq','requisition'):
        if any(r.status not in p.VOID for r in p.children(db,item,'rfq' if item.kind == 'requisition' else 'award')):
            fail(409,'procurement_children_exist','Resolve downstream sourcing/award documents before cancellation.')
    item.status = 'cancelled';return p.finish(db,item,user,item.kind+'.cancelled',data)


def payable(db,item,include_pending=False):
    from app.finance.service import ap_remaining
    return ap_remaining(db,item,include_pending)


def accept_nonstock(db,item,data,user):
    check_version(item,data.version)
    if item.kind!='po' or item.status not in ('approved','acknowledged','in_transit','part_received'):
        fail(409,'nonstock_acceptance_state','Accept work against an approved, open purchase order.')
    line=p.own(db,m.Line,data.po_line_id,user)
    if line.document_id!=item.id or line.data.get('item_type') not in ('service','non_stock_goods'):
        fail(422,'nonstock_line_required','Select a non-stock goods or service line from this PO.')
    if data.accepted_on>p.day(db,user):fail(422,'future_acceptance','Record completed acceptance, not a future date.')
    if item.created_by==user.id:fail(403,'acceptance_self_review','A different authorized receiver must verify completed work.')
    p.precision(db,p.own(db,master.Uom,line.base_uom_id,user),data.quantity)
    already=sum((r.quantity for r in db.scalars(select(m.NonStockAcceptance).where(m.NonStockAcceptance.company_id==user.company_id,m.NonStockAcceptance.po_line_id==line.id))),D(0))
    if already+data.quantity>line.base_quantity:fail(409,'acceptance_exceeds_order','Accepted scope/quantity exceeds this PO line.')
    row=m.NonStockAcceptance(company_id=user.company_id,po_line_id=line.id,quantity=data.quantity,accepted_by=user.id,evidence=data.note,accepted_on=data.accepted_on)
    db.add(row);db.flush()
    from .receiving import update_receipt_status
    update_receipt_status(db,item,user)
    return p.finish(db,item,user,'nonstock.accepted',data)
