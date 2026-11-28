import uuid
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.models import User
from app.db.session import get_db
from app.masters import models as master
from app.sales import common as c
from . import common as p, models as m, purchasing as buying, receiving, reporting, schemas as s, sourcing

router = APIRouter(prefix='/api/v1',tags=['Supplier relationship & procurement'])
read = require_permission('srm.internal')
portal_user = require_permission('srm.portal')
KINDS = {'requisitions':'requisition','rfqs':'rfq','quotations':'quotation','awards':'award','purchase-orders':'po','asns':'asn','invoices':'invoice','payments':'payment'}
NEW = {
    'adhoc-requirements':('Manual purchase requirement',s.AdHocRequirement,'srm.write',sourcing.adhoc_requirement),
    'map-requirement':('Map requirement to catalogue item',s.MapRequirement,'srm.write',sourcing.map_requirement),
    'requirements':('Catalogue item exception',s.ManualRequirement,'srm.write',sourcing.requirement),
    'requisitions':('Purchase requisition',s.Requisition,'srm.write',sourcing.requisition),
    'rfqs':('Create RFQ / select suppliers',s.RFQ,'srm.write',sourcing.rfq),
    'quotations':('Record supplier quotation',s.Quote,'srm.write',sourcing.quote),
    'awards':('Recommend award',s.Award,'srm.write',sourcing.award),
    'purchase-orders':('Create Purchase Order',s.PurchaseOrder,'srm.write',buying.purchase_order),
    'asns':('Record supplier dispatch / ASN',s.ASN,'srm.write',buying.asn),
    'invoices':('Register / correct supplier invoice',s.Invoice,'srm.invoice.write',buying.invoice),
    'payments':('Record verified settlement',s.Payment,'srm.payment.write',buying.payment),
    'access':('Link supplier login',s.Access,'srm.accounts.manage',reporting.save_access),
}
ACTION = {
    'accept-nonstock':('Accept non-stock goods / service',s.NonStockAcceptance,'srm.write',buying.accept_nonstock),
    'submit':('Submit for approval',s.Version,'srm.write',sourcing.submit),
    'review':('Review approval',s.Decision,None,buying.review),
    'distribute':('Publish to supplier inboxes',s.Version,'srm.write',sourcing.distribute),
    'acknowledge':('Record supplier acknowledgement',s.Acknowledge,'srm.write',buying.acknowledge),
    'track':('Update inbound tracking',s.Track,'srm.write',buying.track),
    'match':('Run three-way match',s.Version,'srm.invoice.match',buying.match),
    'submit-invoice':('Submit matched invoice for approval',s.Version,'srm.invoice.write',buying.submit_invoice),
    'cancel':('Cancel / withdraw document',s.Version,'srm.write',buying.cancel),
}
def shape(schema,portal=False):
    result = schema.model_json_schema()
    for key in ('command_id','version')+ (('supplier_id',) if portal else ()):result['properties'].pop(key,None)
    result['required'] = [k for k in result.get('required',[]) if k not in ('command_id','version','supplier_id') or not portal and k == 'supplier_id']
    if portal:
        def refs(value):
            if isinstance(value,dict):
                if isinstance(value.get('reference'),str):value['reference'] = value['reference'].replace('srm-','vendor-')
                for child in value.values():refs(child)
            elif isinstance(value,list):
                for child in value:refs(child)
        refs(result)
    return result
def approval_permission(item):return 'srm.payment.approve' if item.kind == 'payment' else 'srm.invoice.approve' if item.kind == 'invoice' else 'srm.approve'
def allowed(user,code):
    if not c.permitted(user,code):fail(403,'permission_denied','Your role cannot perform this procurement action.')

@router.get('/srm/catalog')
def catalog(user:User=Depends(read)):
    return [{'key':key,'title':title,'group':'procurement','scope':'new','schema':shape(schema),'can_manage':c.permitted(user,permission)}
        for key,(title,schema,permission,_) in NEW.items()] + [
        {'key':key,'title':title,'group':'procurement','scope':'action','schema':shape(schema),
         'can_manage':c.permitted(user,permission) if permission else any(c.permitted(user,grant) for grant in ('srm.approve','srm.invoice.approve','srm.payment.approve'))}
        for key,(title,schema,permission,_) in ACTION.items()]

