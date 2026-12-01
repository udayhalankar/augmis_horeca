import hashlib
import hmac
import io
import uuid
from fastapi import APIRouter,Depends,Query,Request,UploadFile,File,Header
from fastapi.responses import Response
from sqlalchemy import select,func,or_
from sqlalchemy.orm import Session
from PIL import Image,UnidentifiedImageError
from app.api.dependencies import current_user,require_permission
from app.db.models import User,utcnow
from app.db.session import get_db
from app.core.security import fail
from app.masters import models as master
from app.masters.service import cipher
from app.sales import models as sales,common as c
from app.wms.routes import shape
from . import models as m,schemas as s,service as v

router=APIRouter(prefix='/api/v1/service',tags=['Customer service & returns'])
def allowed(user:User=Depends(current_user),db:Session=Depends(get_db)):
    v.access(db,user);return user

ACTIONS={
    'update':('Update case / assign agent',s.UpdateCase,'service.write',v.update,'case'),
    'comment':('Add message',s.Comment,None,v.comment,'case'),
    'authorize-return':('Request RMA',s.AuthorizeReturn,'service.write',v.authorize,'case'),
    'review-return':('Review RMA',s.Review,'service.approve',v.review,'rma'),
    'receive':('Receive returned goods',s.Receive,'service.warehouse',v.receive,'rma'),
    'inspect':('Inspect return',s.Inspect,'service.warehouse',v.inspect,'rma'),
    'disposition':('Return disposition',s.Disposition,'service.warehouse',v.disposition,'rma'),
    'resolve':('Record root cause / resolution',s.Resolve,'service.approve',v.resolve,'case'),
    'link-refund':('Link completed Finance refund',s.LinkRefund,'service.approve',v.link_refund,'case'),
    'close':('Close resolved case',s.Close,'service.write',v.close,'case')}

@router.get('/catalog')
def catalog(user:User=Depends(allowed)):
    entries=[{'key':'create','title':'Register complaint','schema':shape(s.CreateCase),'scope':'new','can_manage':c.permitted(user,'service.write') or not v.internal(user)}]
    return entries+[{'key':key,'title':title,'schema':shape(schema),'scope':scope,'can_manage':v.can_comment(user) if key=='comment' else c.permitted(user,permission)} for key,(title,schema,permission,fn,scope) in ACTIONS.items()]

@router.get('/policy')
def policy(user:User=Depends(require_permission('service.view')),db:Session=Depends(get_db)):return v.policy(db,user)
@router.post('/policy')
def set_policy(data:s.PolicyInput,request:Request,user:User=Depends(require_permission('service.policy')),db:Session=Depends(get_db)):
    return c.command(db,user,request.state.request_id,'service.policy',data,lambda:v.save_policy(db,data,user))

@router.get('/lookups/{resource}')
def lookup(resource:str,q:str=Query(default='',max_length=100),include:uuid.UUID|None=None,page:int=Query(default=1,ge=1),user:User=Depends(allowed),db:Session=Depends(get_db)):
    if resource=='orders':
        stmt=select(sales.SalesOrder).where(sales.SalesOrder.company_id==user.company_id,sales.SalesOrder.status.not_in(['draft','cancelled']))
        customer=v.access(db,user)
        if customer:stmt=stmt.where(sales.SalesOrder.customer_id==customer)
        stmt=stmt.where(sales.SalesOrder.id==include) if include else stmt.where(or_(sales.SalesOrder.code.icontains(q,autoescape=True),sales.SalesOrder.snapshot['customer']['name'].astext.icontains(q,autoescape=True)))
        return [{'id':r.id,'code':r.code,'name':r.snapshot['customer']['name'],'is_active':True} for r in db.scalars(stmt.order_by(sales.SalesOrder.created_at.desc(),sales.SalesOrder.id).offset((page-1)*50).limit(50))]
    if resource=='agents' and v.internal(user):
        users=list(db.scalars(select(User).where(User.company_id==user.company_id,User.is_active).order_by(User.full_name)))
        return [{'id':r.id,'code':r.full_name,'name':r.email,'is_active':True} for r in users if c.permitted(r,'service.write') and (r.id==include if include else q.casefold() in (r.full_name+' '+r.email).casefold())][(page-1)*50:page*50]
    if resource in ('products','bins','suppliers') and v.internal(user):
        model={'products':master.Product,'bins':master.Bin,'suppliers':master.Supplier}[resource]
        stmt=select(model).where(model.company_id==user.company_id,model.is_active)
        stmt=stmt.where(model.id==include) if include else stmt.where(or_(model.code.icontains(q,autoescape=True),model.name.icontains(q,autoescape=True)))
        return [{'id':r.id,'code':r.code,'name':r.name,'is_active':True} for r in db.scalars(stmt.order_by(model.code).offset((page-1)*50).limit(50))]
    fail(404,'lookup_unavailable','Unknown customer service reference.')

