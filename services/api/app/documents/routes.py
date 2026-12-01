import uuid
from datetime import date,timedelta
from urllib.parse import quote
from fastapi import APIRouter,Depends,File,Form,Query,Request,UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy import select,or_
from sqlalchemy.orm import Session
from app.api.dependencies import current_user,require_permission
from app.db.session import get_db
from app.core.security import fail
from app.masters.service import check_version
from app.sales import common as c
from . import models as m,schemas as s,service as v,sources as a,storage,legacy

router=APIRouter(prefix='/api/v1/documents',tags=['Document management'],dependencies=[Depends(require_permission('documents.view'))])

@router.get('/catalog')
def catalog(user=Depends(current_user),db:Session=Depends(get_db)):
    c.lock(db,user);v.seed(db,user.company_id);db.commit()
    return {'entities':{k:label for k,(label,_) in a.TYPES.items()},
        'categories':[c.encode({'id':r.id,'name':r.name,'code':r.code,'requires_expiry':r.requires_expiry,'is_active':r.is_active,'version':r.version}) for r in db.scalars(select(m.Category).where(m.Category.company_id==user.company_id).order_by(m.Category.name))],
        'can_write':c.permitted(user,'documents.write') and not a.external(user),'can_manage':c.permitted(user,'documents.manage'),
        'can_restrict':c.permitted(user,'documents.restricted'),'can_share':c.permitted(user,'documents.share'),'external':a.external(user),'max_bytes':storage.LIMIT}

@router.get('/lookups/{entity}')
def lookups(entity:str,q:str=Query(default='',max_length=100),include:uuid.UUID|None=None,write:bool=False,page:int=Query(default=1,ge=1),user=Depends(current_user),db:Session=Depends(get_db)):
    model=a.model_for(entity)
    if not model:fail(404,'document_source','Unknown related record type.')
    if write and not c.permitted(user,'documents.write'):fail(403,'document_write','Document write permission is required.')
    stmt=select(model).where(model.company_id==user.company_id)
    if include:stmt=stmt.where(model.id==include)
    if entity in ('rfq','po','supplier_invoice','supplier_quotation'):stmt=stmt.where(model.kind=={'rfq':'rfq','po':'po','supplier_invoice':'invoice','supplier_quotation':'quotation'}[entity])
    if entity=='requisition':stmt=stmt.where(model.kind=='requisition')
    if entity=='grn':stmt=stmt.where(model.kind=='receiving')
    if entity=='invoice':stmt=stmt.where(model.kind.in_(['customer_invoice','supplier_invoice','opening_ar','opening_ap']))
    if q and not include:
        columns=[getattr(model,k) for k in ('name','code','title','description','reference') if hasattr(model,k)]
        stmt=stmt.where(or_(*(column.ilike('%'+q+'%') for column in columns)))
    ordering=next((getattr(model,k) for k in ('code','name','title','created_at') if hasattr(model,k)),model.id)
    stmt=stmt.order_by(ordering,model.id)
    result=[]
    for row in db.scalars(stmt):
        if not a.readable(db,entity,row.id,user,write):continue
        info=a.describe(row,entity)
        if not include and q.casefold() not in (info['name']+' '+info['code']).casefold():continue
        result.append({'id':str(row.id),'name':info['name'],'code':info['code'],'is_active':True})
        if len(result)>=page*50:break
    return result[(page-1)*50:page*50]

def filtered(db,user,q='',entity='',entity_id=None,category_id=None,status='active',expiry=''):
    stmt=select(m.Document).where(m.Document.company_id==user.company_id)
    if entity:stmt=stmt.where(m.Document.entity_type==entity)
    if entity_id:stmt=stmt.where(m.Document.entity_id==entity_id)
    if category_id:stmt=stmt.where(m.Document.category_id==category_id)
    if status in ('active','archived'):stmt=stmt.where(m.Document.is_active==(status=='active'))
    if q:stmt=stmt.where(m.Document.title.ilike('%'+q+'%'))
    result=[];day=c.today(db,user)
    for row in db.scalars(stmt.order_by(m.Document.updated_at.desc(),m.Document.id)):
        if not v.can_view(db,row,user):continue
        latest=v.latest(db,row)
        if expiry=='expired' and not (latest.expires_on and latest.expires_on<day):continue
        if expiry=='expiring' and not (latest.expires_on and day<=latest.expires_on<=day+timedelta(days=30)):continue
        result.append(row)
    return result

@router.get('/records')
def records(q:str=Query(default='',max_length=100),entity:str='',entity_id:uuid.UUID|None=None,category_id:uuid.UUID|None=None,status:str='active',expiry:str='',page:int=Query(default=1,ge=1),user=Depends(current_user),db:Session=Depends(get_db)):
    rows=filtered(db,user,q,entity,entity_id,category_id,status,expiry)
    return {'items':[v.output(db,r,user) for r in rows[(page-1)*25:page*25]],'total':len(rows),'page':page,'page_size':25}