@router.get('/srm/requirements')
def requirements(q:str=Query(default='',max_length=100),page:int=Query(default=1,ge=1),user:User=Depends(read),db:Session=Depends(get_db)):
    stmt = select(m.Requirement).outerjoin(master.Product,master.Product.id == m.Requirement.product_id).where(m.Requirement.company_id == user.company_id,m.Requirement.status == 'open')
    if q:stmt = stmt.where(or_(master.Product.code.icontains(q,autoescape=True),master.Product.name.icontains(q,autoescape=True),m.Requirement.code.icontains(q,autoescape=True),m.Requirement.data['description'].astext.icontains(q,autoescape=True)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    return {'items':[sourcing.requirement_output(db,row,user) for row in db.scalars(stmt.order_by(m.Requirement.created_at.desc(),m.Requirement.id).offset((page-1)*25).limit(25))], 'total':total,'page':page,'page_size':25}

@router.get('/srm/documents/{kind}')
def documents(kind:str,q:str=Query(default='',max_length=100),status:str=Query(default='',max_length=30),page:int=Query(default=1,ge=1),user:User=Depends(read),db:Session=Depends(get_db)):
    if kind not in KINDS:fail(404,'procurement_kind','Unknown procurement document type.')
    stmt = select(m.Document).where(m.Document.company_id == user.company_id,m.Document.kind == KINDS[kind])
    if q:stmt = stmt.where(or_(m.Document.code.icontains(q,autoescape=True),m.Document.reference.icontains(q,autoescape=True)))
    if status:stmt = stmt.where(m.Document.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    return {'items':[p.output(db,row,user) for row in db.scalars(stmt.order_by(m.Document.created_at.desc(),m.Document.id).offset((page-1)*25).limit(25))],'total':total,'page':page,'page_size':25}

@router.get('/srm/documents/{kind}/{ident}')
def document(kind:str,ident:uuid.UUID,user:User=Depends(read),db:Session=Depends(get_db)):
    if kind not in KINDS:fail(404,'procurement_kind','Unknown procurement document type.')
    return p.output(db,p.doc(db,ident,user,KINDS[kind]),user)

@router.get('/srm/rfqs/{ident}/comparison')
def comparison(ident:uuid.UUID,user:User=Depends(read),db:Session=Depends(get_db)):
    return sourcing.comparison(db,p.doc(db,ident,user,'rfq'),user)

@router.get('/srm/receipts')
def receipts(purchase_order_id:uuid.UUID|None=None,user:User=Depends(read),db:Session=Depends(get_db)):
    return c.encode(receiving.receipts(db,user,purchase_order_id))

@router.get('/srm/performance')
def performance(user:User=Depends(read),db:Session=Depends(get_db)):return reporting.performance(db,user)

@router.get('/srm/access')
def access(q:str=Query(default='',max_length=100),page:int=Query(default=1,ge=1),user:User=Depends(require_permission('srm.accounts.manage')),db:Session=Depends(get_db)):
    stmt = select(m.SupplierAccess).join(User,User.id == m.SupplierAccess.user_id).where(m.SupplierAccess.company_id == user.company_id)
    if q:stmt = stmt.where(User.email.icontains(q,autoescape=True))
    return [{'id':r.id,'user_id':r.user_id,'email':p.own(db,User,r.user_id,user).email,'supplier_id':r.supplier_id,'supplier_name':p.supplier(db,r.supplier_id,user,False).name,
        'is_active':r.is_active,'version':r.version} for r in db.scalars(stmt.order_by(m.SupplierAccess.created_at.desc()).offset((page-1)*25).limit(25))]

def lookup(db,resource,user,q,page,include=None,portal=False):
    subject = p.identity(db,user) if portal else None
    if resource in ('products','suppliers','warehouses','payment-terms','supplier-users'):
        if portal and resource != 'payment-terms':fail(404,'supplier_lookup','This lookup is unavailable.')
        model = {'products':master.Product,'suppliers':master.Supplier,'warehouses':master.Warehouse,'payment-terms':master.PaymentTerm,'supplier-users':User}[resource]
        stmt = select(model).where(model.company_id == user.company_id)
        label,code = (User.full_name,User.email) if model == User else (model.name,model.code)
        if include:stmt = stmt.where(model.id == include)
        else:
            stmt = stmt.where(model.is_active,or_(label.icontains(q,autoescape=True),code.icontains(q,autoescape=True)))
            if resource=='products':stmt=stmt.where(master.Product.in_catalogue,master.Product.catalogue_status=='approved',master.Product.procurement_eligible)
            if resource == 'suppliers':stmt = stmt.where(master.Supplier.status == 'approved')
        values = []
        for row in db.scalars(stmt.order_by(label,model.id).offset((page-1)*50).limit(50)):
            if model == User and not c.permitted(row,'srm.portal'):continue
            values.append({'id':row.id,'code':row.email if model == User else row.code,'name':row.full_name if model == User else row.name,'is_active':row.is_active})
        return values
    if resource == 'requirements' and not portal:
        stmt = select(m.Requirement).outerjoin(master.Product,master.Product.id == m.Requirement.product_id).where(m.Requirement.company_id == user.company_id)
        if include:stmt = stmt.where(m.Requirement.id == include)
        else:stmt = stmt.where(m.Requirement.status == 'open',or_(master.Product.code.icontains(q,autoescape=True),m.Requirement.code.icontains(q,autoescape=True),m.Requirement.data['description'].astext.icontains(q,autoescape=True)))
        values = []
        for row in db.scalars(stmt.order_by(m.Requirement.created_at.desc()).offset((page-1)*50).limit(50)):
            info = sourcing.requirement_output(db,row,user)
            if include or D(info['remaining_to_source']) > 0:values.append({'id':row.id,'code':info['code'],'name':f"{info['product_code']} · {info['remaining_to_source']} {info['uom_code']} · {info['warehouse_name']}",'is_active':row.status == 'open'})
        return values
    if resource in ('rfq-lines','po-lines'):
        kind = 'rfq' if resource == 'rfq-lines' else 'po'
        stmt = select(m.Line,m.Document).join(m.Document,m.Document.id == m.Line.document_id).where(m.Line.company_id == user.company_id,m.Document.kind == kind)
        if portal:
            if kind == 'rfq':stmt = stmt.join(m.Invitation,m.Invitation.rfq_id == m.Document.id).where(m.Invitation.supplier_id == subject.id,m.Invitation.company_id == user.company_id,m.Document.status != 'draft')
            else:stmt = stmt.where(m.Document.supplier_id == subject.id,m.Document.status.notin_(('draft','pending_approval')))
        if include:stmt = stmt.where(m.Line.id == include)
        else:stmt = stmt.where(m.Document.code.icontains(q,autoescape=True),m.Document.status.notin_(p.VOID))
        return [{'id':r.id,'code':doc.code+' / '+r.data['product_code'],'name':f"{r.data['product_name']} · {r.quantity} {r.data['uom_code']}",'is_active':True}
            for r,doc in db.execute(stmt.order_by(m.Document.created_at.desc(),m.Line.id).offset((page-1)*50).limit(50)).unique()]
    if resource not in KINDS:fail(404,'procurement_lookup','Unknown procurement lookup.')
    kind = KINDS[resource];stmt = select(m.Document).where(m.Document.company_id == user.company_id,m.Document.kind == kind)
    if portal:
        if kind == 'rfq':stmt = stmt.join(m.Invitation,m.Invitation.rfq_id == m.Document.id).where(m.Invitation.supplier_id == subject.id,m.Invitation.company_id == user.company_id,m.Document.status != 'draft')
        elif kind in ('po','invoice'):stmt = stmt.where(m.Document.supplier_id == subject.id,m.Document.status.notin_(('draft','pending_approval')) if kind == 'po' else True)
        else:fail(404,'supplier_lookup','This lookup is unavailable.')
    if include:stmt = stmt.where(m.Document.id == include)
    else:stmt = stmt.where(m.Document.status.notin_(p.VOID),m.Document.code.icontains(q,autoescape=True))
    return [{'id':r.id,'name':r.code+' · '+r.status,'code':r.code,'is_active':True} for r in db.scalars(stmt.order_by(m.Document.created_at.desc(),m.Document.id).offset((page-1)*50).limit(50)).unique()]

from decimal import Decimal as D
@router.get('/srm/lookups/{resource}')
def lookups(resource:str,q:str=Query(default='',max_length=100),page:int=Query(default=1,ge=1),include:uuid.UUID|None=None,user:User=Depends(read),db:Session=Depends(get_db)):
    return lookup(db,resource,user,q,page,include)

def register_new(key,schema,permission,execute):
    def endpoint(data,request:Request,user:User=Depends(require_permission(permission)),db:Session=Depends(get_db)):
        allowed(user,'srm.internal')
        return c.command(db,user,request.state.request_id,'srm.'+key,data,lambda:execute(db,data,user))
    endpoint.__annotations__['data'] = schema;endpoint.__name__ = 'srm_create_'+key.replace('-','_')
    router.add_api_route('/srm/'+key,endpoint,methods=['POST'])
for key,(_,schema,permission,execute) in NEW.items():register_new(key,schema,permission,execute)

def register_action(key,schema,permission,execute):
    def endpoint(ident:uuid.UUID,data,request:Request,user:User=Depends(read),db:Session=Depends(get_db)):
        def run():
            item = p.doc(db,ident,user);allowed(user,permission or approval_permission(item));return execute(db,item,data,user)
        return c.command(db,user,request.state.request_id,f'srm.document.{ident}.{key}',data,run)
    endpoint.__annotations__['data'] = schema;endpoint.__name__ = 'srm_action_'+key.replace('-','_')
    router.add_api_route('/srm/documents/{ident}/'+key,endpoint,methods=['POST'])
for key,(_,schema,permission,execute) in ACTION.items():register_action(key,schema,permission,execute)

@router.get('/supplier/me')
def supplier_me(user:User=Depends(portal_user),db:Session=Depends(get_db)):
    subject = p.identity(db,user)
    from app.finance.models import Control
    return {'finance_active':bool(db.get(Control,user.company_id)),'supplier_id':subject.id,'supplier_code':subject.code,'supplier_name':subject.name,'status':subject.status,'is_active':subject.is_active}

@router.get('/supplier/catalog')
def supplier_catalog(user:User=Depends(portal_user),db:Session=Depends(get_db)):
    p.identity(db,user)
    return [{'key':key,'title':title,'group':'supplier','scope':'new','schema':shape(schema,True),'can_manage':True}
        for key,title,schema in [('quotations','Submit / revise my quotation',s.PortalQuote),('asns','Dispatch advice / ASN',s.ASN),('invoices','Submit / correct my invoice',s.Invoice)]]+[
        {'key':'acknowledge','title':'Acknowledge Purchase Order','group':'supplier','scope':'action','schema':shape(s.Acknowledge),'can_manage':True},
        {'key':'track','title':'Update dispatch tracking','group':'supplier','scope':'action','schema':shape(s.Track),'can_manage':True}]

@router.get('/supplier/lookups/{resource}')
def supplier_lookups(resource:str,q:str=Query(default='',max_length=100),page:int=Query(default=1,ge=1),include:uuid.UUID|None=None,user:User=Depends(portal_user),db:Session=Depends(get_db)):
    return lookup(db,resource,user,q,page,include,True)

@router.get('/supplier/documents/{kind}')
def supplier_documents(kind:str,page:int=Query(default=1,ge=1),user:User=Depends(portal_user),db:Session=Depends(get_db)):
    subject = p.identity(db,user)
    if kind not in ('rfqs','quotations','purchase-orders','asns','invoices','payments'):fail(404,'supplier_document_kind','Unknown supplier document type.')
    stmt = select(m.Document).where(m.Document.company_id == user.company_id,m.Document.kind == KINDS[kind])
    if kind == 'rfqs':stmt = stmt.join(m.Invitation,m.Invitation.rfq_id == m.Document.id).where(m.Invitation.company_id == user.company_id,m.Invitation.supplier_id == subject.id,m.Document.status != 'draft')
    else:stmt = stmt.where(m.Document.supplier_id == subject.id)
    if kind == 'purchase-orders':stmt = stmt.where(m.Document.status.notin_(('draft','pending_approval','rejected')))
    if kind == 'payments':stmt = stmt.where(m.Document.status == 'posted')
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    return {'items':[p.output(db,row,user,True) for row in db.scalars(stmt.order_by(m.Document.created_at.desc(),m.Document.id).offset((page-1)*25).limit(25))], 'total':total,'page':page,'page_size':25}

@router.get('/supplier/documents/item/{ident}')
def supplier_document(ident:uuid.UUID,user:User=Depends(portal_user),db:Session=Depends(get_db)):
    item = p.portal_doc(db,ident,user)
    if item.kind not in ('rfq','quotation','po','asn','invoice','payment') or item.kind == 'po' and item.status in ('draft','pending_approval','rejected') or item.kind == 'payment' and item.status != 'posted':fail(404,'supplier_document_unavailable','This document is not published to your supplier account.')
    return p.output(db,item,user,True)

@router.get('/supplier/performance')
def supplier_performance(user:User=Depends(portal_user),db:Session=Depends(get_db)):
    return reporting.performance(db,user,p.identity(db,user).id)

def register_portal(key,schema,execute,kind=None):
    if kind:
        def endpoint(ident:uuid.UUID,data,request:Request,user:User=Depends(portal_user),db:Session=Depends(get_db)):
            def run():
                item = p.portal_doc(db,ident,user,kind,True);execute(db,item,data,user);return p.output(db,item,user,True)
            return c.command(db,user,request.state.request_id,f'supplier.{ident}.{key}',data,run)
        path = '/supplier/documents/{ident}/'+key
    else:
        def endpoint(data,request:Request,user:User=Depends(portal_user),db:Session=Depends(get_db)):
            def run():
                if key == 'quotations':result = execute(db,data,user,True)
                else:p.portal_doc(db,data.purchase_order_id,user,'po',True);result = execute(db,data,user)
                return p.output(db,p.doc(db,uuid.UUID(result['id']),user),user,True)
            return c.command(db,user,request.state.request_id,'supplier.'+key,data,run)
        path = '/supplier/'+key
    endpoint.__annotations__['data'] = schema;endpoint.__name__ = 'supplier_'+key
    router.add_api_route(path,endpoint,methods=['POST'])
register_portal('quotations',s.PortalQuote,sourcing.quote)
register_portal('asns',s.ASN,buying.asn)
register_portal('invoices',s.Invoice,buying.invoice)
register_portal('acknowledge',s.Acknowledge,buying.acknowledge,'po')
register_portal('track',s.Track,buying.track,'asn')


@router.get('/srm/requirement-matches')
def requirement_matches(q:str=Query(min_length=3,max_length=2000),user:User=Depends(read),db:Session=Depends(get_db)):
    return sourcing.matching_products(db,user,q)

@router.get('/srm/replenishment')
def replenishment_evaluations(page:int=Query(default=1,ge=1),user:User=Depends(read),db:Session=Depends(get_db)):
    stmt=select(m.ReplenishmentEvaluation).where(m.ReplenishmentEvaluation.company_id==user.company_id)
    total=db.scalar(select(func.count()).select_from(stmt.subquery()))
    items=[]
    for row in db.scalars(stmt.order_by(m.ReplenishmentEvaluation.evaluated_at.desc()).offset((page-1)*25).limit(25)):
        product=p.own(db,master.Product,row.product_id,user);warehouse=p.own(db,master.Warehouse,row.warehouse_id,user)
        items.append(c.encode({'id':row.id,'product_code':product.code,'product_name':product.name,'warehouse_name':warehouse.name,'state':row.state,'reason':row.reason,'evidence':row.evidence,'evaluated_at':row.evaluated_at}))
    return {'items':items,'total':total,'page':page,'page_size':25}

@router.post('/srm/replenishment/evaluate')
def evaluate_replenishment(data:s.Command,request:Request,user:User=Depends(require_permission('srm.write')),db:Session=Depends(get_db)):
    allowed(user,'srm.internal')
    from .replenishment import sweep_company
    return c.command(db,user,request.state.request_id,'replenishment.sweep',data,lambda:sweep_company(db,user))
