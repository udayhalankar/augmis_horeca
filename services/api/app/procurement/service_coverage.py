"""Contract coverage creates ordinary requisitions; it never creates stock."""
import hashlib
import uuid
from datetime import timedelta
from decimal import Decimal as D
from sqlalchemy import select
from app.core.security import fail
from app.db.models import User
from app.masters import models as master
from app.masters.service import allocate_number
from app.sales import common as c
from . import common as p, models as m, schemas, sourcing
from .replenishment import record, route_generated


def period(policy,today):
    if policy.trigger_basis=='entitlement':
        if policy.remaining_entitlement is None:return None,None
        if policy.remaining_entitlement>policy.minimum_entitlement:
            if policy.last_token:
                policy.cycle_number+=1;policy.last_token=''
            return None,None
        return 'entitlement:'+str(policy.cycle_number),today+timedelta(days=policy.lead_time_days)
    if policy.trigger_basis=='expiry':
        due=policy.covered_until+timedelta(days=1) if policy.covered_until else None
    else:
        due=policy.first_due_on
        if due and today>due:
            due+=timedelta(days=((today-due).days//policy.cycle_days)*policy.cycle_days)
    if not due or today<due-timedelta(days=policy.lead_time_days):return None,due
    contract=hashlib.sha256(policy.contract_reference.encode()).hexdigest()[:16]
    return policy.trigger_basis+':'+due.isoformat()+':'+contract,due


def evaluate_company(db,user,warehouse_id=None,policy_id=None):
    if db.info.get('replenishing'):return
    c.lock(db,user)
    stmt=select(master.ServiceCoveragePolicy).where(master.ServiceCoveragePolicy.company_id==user.company_id)
    if warehouse_id:stmt=stmt.where(master.ServiceCoveragePolicy.warehouse_id==warehouse_id)
    if policy_id:stmt=stmt.where(master.ServiceCoveragePolicy.id==policy_id)
    for policy in db.scalars(stmt):evaluate(db,user,policy)


def evaluate(db,user,policy):
    product=p.own(db,master.Product,policy.product_id,user);warehouse=p.own(db,master.Warehouse,policy.warehouse_id,user)
    evidence={'policy_source':'service_coverage','policy_id':policy.id,'policy_version':policy.version,'trigger_basis':policy.trigger_basis,'contract_reference':policy.contract_reference,'budget_reference':policy.budget_reference,'quantity':policy.quantity}
    if not policy.is_active or not policy.auto_renew or not warehouse.is_active or not product.is_active or product.item_type!='service' or not product.in_catalogue or product.catalogue_status!='approved' or not product.procurement_eligible:
        return record(db,user,product,warehouse,'disabled','Automatic service renewal is disabled or ineligible.',evidence)
    token,due=period(policy,p.day(db,user));evidence.update(period=token,needed_on=due)
    if not token:return record(db,user,product,warehouse,'above_threshold','Service coverage is not due for renewal.',evidence)
    # A previous unfulfilled cycle still covers demand, even across calendar dates.
    requests=list(db.scalars(select(m.Requirement).where(m.Requirement.company_id==user.company_id,m.Requirement.reason=='service_coverage',m.Requirement.data['service_policy_id'].as_string()==str(policy.id))))
    requirement=None
    for req in requests:
        gross,claimed,free=sourcing.commitment(db,req,user)
        docs=list(db.scalars(select(m.Document).join(m.Line,m.Line.document_id==m.Document.id).where(m.Line.requirement_id==req.id,m.Document.company_id==user.company_id,m.Document.kind=='requisition')))
        rejected=any(doc.status=='rejected' and doc.data.get('calculation',{}).get('policy_version')==policy.version for doc in docs)
        if rejected and req.data.get('period')==token:return record(db,user,product,warehouse,'approval_rejected','Review the rejected service renewal and revise its policy before regeneration.',evidence)
        if claimed>0:
            evidence['commitments']=[{'kind':'requisition','reference':doc.code,'status':doc.status,'base_quantity':str(claimed)} for doc in docs if doc.status not in p.VOID]
            return record(db,user,product,warehouse,'covered','An existing request/order already covers this service renewal.',evidence)
        if req.data.get('period')==token:
            if not gross:return record(db,user,product,warehouse,'covered','This service period has already been accepted. Update contract coverage before the next renewal.',evidence)
            requirement=req
    reasons=[];buyer=db.get(User,policy.buyer_id) if policy.buyer_id else None
    if not buyer or buyer.company_id!=user.company_id or not buyer.is_active or not c.permitted(buyer,'srm.write'):
        buyer=user;reasons.append('Configure an active purchasing buyer.')
    if product.standard_cost<=0:reasons.append('Configure a positive service cost.')
    if policy.preferred_supplier_id:
        from fastapi import HTTPException
        try:p.supplier(db,policy.preferred_supplier_id,user,new_business=True)
        except HTTPException:reasons.append('The preferred supplier is not eligible for new business.')
    p.precision(db,p.own(db,master.Uom,product.uom_id,user),D(policy.quantity))
    if not requirement:
        code=allocate_number(db,user.company_id,'PURCHASE_REQUIREMENT','REQ')
        requirement=m.Requirement(company_id=user.company_id,product_id=product.id,warehouse_id=warehouse.id,uom_id=product.uom_id,source_key='service:'+str(policy.id)+':'+token,reason='service_coverage',quantity=policy.quantity,status='open',code=code,needed_on=max(due,p.day(db,user)),note=policy.purpose,created_by=buyer.id,data=c.encode({'service_policy_id':policy.id,'period':token,'purpose':policy.purpose,'budget_reference':policy.budget_reference,'service_scope':policy.service_scope,'contract_reference':policy.contract_reference}))
        db.add(requirement);db.flush()
    free=sourcing.commitment(db,requirement,user)[2]
    db.info['replenishing']=True
    try:
        result=sourcing.requisition(db,schemas.Requisition(command_id=uuid.uuid4(),needed_on=max(due,p.day(db,user)),note='Automatic service coverage renewal',lines=[{'requirement_id':requirement.id,'quantity':free}]),buyer)
        item=p.doc(db,result['id'],buyer,'requisition');item.data=c.encode({**item.data,'automatic_service':True,'service_policy_id':policy.id,'buyer_id':buyer.id,'calculation':evidence})
        route_generated(db,user,item,buyer,evidence,reasons)
        policy.last_token=token;policy.last_request_id=item.id
        return record(db,user,product,warehouse,'draft_exception' if reasons else 'submitted','; '.join(reasons) or 'Service renewal submitted for independent approval; no stock movement.',evidence)
    finally:db.info.pop('replenishing',None)


def validate_draft(db,item,user):
    policy=p.own(db,master.ServiceCoveragePolicy,uuid.UUID(item.data['service_policy_id']),user)
    product=p.product(db,policy.product_id,user);buyer=db.get(User,policy.buyer_id) if policy.buyer_id else None
    token,_=period(policy,p.day(db,user))
    if not policy.is_active or not policy.auto_renew or not token or product.item_type!='service' or not p.own(db,master.Warehouse,policy.warehouse_id,user).is_active:
        fail(409,'service_policy_disabled','Review or cancel this obsolete service renewal.')
    if item.data['calculation'].get('period')!=token:fail(409,'service_period_changed','The service period changed. Cancel and regenerate the request.')
    if not buyer or buyer.company_id!=user.company_id or not buyer.is_active or not c.permitted(buyer,'srm.write'):fail(409,'automatic_buyer_missing','Configure an active purchasing buyer.')
    if policy.preferred_supplier_id:p.supplier(db,policy.preferred_supplier_id,user,new_business=True)
    if product.standard_cost<=0:fail(409,'automatic_cost_missing','Configure a positive service cost.')
    for line in p.rows(db,item):
        line.unit_price=product.standard_cost;line.net_amount=p.money(db,user,line.quantity*line.unit_price);line.tax_rate=product.gst_rate if p.settings(db,user).gst_enabled else D(0);line.tax_amount=p.money(db,user,line.net_amount*line.tax_rate/100)
    item.total_amount=sum((line.net_amount+line.tax_amount for line in p.rows(db,item)),D(0))
    item.data={**item.data,'buyer_id':str(buyer.id),'exception_reasons':[]}