@router.get('/orders/{ident}')
def order(ident:uuid.UUID,user:User=Depends(allowed),db:Session=Depends(get_db)):return v.order_output(db,v.order(db,ident,user),user)

@router.get('/cases')
def cases(q:str=Query(default='',max_length=100),status:str=Query(default='',max_length=30),category:str=Query(default='',max_length=30),customer_id:uuid.UUID|None=None,page:int=Query(default=1,ge=1),user:User=Depends(allowed),db:Session=Depends(get_db)):
    stmt=select(m.Case).where(m.Case.company_id==user.company_id);customer=v.access(db,user)
    if customer:stmt=stmt.where(m.Case.customer_id==customer)
    elif customer_id:stmt=stmt.where(m.Case.customer_id==customer_id)
    if q:stmt=stmt.where(or_(m.Case.code.icontains(q,autoescape=True),m.Case.subject.icontains(q,autoescape=True)))
    if status:stmt=stmt.where(m.Case.status==status)
    if category:stmt=stmt.where(m.Case.category==category)
    total=db.scalar(select(func.count()).select_from(stmt.subquery()))
    return {'items':[v.output(db,r,user) for r in db.scalars(stmt.order_by(m.Case.created_at.desc(),m.Case.id).offset((page-1)*25).limit(25))],'total':total,'page':page,'page_size':25}

@router.get('/cases/{ident}')
def case(ident:uuid.UUID,user:User=Depends(allowed),db:Session=Depends(get_db)):return v.output(db,v.case(db,ident,user),user)
@router.get('/cases/{ident}/refunds')
def refunds(ident:uuid.UUID,user:User=Depends(require_permission('service.approve')),db:Session=Depends(get_db)):
    row=v.case(db,ident,user)
    from app.finance.models import Document
    credit=row.resolution.get('credit_note_id')
    if not credit:return []
    return [{'id':r.id,'code':r.code,'name':str(r.amount)+' '+r.currency,'is_active':True} for r in db.scalars(select(Document).where(Document.company_id==user.company_id,Document.kind=='refund',Document.parent_id==uuid.UUID(credit),Document.status=='posted',Document.customer_id==row.customer_id))]
@router.post('/cases')
def create(data:s.CreateCase,request:Request,user:User=Depends(allowed),db:Session=Depends(get_db)):
    if v.internal(user) and not c.permitted(user,'service.write'):fail(403,'permission_denied','Complaint capture requires service write permission.')
    def execute():
        from app.onboarding.service import throttle
        throttle(db,user.company_id,'service-case:'+str(user.id),60)
        return v.create(db,data,user)
    return c.command(db,user,request.state.request_id,'service.create',data,execute)

def install(key,title,schema,permission,fn,scope):
    def execute(ident:uuid.UUID,data,request:Request,user:User=Depends(allowed),db:Session=Depends(get_db)):
        if permission and not c.permitted(user,permission):fail(403,'permission_denied','You do not have permission for this case action.')
        return c.command(db,user,request.state.request_id,'service.'+key+':'+str(ident),data,lambda:fn(db,v.case(db,ident,user),data,user))
    execute.__annotations__['data']=schema
    router.add_api_route('/cases/{ident}/'+key,execute,methods=['POST'],name='service_'+key)
for key,args in ACTIONS.items():install(key,*args)

