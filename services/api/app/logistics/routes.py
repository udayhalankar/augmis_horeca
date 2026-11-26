import uuid
from datetime import date
from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, select, or_
from sqlalchemy.orm import Session
from cryptography.fernet import InvalidToken
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.models import User
from app.db.session import get_db
from app.masters import models as master
from app.masters.service import cipher
from app.sales import common as c, models as sales
from app.wms.routes import shape
from . import models as m, schemas as s, service as l

router=APIRouter(prefix='/api/v1/logistics',tags=['Logistics & proof of delivery'])
read=require_permission('logistics.view')
full=require_permission('logistics.all.view')

@router.get('/catalog')
def catalog(user:User=Depends(read)):
    entries=[('deliveries','Create delivery from packed order',s.CreateDelivery,'logistics.manage','new'),
        ('runs','Create delivery run',s.PlanRun,'logistics.manage','new'),('freight','Register freight bill',s.FreightInput,'logistics.freight','new'),
        ('collection-terms','Confirm collection terms',s.CollectionTerms,'logistics.manage','delivery'),
        ('cancel-run','Cancel planned run',s.Version,'logistics.manage','run'),('coordinates','Correct delivery location',s.Coordinates,'logistics.manage','delivery'),
        ('run-edit','Edit run / assignments',s.EditRun,'logistics.manage','run'),('sequence','Sequence / assign stops',s.Stops,'logistics.manage','run'),
        ('start','Start delivery run',s.StartRun,'logistics.drive','run'),('complete','End delivery run',s.Version,'logistics.drive','run'),
        ('check-in','Start stop / GPS check-in',s.CheckIn,'logistics.drive','delivery'),('pod','Record proof of delivery',s.POD,'logistics.drive','delivery'),
        ('reschedule','Reschedule delivery',s.Reschedule,'logistics.manage','delivery'),('return','Receive undelivered stock',s.ReturnStock,'logistics.return','delivery'),
        ('cancel','Cancel delivery plan',s.Version,'logistics.manage','delivery'),('review','Independent finance verification',s.Review,'logistics.finance','finance')]
    return [{'key':key,'title':title,'scope':scope,'schema':shape(schema),'can_manage':c.permitted(user,permission)} for key,title,schema,permission,scope in entries]

@router.get('/lookups/{resource}')
def lookup(resource:str,q:str=Query(default='',max_length=100),include:uuid.UUID|None=None,page:int=Query(default=1,ge=1),user:User=Depends(full),db:Session=Depends(get_db)):
    models={'drivers':master.Driver,'vehicles':master.Vehicle,'warehouses':master.Warehouse,'transporters':master.Transporter,'return-bins':master.Bin,
        'packed-orders':sales.SalesOrder,'unassigned-deliveries':m.Delivery,'completed-runs':m.Run}
    model=models.get(resource)
    if not model:fail(404,'lookup_unavailable','Unknown logistics lookup.')
    stmt=select(model).where(model.company_id==user.company_id)
    if include:stmt=stmt.where(model.id==include)
    else:
        if model==sales.SalesOrder:stmt=stmt.where(model.status=='packed',~select(m.Delivery.id).where(m.Delivery.order_id==model.id).exists())
        elif model==m.Delivery:stmt=stmt.where(model.run_id.is_(None),model.status=='draft')
        elif model==m.Run:stmt=stmt.where(model.status=='completed',model.transporter_id.is_not(None),~select(m.Freight.id).where(m.Freight.run_id==model.id).exists())
        else:
            stmt=stmt.where(model.is_active)
            if model==master.Bin:stmt=stmt.where(model.area_type.in_(['returns','hold']))
        stmt=stmt.where(model.code.icontains(q,autoescape=True) if not hasattr(model,'name') else or_(model.code.icontains(q,autoescape=True),model.name.icontains(q,autoescape=True)))
    rows=list(db.scalars(stmt.order_by(model.code,model.id).offset((page-1)*50).limit(50)))
    return [{'id':r.id,'code':r.code,'name':getattr(r,'name',None) or (r.snapshot['customer']['name'] if model==sales.SalesOrder else r.data['customer']['name'] if model==m.Delivery else r.code),'is_active':True} for r in rows]

