"""Read canonical facts only. Detection never posts stock, accounting or approvals."""
from datetime import timedelta
from decimal import Decimal as D
from types import SimpleNamespace
from sqlalchemy import select, func
from app.db.models import utcnow
from app.sales import common as c, models as sales
from app.masters import models as master

# label, routing permission, default owner role, workspace
KINDS = {
    'low_inventory': ('Low inventory', 'wms.view', 'warehouse', '/wms'),
    'overdue_invoice': ('Overdue customer invoice', 'finance.view', 'finance', '/finance'),
    'missed_repeat_order': ('Missed repeat order', 'sales.write', 'sales_manager', '/sales'),
    'late_po': ('Late purchase order', 'srm.internal', 'procurement_manager', '/procurement'),
    'failed_delivery': ('Failed delivery', 'logistics.all.view', 'logistics_manager', '/logistics'),
    'margin_below_floor': ('Margin below floor', 'sales.approve', 'sales_manager', '/sales'),
    'credit_exceeded': ('Credit limit exceeded', 'sales.credit.view', 'finance', '/sales'),
    'document_expiry': ('Document / supplier approval expiry', 'onboarding.view', 'procurement_manager', '/onboarding'),
    'unmatched_invoice': ('Unmatched supplier invoice', 'srm.invoice.match', 'finance', '/procurement'),
}