@router.get('/dashboard')
def dashboard(user=Depends(current_user),db:Session=Depends(get_db)):
    rows=filtered(db,user,status='all');active=[r for r in rows if r.is_active]
    states=[v.output(db,r,user)['expiry_status'] for r in active]
    return {'active':len(active),'archived':len(rows)-len(active),'expired':states.count('expired'),'expiring':states.count('expiring'),
        'by_entity':{key:sum(r.entity_type==key for r in active) for key in a.TYPES}}

@router.get('/records/{ident}')
def detail(ident:uuid.UUID,user=Depends(current_user),db:Session=Depends(get_db)):
    return v.output(db,v.get(db,ident,user),user,True)

def payload(model,value):
    try:return model.model_validate_json(value)
    except ValidationError as error:raise RequestValidationError(error.errors()) from error

async def upload_file(db,user,request,file,metadata,ident=None):
    try:raw=await file.read(storage.LIMIT+1)
    finally:await file.close()
    data=payload(s.VersionUpload if ident else s.Upload,metadata)
    return v.upload(db,data,raw,file.filename,user,request.state.request_id,ident)

@router.post('/upload')
async def upload(request:Request,metadata:str=Form(max_length=16000),file:UploadFile=File(),user=Depends(require_permission('documents.write')),db:Session=Depends(get_db)):
    return await upload_file(db,user,request,file,metadata)

@router.post('/records/{ident}/versions')
async def version(ident:uuid.UUID,request:Request,metadata:str=Form(max_length=16000),file:UploadFile=File(),user=Depends(require_permission('documents.write')),db:Session=Depends(get_db)):
    return await upload_file(db,user,request,file,metadata,ident)

@router.post('/records/{ident}/metadata')
def metadata(ident:uuid.UUID,data:s.Metadata,request:Request,user=Depends(require_permission('documents.write')),db:Session=Depends(get_db)):
    v.get(db,ident,user,True)
    return v.command(db,user,request.state.request_id,'documents.metadata.'+str(ident),data,lambda:v.update(db,v.get(db,ident,user,True),data,user))

def file_response(raw,mime,filename):
    return Response(raw,media_type=mime,headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(filename),'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':"sandbox; default-src 'none'"})

@router.get('/records/{ident}/versions/{number}/download')
def download(ident:uuid.UUID,number:int,request:Request,user=Depends(current_user),db:Session=Depends(get_db)):
    row=v.get(db,ident,user)
    if a.external(user) and number!=row.current_revision:fail(404,'document_version','This document version is unavailable.')
    revision=db.scalar(select(m.Revision).where(m.Revision.document_id==row.id,m.Revision.company_id==user.company_id,m.Revision.number==number))
    if not revision:fail(404,'document_version','This document version is unavailable.')
    raw=storage.read(revision.storage_key,sha=revision.sha256)
    # Downloads are also auditable; file revisions themselves remain immutable.
    from app.masters.service import audit
    audit(db,user,request_id=request.state.request_id,action='documents.downloaded',entity='documents',entity_id=row.id,after={'revision':number,'sha256':revision.sha256});db.commit()
    return file_response(raw,revision.content_type,revision.filename)

@router.post('/categories')
def create_category(data:s.CategoryInput,request:Request,user=Depends(require_permission('documents.manage')),db:Session=Depends(get_db)):
    def execute():
        row=m.Category(company_id=user.company_id,code=data.code,name=data.name,requires_expiry=data.requires_expiry,is_active=data.is_active);db.add(row);db.flush();return {'id':str(row.id),'version':row.version}
    return v.command(db,user,request.state.request_id,'documents.category',data,execute)

@router.post('/categories/{ident}')
def update_category(ident:uuid.UUID,data:s.CategoryInput,request:Request,user=Depends(require_permission('documents.manage')),db:Session=Depends(get_db)):
    def execute():
        row=db.get(m.Category,ident)
        if not row or row.company_id!=user.company_id:fail(404,'category_missing','This category is unavailable.')
        check_version(row,data.version)
        if row.code!=data.code:fail(422,'category_code','Category codes cannot be changed.')
        row.name=data.name;row.requires_expiry=data.requires_expiry;row.is_active=data.is_active;row.version+=1;return {'id':str(row.id),'version':row.version}
    return v.command(db,user,request.state.request_id,'documents.category.'+str(ident),data,execute)

@router.get('/legacy')
def existing(entity:str='',entity_id:uuid.UUID|None=None,page:int=Query(default=1,ge=1),user=Depends(current_user),db:Session=Depends(get_db)):
    rows=legacy.listing(db,user,entity,entity_id);return {'items':rows[(page-1)*25:page*25],'total':len(rows),'page':page,'page_size':25}

@router.get('/legacy/{kind}/{ident}')
def existing_download(kind:str,ident:uuid.UUID,request:Request,user=Depends(current_user),db:Session=Depends(get_db)):
    content=legacy.download(db,kind,ident,user)
    from app.masters.service import audit
    audit(db,user,request.state.request_id,'documents.legacy_downloaded','legacy-document',ident,after={'source':kind});db.commit()
    return file_response(*content)
