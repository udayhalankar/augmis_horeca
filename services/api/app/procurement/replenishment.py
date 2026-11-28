"""Inclusive, company-serialized replenishment through canonical requisitions."""
from datetime import timedelta
from decimal import Decimal as D, ROUND_CEILING
import uuid
from sqlalchemy import select,or_
from app.db.models import User, utcnow
from app.masters import models as master
from app.sales import common as c
from . import common as p, models as m, sourcing, schemas
from .requirements import reconcile_stock

FIELDS=('auto_replenish','reorder_level','safety_stock','target_stock','purchase_pack','minimum_purchase','lead_time_days','buyer_id','preferred_supplier_id','supplier_required')


def effective(db,user,product,warehouse):
    override=db.scalar(select(master.ReplenishmentPolicy).where(master.ReplenishmentPolicy.company_id==user.company_id,master.ReplenishmentPolicy.product_id==product.id,master.ReplenishmentPolicy.warehouse_id==warehouse.id,master.ReplenishmentPolicy.is_active))
    source=override or product
    return source,{key:getattr(source,key) for key in FIELDS}


def coverage(db,user,product,warehouse):
    """Count a commitment once along PR→PO→receipt; never add ASN on top of PO."""
    docs={row.id:row for row in db.scalars(select(m.Document).join(m.Line,m.Line.document_id==m.Document.id).where(m.Document.company_id==user.company_id,m.Document.warehouse_id==warehouse.id,m.Line.product_id==product.id,m.Document.kind.in_(['requisition','po'])).distinct())}
    lines=list(db.scalars(select(m.Line).where(m.Line.company_id==user.company_id,m.Line.product_id==product.id,m.Line.document_id.in_(list(docs)))))
    pos=[line for line in lines if docs[line.document_id].kind=='po']
    parents={po.id:sourcing.po_ancestry(db,po) for po in pos}
    total=D(0);details=[]
    for line in lines:
        doc=docs[line.document_id]
        if doc.kind!='requisition' or doc.status in p.VOID:continue
        linked=[po for po in pos if parents[po.id] and parents[po.id].id==line.id]
        qty=max(D(0),line.base_quantity-sum((po.base_quantity for po in linked),D(0)))
        total+=qty
        if qty:details.append({'kind':'requisition','reference':doc.code,'status':doc.status,'base_quantity':str(qty),'due_on':str(doc.due_on),'late':bool(doc.due_on and doc.due_on<p.day(db,user))})
    for line in pos:
        doc=docs[line.document_id]
        if doc.status in p.VOID:continue
        receipts=list(db.scalars(select(m.ReceiptLine).where(m.ReceiptLine.company_id==user.company_id,m.ReceiptLine.po_line_id==line.id)))
        received=sum((r.received for r in receipts),D(0))
        # Hold, rejection and damage do not cover usable supply. Accepted/uninspected
        # quantities awaiting putaway remain supply, distinct from physical available.
        pending=sum((max(D(0),r.received-r.damaged-r.rejected-r.hold-r.putaway) for r in receipts),D(0))
        qty=max(D(0),line.base_quantity-received)+pending
        total+=qty
        if qty:details.append({'kind':'purchase_order','reference':doc.code,'status':doc.status,'base_quantity':str(qty),'due_on':str(doc.due_on),'late':bool(doc.due_on and doc.due_on<p.day(db,user)),'pending_quality_or_putaway':str(pending)})
    return total,details


def record(db,user,product,warehouse,state,reason,evidence):
    row=db.scalar(select(m.ReplenishmentEvaluation).where(m.ReplenishmentEvaluation.company_id==user.company_id,m.ReplenishmentEvaluation.product_id==product.id,m.ReplenishmentEvaluation.warehouse_id==warehouse.id))
    if not row:row=m.ReplenishmentEvaluation(company_id=user.company_id,product_id=product.id,warehouse_id=warehouse.id);db.add(row)
    row.state=state;row.reason=reason;row.evidence=c.encode(evidence);row.evaluated_at=utcnow();db.flush()
    from app.work.service import resolve_integration_task
    states=('configuration_error','draft_exception','delayed_supply','surplus_review','approval_rejected')
    for old in states:
        if old!=state:resolve_integration_task(db,user,'replenishment:'+str(row.id)+':'+old)
    if state in states:
        from app.work.service import integration_task
        integration_task(db,user,'replenishment:'+str(row.id)+':'+state,'Replenishment: '+product.code,reason,'/procurement?section=replenishment','srm.internal')
    return row