def detect(db, company, kind, lead_days=30):
    user=SimpleNamespace(company_id=company); day=c.today(db,user)
    def rows(model):return db.scalars(select(model).where(model.company_id==company))
    def signal(row, code, facts, suffix='', preferred=None):
        return {'key':f'{kind}:{row.id}{suffix}', 'id':row.id, 'code':code,
                'facts':c.encode(facts), 'preferred':preferred}
    if kind=='low_inventory':
        from app.wms.service import available
        products=list(db.scalars(select(master.Product).where(master.Product.company_id==company,master.Product.is_active,master.Product.reorder_level>0)))
        for wh in db.scalars(select(master.Warehouse).where(master.Warehouse.company_id==company,master.Warehouse.is_active)):
            for p in products:
                qty=available(db,company,p.id,wh.id)
                if qty<=p.reorder_level:
                    yield signal(p,f'{p.code} · {wh.name}',{'product':p.name,'warehouse':wh.name,'available':qty,'reorder_level':p.reorder_level,'safety_stock':p.safety_stock},':'+str(wh.id))
    elif kind=='overdue_invoice':
        from app.finance import models as fm
        from app.finance.reports import aging
        if db.get(fm.Control,company):
            for r in aging(db,user,'ar')['items']:
                if r['due_on'] and r['due_on']<day.isoformat():
                    yield {'key':kind+':'+r['id'],'id':r['id'],'code':r['code'],'facts':r,'preferred':None}
    elif kind=='missed_repeat_order':
        from app.sales.repeat import forecast
        for p in rows(sales.RepeatProfile):
            customer=db.get(master.Customer,p.customer_id);product=db.get(master.Product,p.product_id)
            if not p.is_active or not customer.is_active or customer.status!='active' or not product.is_active:continue
            f=forecast(db,p,company)
            if f['expected_reorder_date'] and f['expected_reorder_date']<day:
                yield signal(p,customer.name+' · '+product.code,{'customer':customer.name,'product':product.name,**f},preferred=customer.sales_executive_id)
    elif kind=='late_po':
        from app.procurement import models as pm
        for po in db.scalars(select(pm.Document).where(pm.Document.company_id==company,pm.Document.kind=='po',pm.Document.status.in_(['approved','acknowledged','in_transit','part_received']),pm.Document.due_on<day)):
            remaining=D(0)
            for line in db.scalars(select(pm.Line).where(pm.Line.document_id==po.id,pm.Line.company_id==company)):
                accepted=db.scalar(select(func.coalesce(func.sum(pm.ReceiptLine.accepted),0)).where(pm.ReceiptLine.company_id==company,pm.ReceiptLine.po_line_id==line.id))
                remaining+=max(D(0),line.base_quantity-accepted)
            if remaining>0:yield signal(po,po.code,{'due_on':po.due_on,'unaccepted_base_quantity':remaining,'status':po.status},preferred=po.created_by)
    elif kind=='failed_delivery':
        from app.logistics.models import Delivery
        for row in db.scalars(select(Delivery).where(Delivery.company_id==company,Delivery.status=='failed')):
            yield signal(row,row.code,{'planned_date':row.planned_date,'status':row.status},preferred=row.created_by)
    elif kind=='margin_below_floor':
        def below(snapshot):
            return [r for r in snapshot.get('pricing',{}).get('lines',[]) if r.get('margin_percent') is not None and D(str(r['margin_percent']))<D(str(r['minimum_margin']))]
        for order in db.scalars(select(sales.SalesOrder).where(sales.SalesOrder.company_id==company,sales.SalesOrder.status.notin_(['cancelled','closed']),sales.SalesOrder.commercial_status!='approved')):
            lines=below(order.snapshot)
            if lines:yield signal(order,order.code,{'order':order.code,'lines':[{'product':db.get(master.Product,r['product_id']).name,'margin_percent':r['margin_percent'],'minimum_margin':r['minimum_margin']} for r in lines]})
        for quote in db.scalars(select(sales.Quotation).where(sales.Quotation.company_id==company,sales.Quotation.status.in_(['draft','pending_approval','rejected']))):
            revision=db.scalar(select(sales.QuotationRevision).where(sales.QuotationRevision.quotation_id==quote.id,sales.QuotationRevision.revision_number==quote.current_revision))
            if revision and revision.valid_until>=day and below(revision.snapshot):
                yield signal(quote,quote.code,{'quotation':quote.code,'revision':quote.current_revision,'reason':'Below minimum margin; revise pricing or request commercial approval.'})
    elif kind=='credit_exceeded':
        from app.finance import models as fm
        from app.finance.reports import customer_position
        from app.sales.credit import coverage
        active=db.get(fm.Control,company)
        for customer in db.scalars(select(master.Customer).where(master.Customer.company_id==company,master.Customer.is_active)):
            pos=db.scalar(select(sales.CreditPosition).where(sales.CreditPosition.company_id==company,sales.CreditPosition.customer_id==customer.id))
            if not active and (not pos or (day-pos.as_of_date).days>1):continue
            outstanding=customer_position(db,user,customer.id)['outstanding'] if active else pos.outstanding
            exposure=sum((max(D(0),r.total_amount-coverage(db,r.id,user)) for r in db.scalars(select(sales.SalesOrder).where(sales.SalesOrder.company_id==company,sales.SalesOrder.customer_id==customer.id,sales.SalesOrder.status.notin_(['draft','cancelled','closed'])))),D(0))
            if outstanding+exposure>customer.credit_limit:
                yield signal(customer,customer.code,{'customer':customer.name,'outstanding':outstanding,'unbilled_order_exposure':exposure,'credit_limit':customer.credit_limit,'total_exposure':outstanding+exposure})
    elif kind=='document_expiry':
        from app.onboarding import models as om
        cutoff=day+timedelta(days=lead_days)
        for doc in db.scalars(select(om.Document).where(om.Document.company_id==company,om.Document.status.notin_(['rejected','superseded']),om.Document.expires_on<=cutoff)):
            app=db.get(om.Application,doc.application_id)
            if app.status not in ('draft','rejected'):
                yield signal(doc,app.code+' · '+doc.kind,{'application':app.code,'document':doc.filename,'expires_on':doc.expires_on})
        for enrollment in db.scalars(select(om.Enrollment).where(om.Enrollment.company_id==company,om.Enrollment.valid_until<=cutoff)):
            supplier=db.get(master.Supplier,enrollment.supplier_id)
            if supplier.is_active:yield signal(enrollment,supplier.code,{'supplier':supplier.name,'approval_expires_on':enrollment.valid_until})
        from app.documents import models as dm,service as documents
        from app.db.models import User
        for document in db.scalars(select(dm.Document).where(dm.Document.company_id==company,dm.Document.is_active)):
            revision=documents.latest(db,document)
            if not revision or not revision.expires_on or revision.expires_on>cutoff:continue
            eligible=[str(u.id) for u in db.scalars(select(User).where(User.company_id==company,User.is_active)) if documents.can_view(db,document,u)]
            yield {'key':f'document_expiry:managed:{document.id}','id':document.id,'code':document.title,
                'facts':c.encode({'document':document.title,'expires_on':revision.expires_on,'revision':revision.number}),
                'preferred':document.created_by,'permission':'documents.view','path':'/documents?record='+str(document.id),'eligible_ids':eligible}
    elif kind=='unmatched_invoice':
        from app.procurement import models as pm
        from app.procurement.purchasing import match_result
        for invoice in db.scalars(select(pm.Document).where(pm.Document.company_id==company,pm.Document.kind=='invoice',pm.Document.status.in_(['received','held','matched','pending_approval']))):
            match=match_result(db,invoice,user)
            if not match['matched']:yield signal(invoice,invoice.code,{'invoice':invoice.reference,'reasons':match['reasons']})
