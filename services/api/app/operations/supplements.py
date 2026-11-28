"""Actionable queues supplement the common, permission-scoped reporting facts."""
from datetime import timedelta
from decimal import Decimal as D
from zoneinfo import ZoneInfo
from sqlalchemy import select
from app.db.models import User, utcnow
from app.admin.models import CompanySettings
from app.sales import common as c, models as sales
from app.masters import models as master
from app.procurement import models as buy
from app.crm import models as crm, service as crm_service
from app.work import models as work, service as tasks
from app.approvals import models as approval, service as approvals
from app.wms import models as stock
from app.logistics import models as logistics
from . import storage


def build(report):
    db,user,f,view=report.db,report.user,report.filters,report.view
    cache={}
    def own(model):
        if model not in cache:cache[model]=list(db.scalars(select(model).where(model.company_id==user.company_id)))
        return cache[model]
    people={r.id:r for r in own(User)};customers={r.id:r for r in own(master.Customer)}
    tz=ZoneInfo(db.get(CompanySettings,user.company_id).timezone)
    def keep(row):
        date=row.get('created_at')
        if date and ((f.starts_on and date.astimezone(tz).date()<f.starts_on) or (f.ends_on and date.astimezone(tz).date()>f.ends_on)):return False
        if view=='personal' and str(row.get('owner_id'))!=str(user.id):return False
        for key in ('territory_id','customer_id','supplier_id','warehouse_id','executive_id','product_id'):
            value=getattr(f,key)
            actual=row.get('owner_id' if key=='executive_id' else key)
            if value:
                if isinstance(actual,(list,set,tuple)):
                    if str(value) not in {str(r) for r in actual}:return False
                elif str(value)!=str(actual):return False
        if f.role_id:
            person=people.get(row.get('owner_id'))
            if not person or not any(r.id==f.role_id for r in person.roles):return False
        return True
    def row(source,path,owner=None,**extra):
        return {'id':source.id,'reference':getattr(source,'code',None) or getattr(source,'title',None) or str(source.id),'status':getattr(source,'status','recorded'),'created_at':source.created_at,'owner_id':owner,'owner':people[owner].full_name if owner in people else 'Unassigned','age_hours':round((utcnow()-source.created_at).total_seconds()/3600,2),'path':path,**extra}
    def add(key,label,rows,value=None,unit='count',basis='Current authorized queue; age is since source creation, not an invented stage entry time.'):
        selected=[r for r in rows if keep(r)]
        report.add(key,label,selected,value if value is not None else len(selected),unit,basis)
    if c.permitted(user,'work.view'):
        rows=[row(r,r.source_path or '/work',r.assigned_to or r.created_by,due_at=r.due_at,next_action=r.description,kind=r.kind) for r in own(work.Task) if r.status in tasks.ACTIVE and tasks.visible(r,user,db)]
        add('queue:tasks','Actionable exceptions and tasks',rows)
        add('queue:overdue','Overdue tasks',[r for r in rows if r['due_at']<utcnow()])
    if c.permitted(user,'approvals.view'):
        rows=[row(r,'/approvals',r.requested_by,due_at=r.due_at,type=r.approval_type,next_action='Review approval level '+str(r.level+1)) for r in own(approval.Request) if r.status in ('pending','clarification') and approvals.visible(r,user)]
        add('queue:approvals','Approvals awaiting action',rows)
    if view in ('enterprise','sales','personal') and c.permitted(user,'sales.view'):
        orders=list(db.scalars(c.query(sales.SalesOrder,user)))
        rows=[row(r,'/operations?view=sales&record='+str(r.id),r.executive_id,customer_id=r.customer_id,territory_id=customers[r.customer_id].territory_id,next_action='Resolve commercial or credit release',commercial_status=r.commercial_status,credit_status=r.credit_status) for r in orders if r.commercial_status in ('pending_approval','rejected') or r.credit_status in ('hold','blocked','pending_approval')]
        add('queue:commercial','Commercial / credit holds',rows)
        if c.permitted(user,'crm.view'):
            plans=[row(r,'/crm',r.executive_id,customer_id=r.customer_id,territory_id=customers[r.customer_id].territory_id if r.customer_id else None,due_on=r.work_date,next_action=r.title,kind=r.kind) for r in db.scalars(crm_service.query_for(db,crm.WorkPlan,user)) if r.status=='planned']
            add('queue:followups','Planned visits and follow-ups',plans)
            targets=[r for r in db.scalars(crm_service.query_for(db,crm.SalesTarget,user)) if (not f.starts_on or r.ends_on>=f.starts_on) and (not f.ends_on or r.starts_on<=f.ends_on)]
            for target in targets:
                if f.customer_id or f.product_id or f.supplier_id or f.warehouse_id:continue
                basis=row(target,'/crm',target.executive_id,territory_id=target.territory_id)
                if not keep(basis):continue
                selected=[o for o in orders if o.status!='cancelled' and o.confirmed_at and target.starts_on<=o.confirmed_at.astimezone(tz).date()<=target.ends_on and (o.executive_id==target.executive_id if target.scope=='executive' else customers[o.customer_id].territory_id==target.territory_id)]
                settings=db.get(CompanySettings,user.company_id)
                amount=sum((o.total_amount for o in selected if o.currency==settings.currency),D(0))
                evidence=[row(o,'/operations?view=sales&record='+str(o.id),o.executive_id,value=o.total_amount,currency=o.currency) for o in selected]
                report.add('target:'+str(target.id),'Booked sales / target '+str(target.sales_target)+' '+settings.currency+' ('+str(target.starts_on)+' to '+str(target.ends_on)+')',evidence,amount,'money','Confirmed non-cancelled orders including tax and delivery, in company currency, during the full target period. Targets are never silently prorated.')
    if view in ('enterprise','procurement','supply_chain','personal') and c.permitted(user,'srm.internal'):
        rows=[row(r,'/procurement/purchasing?section=requirements',r.created_by,warehouse_id=r.warehouse_id,product_id=r.product_id,demand_source=r.reason,due_on=r.needed_on,next_action='Review demand and authorized requisition') for r in own(buy.Requirement) if r.status not in ('fulfilled','cancelled','closed')]
        add('queue:demand','Unfulfilled procurement demand',rows)
        for kind,label in [('requisition','Requisitions'),('po','Purchase orders'),('invoice','Supplier invoice matching')]:
            rows=[]
            for doc in own(buy.Document):
                if doc.kind!=kind or doc.status in ('cancelled','rejected','paid','received'):continue
                product_ids={r.product_id for r in own(buy.Line) if r.document_id==doc.id}
                rows.append(row(doc,'/operations?view=purchasing&record='+str(doc.id) if kind=='po' else '/procurement/purchasing',doc.created_by,supplier_id=doc.supplier_id,warehouse_id=doc.warehouse_id,product_id=product_ids,due_on=doc.due_on,value=doc.total_amount,currency=doc.currency,next_action='Review '+doc.status.replace('_',' ')))
            add('queue:'+kind,label+' awaiting completion',rows)
            if kind=='po':add('queue:late-po','Late purchase orders',[r for r in rows if r['due_on'] and r['due_on']<c.today(db,user)])
    if view in ('enterprise','warehouse','supply_chain') and c.permitted(user,'wms.view') and not any((f.customer_id,f.supplier_id,f.executive_id,f.territory_id,f.role_id)):
        sites=storage.location_rows(db,user,f.warehouse_id)
        for status in ('vacant','partially_occupied','full','blocked','capacity_unknown'):
            rows=[{'id':r['id'],'reference':r['code']+' · '+r['name'],'status':r['status'],'warehouse_id':r['warehouse_id'],'basis':r['basis'],'remaining':r['remaining'],'reserved_inbound':r['reserved_inbound'],'path':'/operations?view=storage&record='+str(r['id'])} for r in sites if r['status']==status]
            if not f.product_id:report.add('capacity:'+status,'Storage · '+status.replace('_',' '),rows)
        operations=[row(r,'/wms',r.created_by,next_action='Complete '+r.kind,kind=r.kind) for r in own(stock.Operation) if r.status not in ('posted','cancelled','rejected','received')]
        add('queue:warehouse','Open warehouse operations',operations)
    if view in ('enterprise','logistics','supply_chain') and c.permitted(user,'logistics.all.view'):
        runs={r.id:r for r in own(logistics.Run)}
        rows=[row(r,'/logistics',r.created_by,customer_id=next((o.customer_id for o in own(sales.SalesOrder) if o.id==r.order_id),None),warehouse_id=runs[r.run_id].warehouse_id if r.run_id in runs else r.data.get('warehouse_id'),due_on=r.planned_date,promised_on=r.promised_date,cod_due=r.cod_due,cod_collected=r.cod_collected,next_action='Review POD / route / delivery exception') for r in own(logistics.Delivery)]
        add('queue:delivery-exceptions','Failed, partial or late deliveries',[r for r in rows if r['status'] in ('partial','failed') or r['status'] not in ('delivered','cancelled','returned','partial_returned') and r['due_on']<c.today(db,user)])
        add('queue:pod-gaps','Departed deliveries awaiting POD',[r for r in rows if r['status'] in ('in_transit','arrived')])
        add('queue:cod','COD reconciliation outstanding',[r for r in rows if r['cod_due']>r['cod_collected']])

    if view in ('enterprise','sourcing','supply_chain') and c.permitted(user,'srm.internal'):
        for kind,label in [('rfq','RFQs'),('quotation','Supplier offers'),('award','Sourcing awards')]:
            docs=[r for r in own(buy.Document) if r.kind==kind and r.status not in ('cancelled','rejected')]
            rows=[row(doc,'/procurement/sourcing?section='+{'rfq':'rfqs','quotation':'quotations','award':'awards'}[kind]+'&reference='+doc.code,doc.created_by,supplier_id=doc.supplier_id,warehouse_id=doc.warehouse_id,due_on=doc.due_on,value=doc.total_amount,currency=doc.currency,next_action='Review sourcing status and supplier response') for doc in docs]
            add('sourcing:'+kind,label,rows)
        agreements=[row(r,'/procurement/sourcing?section=agreements',r.created_by,supplier_id=r.supplier_id,warehouse_id=r.warehouse_id,next_action='Review approved source validity and remaining quantity') for r in own(buy.SourceAgreement)]
        add('sourcing:agreements','Approved repeat-purchase sources',agreements)
        invitations=own(buy.Invitation);quotes=[r for r in own(buy.Document) if r.kind=='quotation' and r.status not in ('cancelled','rejected')]
        responses=[{'id':str(i.id),'reference':next((r.code for r in own(buy.Document) if r.id==i.rfq_id),''),'supplier_id':i.supplier_id,'responded':any(q.parent_id==i.rfq_id and q.supplier_id==i.supplier_id for q in quotes),'path':'/procurement/sourcing?section=rfqs'} for i in invitations]
        if not any((f.product_id,f.warehouse_id,f.territory_id,f.customer_id,f.executive_id,f.role_id)):
            selected=[r for r in responses if not f.supplier_id or r['supplier_id']==f.supplier_id]
            report.add('sourcing:response','Supplier invitation response coverage',selected,round(D(sum(r['responded'] for r in selected))*100/len(selected),2) if selected else None,'percent','Suppliers with a non-cancelled offer / invited supplier-RFQ pairs. Current response state; each invitation counted once.')
        if c.permitted(user,'onboarding.view') and not any((f.product_id,f.warehouse_id,f.territory_id,f.customer_id,f.executive_id,f.role_id)):
            from app.onboarding.models import Application,Document as Compliance
            applications=own(Application)
            add('sourcing:onboarding','Supplier onboarding awaiting completion',[row(r,'/onboarding',r.procurement_by,supplier_id=r.supplier_id,next_action='Complete independent documents, procurement and Finance checks') for r in applications if r.status not in ('active','rejected')])
            expiring=[{'id':str(r.id),'reference':r.filename,'status':r.status,'due_on':r.expires_on,'supplier_id':next((a.supplier_id for a in applications if a.id==r.application_id),None),'path':'/onboarding'} for r in own(Compliance) if r.expires_on and r.expires_on<=c.today(db,user)+timedelta(days=30) and r.status!='superseded']
            add('sourcing:expiry','Supplier documents expired or due within 30 days',expiring)