def evaluate(db,user,product,warehouse,available,unmet):
    source,policy=effective(db,user,product,warehouse)
    evidence={**policy,'policy_source':'warehouse_override' if source is not product else 'product_default','policy_id':source.id,'policy_version':source.version,'available':available,'unreserved_firm_demand':unmet,'generation_source':'stock_or_policy_change','triggered_by':user.id}
    if not policy['auto_replenish'] or (source is product and not warehouse.replenishment_enabled) or product.item_type!='stock_goods' or not product.is_active or not warehouse.is_active or not product.in_catalogue or product.catalogue_status!='approved' or not product.procurement_eligible:
        return record(db,user,product,warehouse,'disabled','Automatic physical replenishment is disabled or this item/site is ineligible.',evidence)
    if policy['reorder_level']<policy['safety_stock'] or policy['target_stock']<=max(policy['reorder_level'],policy['safety_stock']) or policy['purchase_pack']<=0 or policy['minimum_purchase']<=0:
        return record(db,user,product,warehouse,'configuration_error','Reorder level must cover safety stock; target stock must exceed both. Purchase packs and minimum order must be positive.',evidence)
    cover,detail=coverage(db,user,product,warehouse);evidence.update(coverage=cover,commitments=detail)
    trigger=available<=policy['reorder_level'] or unmet>available
    gross=max(D(0),policy['target_stock']+unmet-available) if trigger else D(0)
    requirement=reconcile_stock(db,user,warehouse.id,product.id,gross)
    needed=max(D(0),gross-cover);evidence.update(triggered=trigger,gross_requirement=gross,uncovered=needed)
    if not needed:
        late=any(r['late'] for r in detail)
        allowance=D(0)
        for line,doc in db.execute(select(m.Line,m.Document).join(m.Document,m.Document.id==m.Line.document_id).where(m.Line.company_id==user.company_id,m.Line.product_id==product.id,m.Document.warehouse_id==warehouse.id,m.Document.kind=='requisition',m.Document.status.notin_(p.VOID))):
            calc=doc.data.get('calculation',{})
            allowance+=max(D(0),D(str(calc.get('base_quantity',0)))-D(str(calc.get('uncovered',0))))
        evidence['rounding_allowance']=allowance
        if cover>gross+allowance:
            return record(db,user,product,warehouse,'surplus_review','Existing commitments exceed the current need. Buyer must review and audit any cancellation; approved documents are preserved.',evidence)
        return record(db,user,product,warehouse,'delayed_supply' if late else 'covered' if trigger else 'above_threshold','Existing supply is late; buyer must expedite, reschedule or explicitly cancel it before replacement sourcing.' if late else 'No uncovered positive quantity.',evidence)
    rejected=db.scalars(select(m.Document).join(m.Line,m.Line.document_id==m.Document.id).where(m.Document.company_id==user.company_id,m.Document.warehouse_id==warehouse.id,m.Document.kind=='requisition',m.Document.status=='rejected',m.Line.product_id==product.id))
    if any(str(row.data.get('calculation',{}).get('policy_id'))==str(source.id) and row.data.get('calculation',{}).get('policy_version')==source.version for row in rejected):
        return record(db,user,product,warehouse,'approval_rejected','An approver rejected replenishment under this policy revision. Review and revise the policy before generating another automatic request.',evidence)
    uom=p.own(db,master.Uom,product.purchase_uom_id,user);base=p.own(db,master.Uom,product.uom_id,user)
    factor=product.conversion_factor;quantum=D(1).scaleb(-uom.decimal_places)
    pack=policy['purchase_pack']
    purchase=max(needed/factor,policy['minimum_purchase'])
    # Round to both the configured pack and purchase precision, with exact multiples.
    from math import gcd,lcm
    from fractions import Fraction
    step_fraction=Fraction(pack)
    for value in (Fraction(quantum),Fraction(D(1).scaleb(-base.decimal_places))/Fraction(factor)):
        step_fraction=Fraction(lcm(step_fraction.numerator,value.numerator),gcd(step_fraction.denominator,value.denominator))
    step=D(step_fraction.numerator)/D(step_fraction.denominator)
    purchase=(purchase/step).to_integral_value(rounding=ROUND_CEILING)*step
    quantity=purchase*factor
    if quantity!=quantity.quantize(D(1).scaleb(-base.decimal_places)):
        return record(db,user,product,warehouse,'configuration_error','Purchase pack conversion is incompatible with the base UOM precision.',evidence)
    buyer=db.get(User,policy['buyer_id']) if policy['buyer_id'] else None
    reasons=[]
    if product.standard_cost<=0:reasons.append('Configure a positive standard cost before automatic approval routing.')
    if not buyer or buyer.company_id!=user.company_id or not buyer.is_active or not c.permitted(buyer,'srm.write'):
        buyer=user;reasons.append('Configure an active purchasing buyer.')
    if policy['supplier_required'] and not policy['preferred_supplier_id']:reasons.append('A preferred supplier is required by this policy.')
    if policy['preferred_supplier_id']:
        from app.onboarding.service import require_eligible
        supplier=p.own(db,master.Supplier,policy['preferred_supplier_id'],user)
        from fastapi import HTTPException
        try:require_eligible(db,supplier)
        except HTTPException:reasons.append('The preferred supplier is not eligible for new business.')
    evidence.update(base_quantity=quantity,purchase_quantity=purchase,purchase_uom_id=uom.id,base_uom_id=base.id,factor=factor,needed_on=p.day(db,user)+timedelta(days=policy['lead_time_days']))
    row=p.own(db,m.Requirement,requirement['requirement_id'],user);row.data=c.encode({'automatic':True,'calculation':evidence});row.needed_on=evidence['needed_on']
    # A rounded pack can legitimately exceed the unrounded target requirement.
    row.quantity=max(row.quantity,cover+quantity);db.flush()
    db.info['replenishing']=True
    try:
        data=schemas.Requisition(command_id=uuid.uuid4(),needed_on=row.needed_on,note='Automatic catalogue replenishment',lines=[{'requirement_id':row.id,'quantity':quantity}])
        result=sourcing.requisition(db,data,buyer);item=p.doc(db,result['id'],buyer,'requisition')
        item.data=c.encode({**item.data,'automatic':True,'buyer_id':buyer.id,'calculation':evidence})
        route_generated(db,user,item,buyer,evidence,reasons)
        return record(db,user,product,warehouse,'draft_exception' if reasons else 'submitted','; '.join(reasons) or 'Requisition submitted for independent approval.',evidence)
    finally:db.info.pop('replenishing',None)


