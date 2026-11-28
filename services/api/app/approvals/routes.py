import uuid
from fastapi import APIRouter,Depends,Query,Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.dependencies import current_user,require_permission
from app.db.models import User,Role
from app.db.session import get_db
from app.core.security import fail
from app.services.access import permission_codes
from app.sales import common as c
from app.masters import models as master
from . import models as m,schemas as s,service as v,adapters as a

router=APIRouter(prefix='/api/v1/approvals',tags=['Central approval engine'],dependencies=[Depends(require_permission('approvals.view'))])

@router.get('/catalog')
def catalog(user=Depends(current_user)):
    return {'types':a.TYPES,'modules':a.MODULES,'can_configure':'approvals.manage' in permission_codes(user),
        'can_propose_price':'pricing.manage' in permission_codes(user),'can_propose_credit':'sales.credit.manage' in permission_codes(user)}

@router.post('/refresh')
def refresh(data:s.Command,request:Request,user=Depends(current_user),db:Session=Depends(get_db)):
    def execute():v.sync(db,user.company_id);return {'refreshed':True}
    return c.command(db,user,request.state.request_id,'approvals.refresh',data,execute)

@router.get('/requests')
def requests(view:str=Query(default='inbox',pattern='^(inbox|submitted|history|all)$'),q:str=Query(default='',max_length=100),module:str='',approval_type:str='',page:int=Query(default=1,ge=1),user=Depends(current_user),db:Session=Depends(get_db)):
    rows=list(db.scalars(select(m.Request).where(m.Request.company_id==user.company_id).order_by(m.Request.created_at.desc(),m.Request.id)))
    rows=[r for r in rows if v.visible(r,user) and (not module or r.module==module) and (not approval_type or r.approval_type==approval_type) and q.casefold() in (r.code+' '+r.approval_type).casefold()]
    if view=='inbox':rows=[r for r in rows if r.status=='pending' and v.authority(db,r,user)]
    elif view=='submitted':rows=[r for r in rows if r.requested_by==user.id]
    elif view=='history':rows=[r for r in rows if r.status not in v.ACTIVE]
    return {'items':[v.output(db,r,user) for r in rows[(page-1)*25:page*25]],'total':len(rows),'page':page,'page_size':25}

@router.get('/dashboard')
def dashboard(user=Depends(current_user),db:Session=Depends(get_db)):
    rows=[r for r in db.scalars(select(m.Request).where(m.Request.company_id==user.company_id)) if v.visible(r,user)]
    return {'pending':sum(r.status=='pending' for r in rows),'my_inbox':sum(r.status=='pending' and bool(v.authority(db,r,user)) for r in rows),
        'clarification':sum(r.status=='clarification' for r in rows),'overdue':sum(r.status=='pending' and r.due_at<=v.utcnow() for r in rows),
        'approved':sum(r.status=='approved' for r in rows),'rejected':sum(r.status=='rejected' for r in rows),
        'by_module':{key:sum(r.module==key and r.status in v.ACTIVE for r in rows) for key in a.MODULES}}

@router.get('/requests/{ident}')
def detail(ident:uuid.UUID,user=Depends(current_user),db:Session=Depends(get_db)):
    row=db.get(m.Request,ident)
    if not row or not v.visible(row,user):fail(404,'approval_missing','This approval is unavailable.')
    return v.output(db,row,user,True)

@router.post('/requests/{ident}/decision')
def decision(ident:uuid.UUID,data:s.Decision,request:Request,user=Depends(current_user),db:Session=Depends(get_db)):
    def execute():
        row=db.get(m.Request,ident)
        if not row or not v.visible(row,user):fail(404,'approval_missing','This approval is unavailable.')
        return v.decide(db,row,data,user)
    return c.command(db,user,request.state.request_id,'approvals.decision.'+str(ident),data,execute)

@router.get('/matrices')
def matrices(user=Depends(require_permission('approvals.manage')),db:Session=Depends(get_db)):
    return [c.encode({'id':r.id,'name':r.name,'priority':r.priority,'is_active':r.is_active,'version':r.version,**r.rules}) for r in db.scalars(select(m.Matrix).where(m.Matrix.company_id==user.company_id).order_by(m.Matrix.priority,m.Matrix.created_at))]

@router.post('/matrices')
def matrix_create(data:s.MatrixInput,request:Request,user=Depends(require_permission('approvals.manage')),db:Session=Depends(get_db)):
    return c.command(db,user,request.state.request_id,'approvals.matrix',data,lambda:v.save_matrix(db,data,user))

@router.post('/matrices/{ident}')
def matrix_update(ident:uuid.UUID,data:s.MatrixInput,request:Request,user=Depends(require_permission('approvals.manage')),db:Session=Depends(get_db)):
    return c.command(db,user,request.state.request_id,'approvals.matrix.'+str(ident),data,lambda:v.save_matrix(db,data,user,ident))