@router.get('/runs')
def runs(day:date|None=None,status:str=Query(default='',max_length=24),page:int=Query(default=1,ge=1),user:User=Depends(read),db:Session=Depends(get_db)):
    stmt=l.run_query(db,user)
    if day or not l.internal(user):stmt=stmt.where(m.Run.run_date==(day or c.today(db,user)))
    if status:stmt=stmt.where(m.Run.status==status)
    total=db.scalar(select(func.count()).select_from(stmt.subquery()))
    return {'items':[l.run_output(db,r,user) for r in db.scalars(stmt.order_by(m.Run.run_date.desc(),m.Run.code).offset((page-1)*25).limit(25))],'total':total,'page':page,'page_size':25}

@router.get('/runs/{ident}')
def get_run(ident:uuid.UUID,user:User=Depends(read),db:Session=Depends(get_db)):return l.run_output(db,l.run(db,ident,user),user)

@router.get('/deliveries')
def deliveries(q:str=Query(default='',max_length=100),status:str=Query(default='',max_length=24),page:int=Query(default=1,ge=1),user:User=Depends(read),db:Session=Depends(get_db)):
    stmt=select(m.Delivery).where(m.Delivery.company_id==user.company_id)
    if not l.internal(user):stmt=stmt.where(m.Delivery.run_id.in_(select(m.Run.id).where(m.Run.company_id==user.company_id,m.Run.driver_id==l.driver(db,user).id)))
    if status:stmt=stmt.where(m.Delivery.status==status)
    if q:stmt=stmt.where(or_(m.Delivery.code.icontains(q,autoescape=True),m.Delivery.data['order_code'].astext.icontains(q,autoescape=True),m.Delivery.data['customer']['name'].astext.icontains(q,autoescape=True)))
    total=db.scalar(select(func.count()).select_from(stmt.subquery()))
    return {'items':[l.delivery_output(db,r,user) for r in db.scalars(stmt.order_by(m.Delivery.created_at.desc(),m.Delivery.id).offset((page-1)*25).limit(25))],'total':total,'page':page,'page_size':25}

@router.get('/deliveries/{ident}')
def get_delivery(ident:uuid.UUID,user:User=Depends(read),db:Session=Depends(get_db)):return l.delivery_output(db,l.delivery(db,ident,user),user)

@router.post('/deliveries/{ident}/evidence')
async def upload(ident:uuid.UUID,request:Request,kind:str=Query(pattern='^(photo|signature)$'),file:UploadFile=File(...),user:User=Depends(require_permission('logistics.drive')),db:Session=Depends(get_db)):
    content=await file.read(5*1024*1024+1)
    c.lock(db,user);row=l.delivery(db,ident,user)
    result=l.upload(db,row,user,kind,file.filename,file.content_type,content);db.commit();return result

@router.get('/evidence/{ident}')
def evidence(ident:uuid.UUID,user:User=Depends(read),db:Session=Depends(get_db)):
    e=l.owned(db,m.Evidence,ident,user);l.delivery(db,e.delivery_id,user)
    try:content=cipher().decrypt(e.encrypted)
    except InvalidToken:fail(503,'pod_evidence_unavailable','The POD evidence cannot be decrypted. Contact your administrator.')
    return Response(content,media_type=e.content_type,headers={'Cache-Control':'no-store','Content-Disposition':"attachment; filename=pod-evidence."+('png' if e.content_type=='image/png' else 'jpg')})

@router.get('/kpis')
def kpis(starts_on:date,ends_on:date,user:User=Depends(full),db:Session=Depends(get_db)):
    if ends_on<starts_on or (ends_on-starts_on).days>366:fail(422,'kpi_period','Choose an ordered reporting period of at most 366 days.')
    return l.kpis(db,user,starts_on,ends_on)