@router.get('/dashboard')
def dashboard(user:User=Depends(require_permission('service.view')),db:Session=Depends(get_db)):
    rows=list(db.scalars(select(m.Case).where(m.Case.company_id==user.company_id)));now=utcnow();closed=[r for r in rows if r.closed_at];open_rows=[r for r in rows if not r.closed_at]
    ret=list(db.scalars(select(m.Rma).where(m.Rma.company_id==user.company_id)))
    return c.encode({'total':len(rows),'open':len(open_rows),'closed':len(closed),
        'response_breached':sum((r.responded_at or now)>r.response_due for r in rows),'resolution_breached':sum((r.closed_at or now)>r.resolution_due for r in rows),
        'sla_compliance_percent':round(100*sum(r.closed_at<=r.resolution_due for r in closed)/len(closed),1) if closed else None,
        'average_resolution_hours':round(sum((r.closed_at-r.created_at).total_seconds()/3600 for r in closed)/len(closed),2) if closed else None,
        'by_category':{k:sum(r.category==k for r in rows) for k in v.CATEGORIES},'by_status':{k:sum(r.status==k for r in rows) for k in sorted({r.status for r in rows})},
        'returns_pending_approval':sum(r.status=='pending_approval' for r in ret),
        'return_received_quantity':sum((D(receipt['quantity']) for r in ret for line in r.lines for receipt in line['receipts']),D(0)),
        'dispositions':{kind:sum((D(d['quantity']) for r in ret for line in r.lines for receipt in line['receipts'] for d in receipt['dispositions'] if d['kind']==kind),D(0)) for kind in ('restock','scrap','supplier_return')},
        'notification_status':{state:db.scalar(select(func.count(m.Notification.id)).where(m.Notification.company_id==user.company_id,m.Notification.status==state)) for state in ('queued','not_configured','submitted','retry','failed','suppressed_demo')},
        'root_causes':[{'case':r.code,'root_cause':r.root_cause} for r in rows if r.root_cause][:100],
        'weekly':__import__('app.insights',fromlist=['service_section']).service_section(db,user,now)['weekly'],
        'by_priority':{k:sum(r.priority==k for r in open_rows) for k in sorted({r.priority for r in rows})}})
from decimal import Decimal as D

@router.post('/cases/{ident}/attachments')
async def upload(ident:uuid.UUID,request:Request,file:UploadFile=File(...),user:User=Depends(allowed),db:Session=Depends(get_db)):
    c.lock(db,user);row=v.case(db,ident,user)
    if row.status=='closed':fail(409,'case_closed','Closed case evidence cannot change.')
    if v.internal(user) and not (c.permitted(user,'service.write') or c.permitted(user,'service.warehouse')):fail(403,'permission_denied','Evidence upload requires a service operator.')
    if db.scalar(select(func.count(m.Attachment.id)).where(m.Attachment.case_id==row.id))>=10:fail(409,'attachment_limit','Use at most ten evidence files per case.')
    content=await file.read(5*1024*1024+1)
    if len(content)>5*1024*1024:fail(413,'attachment_size','Evidence files must be at most 5 MB.')
    try:
        with Image.open(io.BytesIO(content)) as image:
            if image.format not in ('PNG','JPEG') or image.width*image.height>20000000:raise ValueError()
            content_type='image/png' if image.format=='PNG' else 'image/jpeg';image.verify()
    except (ValueError,UnidentifiedImageError,OSError,Image.DecompressionBombError):fail(422,'attachment_type','Upload a valid PNG or JPEG photograph.')
    evidence=m.Attachment(company_id=user.company_id,case_id=row.id,actor_id=user.id,filename=('evidence-'+uuid.uuid4().hex+('.png' if content_type=='image/png' else '.jpg')),content_type=content_type,encrypted=cipher().encrypt(content))
    db.add(evidence);row.version+=1;v.event(db,row,user,'evidence_added','A complaint evidence photograph was added.');db.commit();return {'id':evidence.id,'filename':evidence.filename}

@router.get('/cases/{ident}/attachments/{file_id}')
def download(ident:uuid.UUID,file_id:uuid.UUID,user:User=Depends(allowed),db:Session=Depends(get_db)):
    row=v.case(db,ident,user);e=v.own(db,m.Attachment,file_id,user)
    if e.case_id!=row.id:fail(404,'evidence_unavailable','This evidence is unavailable.')
    return Response(cipher().decrypt(e.encrypted),media_type=e.content_type,headers={'Content-Disposition':f'attachment; filename="{e.filename}"'})

@router.get('/tracking/{ident}')
def tracking(ident:uuid.UUID,x_service_key:str=Header(default='',max_length=100),db:Session=Depends(get_db)):
    row=db.get(m.Case,ident)
    if not row or len(x_service_key)<32 or not hmac.compare_digest(row.tracking_hash,hashlib.sha256(x_service_key.encode()).hexdigest()):fail(404,'tracking_unavailable','This private tracking link is invalid.')
    # A private email link reveals only public case history, not order financials or contact details.
    result=v.output(db,row,public=True)
    return {key:result[key] for key in ('code','subject','category','status','created_at','closed_at','response_due','resolution_due','history')}

@router.post('/notifications/retry')
def retry(request:Request,data:s.Command,user:User=Depends(require_permission('service.policy')),db:Session=Depends(get_db)):
    def execute():
        rows=list(db.scalars(select(m.Notification).where(m.Notification.company_id==user.company_id,m.Notification.status.in_(['failed','retry','not_configured']))))
        for row in rows:row.status='queued';row.attempts=0;row.next_attempt=utcnow();row.last_error=''
        return {'requeued':len(rows)}
    return c.command(db,user,request.state.request_id,'service.retry-notifications',data,execute)