@router.get('/lookups/{kind}')
def lookups(kind:str,q:str=Query(default='',max_length=100),include:str=Query(default='',max_length=60),page:int=Query(default=1,ge=1),user=Depends(current_user),db:Session=Depends(get_db)):
    model={'users':User,'roles':Role,'territories':master.Territory,'products':master.Product,'customers':master.Customer,'price-items':a.PROPOSAL_TARGETS['price_list_price'][0],'warehouses':master.Warehouse,'customer-prices':a.PROPOSAL_TARGETS['customer_price'][0]}.get(kind)
    if not model:fail(404,'lookup_missing','Unknown approval reference.')
    if kind in ('roles','territories','warehouses') and 'approvals.manage' not in permission_codes(user):fail(403,'matrix_permission','Matrix administration is required.')
    if kind in ('products','price-items','customer-prices') and 'pricing.manage' not in permission_codes(user):fail(403,'price_permission','Pricing management is required.')
    if kind=='customers' and 'sales.credit.manage' not in permission_codes(user):fail(403,'credit_permission','Credit management is required.')
    stmt=select(model).where((model.company_id==user.company_id)|(model.company_id.is_(None)) if model==Role else model.company_id==user.company_id)
    rows=[]
    for row in db.scalars(stmt):
        if kind in ('price-items','customer-prices'):
            product=db.get(master.Product,row.product_id)
            subject=db.get(master.PriceList,row.price_list_id) if kind=='price-items' else db.get(master.Customer,row.customer_id)
            uom=db.get(master.Uom,row.uom_id);name=f'{product.name} / {subject.name} / {uom.code}';code=product.code
        else:name=row.full_name if model==User else row.name;code=row.email if model==User else row.code
        ident=code if model==Role else str(row.id)
        if (include and ident!=include) or (not include and q.casefold() not in (name+' '+code).casefold()) or not getattr(row,'is_active',True):continue
        rows.append({'id':ident,'code':code,'name':name,'is_active':True,'version':getattr(row,'version',1)})
    return rows[(page-1)*50:page*50]

@router.get('/delegations')
def delegations(user=Depends(current_user),db:Session=Depends(get_db)):
    rows=db.scalars(select(m.Delegation).where(m.Delegation.company_id==user.company_id,(m.Delegation.delegator_id==user.id)|(m.Delegation.delegate_id==user.id)).order_by(m.Delegation.created_at.desc()))
    return [c.encode({'id':r.id,'version':r.version,'from':db.get(User,r.delegator_id).full_name,'to':db.get(User,r.delegate_id).full_name,'approval_type':r.approval_type,'starts_at':r.starts_at,'ends_at':r.ends_at,'is_active':r.is_active,'can_revoke':r.delegator_id==user.id,'note':r.note}) for r in rows]

@router.post('/delegations')
def delegation_create(data:s.DelegationInput,request:Request,user=Depends(require_permission('approvals.view')),db:Session=Depends(get_db)):
    def execute():
        target=db.get(User,data.delegate_id)
        if not target or target.company_id!=user.company_id or not target.is_active or target.id==user.id:fail(422,'delegate_invalid','Choose another active user in this company.')
        if data.approval_type not in ['*',*a.TYPES] or data.ends_at<=v.utcnow():fail(422,'delegation_scope','Choose a valid type and future expiry.')
        row=m.Delegation(company_id=user.company_id,delegator_id=user.id,delegate_id=target.id,approval_type=data.approval_type,starts_at=data.starts_at,ends_at=data.ends_at,note=data.note)
        db.add(row);db.flush();v.event(db,row,user,'delegation_created',data.note,{'id':str(row.id),'delegate':str(target.id),'type':data.approval_type,'starts':str(data.starts_at),'ends':str(data.ends_at)})
        return {'id':str(row.id),'version':row.version}
    return c.command(db,user,request.state.request_id,'approvals.delegation',data,execute)

@router.post('/delegations/{ident}/revoke')
def delegation_revoke(ident:uuid.UUID,data:s.Version,request:Request,user=Depends(current_user),db:Session=Depends(get_db)):
    def execute():
        row=db.get(m.Delegation,ident)
        if not row or row.company_id!=user.company_id or row.delegator_id!=user.id:fail(404,'delegation_missing','This delegation is unavailable.')
        v.check_version(row,data.version);row.is_active=False;row.version+=1;v.event(db,row,user,'delegation_revoked',data.note,{'id':str(row.id)})
        return {'id':str(row.id),'version':row.version}
    return c.command(db,user,request.state.request_id,'approvals.revoke.'+str(ident),data,execute)

@router.post('/proposals')
def proposal(data:s.ProposalInput,request:Request,user=Depends(current_user),db:Session=Depends(get_db)):
    def execute():
        permission='sales.credit.manage' if data.kind=='credit_limit' else 'pricing.manage'
        if permission not in permission_codes(user):fail(403,'proposal_permission','You cannot propose this master change.')
        model,field=a.PROPOSAL_TARGETS[data.kind];target=db.get(model,data.target_id)
        if not target or target.company_id!=user.company_id or not target.is_active:fail(404,'proposal_target','Choose an active master in this company.')
        v.check_version(target,data.target_version)
        row=m.Proposal(company_id=user.company_id,kind=data.kind,target_id=target.id,target_version=target.version,before=str(getattr(target,field)),after=str(data.value),reason=data.reason,created_by=user.id)
        db.add(row);db.flush();approval=v.ensure(db,'proposal',row);return v.output(db,approval,user,True)
    return c.command(db,user,request.state.request_id,'approvals.proposal',data,execute)


@router.get('/processes')
def processes(process:str=Query(default='',max_length=60),page:int=Query(default=1,ge=1),user=Depends(current_user),db:Session=Depends(get_db)):
    from .queues import build
    return build(db,user,process,page)