def sweep_company(db,user):
    c.lock(db,user)
    from app.wms.service import refresh_requirements
    policy_sites=select(master.ReplenishmentPolicy.warehouse_id).where(master.ReplenishmentPolicy.company_id==user.company_id,master.ReplenishmentPolicy.is_active,master.ReplenishmentPolicy.auto_replenish)
    prior_sites=select(m.ReplenishmentEvaluation.warehouse_id).where(m.ReplenishmentEvaluation.company_id==user.company_id,m.ReplenishmentEvaluation.state!='disabled')
    for warehouse in db.scalars(select(master.Warehouse).where(master.Warehouse.company_id==user.company_id,master.Warehouse.is_active,or_(master.Warehouse.replenishment_enabled,master.Warehouse.id.in_(policy_sites),master.Warehouse.id.in_(prior_sites)))):
        refresh_requirements(db,user,warehouse.id)
    from .service_coverage import evaluate_company
    evaluate_company(db,user)
    return {'evaluated':True}


def validate_draft(db,item,user):
    """An explicit submit may repair draft metadata, never bypass unresolved controls."""
    from app.core.security import fail
    lines=p.rows(db,item)
    if len(lines)!=1 or not lines[0].product_id:fail(409,'automatic_draft_invalid','Review this automatic request with the buyer.')
    line=lines[0];product=p.product(db,line.product_id,user);warehouse=p.own(db,master.Warehouse,item.warehouse_id,user)
    source,policy=effective(db,user,product,warehouse)
    if not policy['auto_replenish'] or not warehouse.is_active or (source is product and not warehouse.replenishment_enabled):
        fail(409,'automatic_policy_disabled','Replenishment is disabled. Cancel this draft with an audited reason.')
    if policy['target_stock']<=max(policy['reorder_level'],policy['safety_stock']) or policy['reorder_level']<policy['safety_stock']:
        fail(409,'automatic_policy_incomplete','Correct the replenishment target/reorder/safety policy before submitting.')
    buyer=p.own(db,User,policy['buyer_id'],user) if policy['buyer_id'] else None
    if not buyer or not buyer.is_active or not c.permitted(buyer,'srm.write'):fail(409,'automatic_buyer_missing','Configure an active purchasing buyer before submitting this draft.')
    if policy['supplier_required'] and not policy['preferred_supplier_id']:fail(409,'automatic_supplier_missing','Configure the required supplier before submitting.')
    if policy['preferred_supplier_id']:p.supplier(db,policy['preferred_supplier_id'],user,new_business=True)
    if product.standard_cost<=0:fail(409,'automatic_cost_missing','Configure a positive standard cost before submitting; the draft estimate will be refreshed.')
    from app.wms.service import refresh_requirements
    refresh_requirements(db,user,warehouse.id,product.id)
    requirement=p.own(db,m.Requirement,line.requirement_id,user)
    covered,_=coverage(db,user,product,warehouse)
    need=max(D(0),requirement.quantity-max(D(0),covered-line.base_quantity))
    if need<=0 or requirement.status!='open':fail(409,'automatic_draft_surplus','This draft is no longer needed. Cancel it with a reason instead of issuing surplus supply.')
    purchase=line.base_quantity/product.conversion_factor
    if purchase<policy['minimum_purchase'] or purchase%policy['purchase_pack']!=0:
        fail(409,'automatic_pack_changed','The current draft no longer meets purchase pack/minimum rules. Cancel and regenerate it.')
    line.unit_price=product.standard_cost;line.net_amount=p.money(db,user,line.quantity*line.unit_price);line.tax_rate=product.gst_rate if p.settings(db,user).gst_enabled else D(0);line.tax_amount=p.money(db,user,line.net_amount*line.tax_rate/100)
    item.total_amount=line.net_amount+line.tax_amount
    item.data={**item.data,'buyer_id':str(buyer.id),'exception_reasons':[],'calculation':{**item.data.get('calculation',{}),'policy_id':str(source.id),'policy_version':source.version,'buyer_id':str(buyer.id)}}


def route_generated(db,user,item,buyer,evidence,reasons):
    if not reasons:
        item.status='pending_approval';item.version+=1;db.flush()
        from app.approvals.service import ensure,eligible
        approval=ensure(db,'procurement',item)
        reviewers=list(db.scalars(select(User).where(User.company_id==user.company_id,User.is_active)))
        if not approval or not any(eligible(db,approval,r) for r in reviewers):
            item.status='draft';item.version+=1;reasons.append('No independent approver matches the configured approval route.')
            if approval:approval.status='superseded';approval.version+=1
    item.data={**item.data,'exception_reasons':reasons}
    p.event(db,buyer,item,'requisition.auto_generated','; '.join(reasons) or 'Submitted to the common approval inbox.',evidence)
    from app.work.service import notice
    notice(db,user.company_id,buyer,'auto-pr:'+str(item.id),'Generated '+item.code,'; '.join(reasons) or 'Replenishment requisition awaits independent approval.','/procurement?section=requisitions','srm.internal',email=False)
    evidence['requisition_id']=item.id;evidence['requisition_code']=item.code