@router.get('/handoffs')
def handoffs(page:int=Query(default=1,ge=1),user:User=Depends(full),db:Session=Depends(get_db)):
    stmt=select(m.Event).where(m.Event.company_id==user.company_id,m.Event.kind.in_(['delivery.completed','collection.recorded','collection.reviewed','freight.reviewed']))
    return {'items':[c.encode({'id':r.id,'kind':r.kind,'delivery_id':r.delivery_id,'run_id':r.run_id,'data':r.data,'created_at':r.created_at}) for r in db.scalars(stmt.order_by(m.Event.created_at.desc()).offset((page-1)*25).limit(25))],
        'total':db.scalar(select(func.count()).select_from(stmt.subquery())),'page':page,'page_size':25}

@router.get('/{kind}')
def finance_records(kind:str,page:int=Query(default=1,ge=1),user:User=Depends(full),db:Session=Depends(get_db)):
    model={'collections':m.Collection,'freight':m.Freight}.get(kind)
    if not model:fail(404,'logistics_resource','Unknown logistics list.')
    stmt=select(model).where(model.company_id==user.company_id)
    return {'items':[l.finance_output(r) for r in db.scalars(stmt.order_by(model.created_at.desc()).offset((page-1)*25).limit(25))],
        'total':db.scalar(select(func.count()).select_from(stmt.subquery())),'page':page,'page_size':25}

def register(path,key,schema,permission,execute,model=None):
    if model:
        def endpoint(ident:uuid.UUID,data,request:Request,user:User=Depends(require_permission(permission)),db:Session=Depends(get_db)):
            def work():
                row=l.run(db,ident,user) if model==m.Run else l.delivery(db,ident,user) if model==m.Delivery else l.owned(db,model,ident,user)
                return execute(db,row,data,user)
            return c.command(db,user,request.state.request_id,f'logistics.{key}.{ident}',data,work)
    else:
        def endpoint(data,request:Request,user:User=Depends(require_permission(permission)),db:Session=Depends(get_db)):
            return c.command(db,user,request.state.request_id,'logistics.'+key,data,lambda:execute(db,data,user))
    endpoint.__annotations__['data']=schema;endpoint.__name__='logistics_'+key.replace('-','_')
    router.add_api_route(path,endpoint,methods=['POST'])

register('/deliveries','create_delivery',s.CreateDelivery,'logistics.manage',l.create_delivery)
register('/runs','create_run',s.PlanRun,'logistics.manage',l.plan_run)
register('/freight','freight',s.FreightInput,'logistics.freight',l.freight)
for key,schema,permission,method in [('edit',s.EditRun,'logistics.manage',lambda db,r,d,u:l.plan_run(db,d,u,r)),
    ('sequence',s.Stops,'logistics.manage',l.sequence),('start',s.StartRun,'logistics.drive',l.start_run),('complete',s.Version,'logistics.drive',l.complete_run)]:
    register('/runs/{ident}/'+key,'run_'+key,schema,permission,method,m.Run)
for key,schema,permission,method in [('check-in',s.CheckIn,'logistics.drive',l.check_in),('pod',s.POD,'logistics.drive',l.record_pod),
    ('reschedule',s.Reschedule,'logistics.manage',l.reschedule),('return',s.ReturnStock,'logistics.return',l.return_stock),('cancel',s.Version,'logistics.manage',l.cancel_delivery)]:
    register('/deliveries/{ident}/'+key,'delivery_'+key,schema,permission,method,m.Delivery)
for kind,model in [('collections',m.Collection),('freight',m.Freight)]:
    register('/'+kind+'/{ident}/review',kind+'_review',s.Review,'logistics.finance',l.review,model)

register('/runs/{ident}/cancel-run','cancel_run',s.Version,'logistics.manage',l.cancel_run,m.Run)
register('/deliveries/{ident}/coordinates','coordinates',s.Coordinates,'logistics.manage',l.coordinates,m.Delivery)

register('/deliveries/{ident}/collection-terms','collection_terms',s.CollectionTerms,'logistics.manage',l.collection_terms,m.Delivery)
