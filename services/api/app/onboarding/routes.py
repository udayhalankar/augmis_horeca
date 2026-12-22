import hashlib
import re
import uuid
from datetime import date
from pathlib import Path
from fastapi import APIRouter, Depends, File, Header, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from app.api.dependencies import current_user, require_permission
from app.core.config import get_settings
from app.core.security import fail, hash_token
from app.db.models import User
from app.db.session import get_db
from app.masters import models as master
from app.masters.service import audit, check_version, cipher, company_record
from app.sales import common as c
from . import models as m, schemas as s, service as v

router = APIRouter(prefix='/api/v1',tags=['Supplier registration & onboarding'])
read = require_permission('onboarding.view')
def shape(model):
    result = model.model_json_schema()
    for key in ('command_id','version','receipt_key'):result['properties'].pop(key,None)
    result['required'] = [key for key in result.get('required',[]) if key not in ('command_id','version','receipt_key')]
    return result
def config(db,slug):return v.public_config(db,slug)

@router.get('/public/suppliers/{slug}')
def public(slug:str,db:Session=Depends(get_db)):
    row = config(db,slug)
    return {'title':row.title,'slug':row.slug,'schema':shape(s.Details),'document_kinds':['pan','gst','registration','bank_proof','compliance','catalogue'],
        'categories':[{'id':r.id,'name':r.name} for r in db.scalars(select(master.SupplierCategory).where(master.SupplierCategory.company_id == row.company_id,master.SupplierCategory.is_active).order_by(master.SupplierCategory.name))]}

@router.post('/public/suppliers/{slug}/start')
def start(slug:str,data:s.Start,request:Request,db:Session=Depends(get_db)):
    cfg = config(db,slug);v.lock_company(db,cfg.company_id)
    row = db.scalar(select(m.Application).where(m.Application.company_id == cfg.company_id,m.Application.token_hash == hash_token(data.receipt_key)))
    if not row:
        v.throttle(db,cfg.company_id,'start:'+(request.client.host if request.client else 'unknown'),10)
        row = m.Application(company_id=cfg.company_id,code=v.allocate_number(db,cfg.company_id,'SUPPLIER_APPLICATION','SUPREG'),token_hash=hash_token(data.receipt_key));db.add(row);db.flush();v.event(db,row,'started')
        if data.invite:
            from app.supplier_finder.routes import mark_registered
            mark_registered(db,cfg.company_id,data.invite,row)
    db.flush();result = v.output(db,row,public=True);db.commit();return result

@router.get('/public/suppliers/{slug}/application')
def application(slug:str,key:str|None=Header(default=None,alias='X-Onboarding-Key'),db:Session=Depends(get_db)):
    return v.output(db,v.applicant(db,config(db,slug),key),public=True)

@router.put('/public/suppliers/{slug}/application')
def update(slug:str,data:s.Edit,key:str|None=Header(default=None,alias='X-Onboarding-Key'),db:Session=Depends(get_db)):
    row = v.applicant(db,config(db,slug),key,True);result = v.edit(db,row,data);db.commit();return result

@router.post('/public/suppliers/{slug}/submit')
def submit(slug:str,data:s.PublicVersion,key:str|None=Header(default=None,alias='X-Onboarding-Key'),db:Session=Depends(get_db)):
    row = v.applicant(db,config(db,slug),key,True);result = v.submit(db,row,data);db.commit();return result

@router.post('/public/suppliers/{slug}/documents')
async def upload(slug:str,kind:s.DocumentKind,version:int=Query(ge=1),expires_on:date|None=None,file:UploadFile=File(),key:str|None=Header(default=None,alias='X-Onboarding-Key'),db:Session=Depends(get_db)):
    # Read the bounded upload before taking the company lock.
    raw = await file.read(10*1024*1024+1);await file.close()
    if not raw or len(raw)>10*1024*1024:fail(413,'file_size','Choose a nonempty file up to 10 MB.')
    filename = re.sub(r'[^\w .()-]','_',Path(file.filename or 'document').name)[:200];ext = Path(filename).suffix.lower()
    types = {'.pdf':('application/pdf',raw.startswith(b'%PDF-')),'.png':('image/png',raw.startswith(b'\x89PNG\r\n\x1a\n')),'.jpg':('image/jpeg',raw.startswith(b'\xff\xd8\xff')),'.jpeg':('image/jpeg',raw.startswith(b'\xff\xd8\xff'))}
    if ext not in types or not types[ext][1]:fail(415,'file_type','Choose a valid PDF, PNG or JPEG document.')
    row = v.applicant(db,config(db,slug),key,True);check_version(row,version)
    if row.status not in v.EDITABLE:fail(409,'application_locked','Request changes before replacing documents.')
    if expires_on and expires_on < c.today(db,row):fail(422,'document_expired','Upload a current document.')
    docs = v.documents(db,row)
    if len(docs)>=50:fail(409,'document_limit','This application has reached its document revision limit. Contact procurement.')
    v.throttle(db,row.company_id,'files:'+str(row.id),40)
    for old in docs:
        if old.kind == kind and old.status != 'superseded':old.status = 'superseded';old.version += 1
    storage = get_settings().upload_dir.resolve();storage.mkdir(parents=True,exist_ok=True)
    storage_key = 'supplier-'+uuid.uuid4().hex;target = storage/storage_key
    target.write_bytes(cipher().encrypt(raw))
    try:
        doc = m.Document(company_id=row.company_id,application_id=row.id,kind=kind,filename=filename,content_type=types[ext][0],size_bytes=len(raw),storage_key=storage_key,sha256=hashlib.sha256(raw).hexdigest(),expires_on=expires_on)
        db.add(doc);db.flush();result = v.finish(db,row,'document_uploaded',note=kind)
        db.commit();return result
    except Exception:
        target.unlink(missing_ok=True);raise

def file_response(doc):
    root = get_settings().upload_dir.resolve();target = (root/doc.storage_key).resolve()
    if not target.is_relative_to(root) or not target.is_file():fail(404,'file_unavailable','This compliance document is unavailable.')
    raw = cipher().decrypt(target.read_bytes())
    return Response(raw,media_type=doc.content_type,headers={'Content-Disposition':"attachment; filename*=UTF-8''"+__import__('urllib.parse',fromlist=['quote']).quote(doc.filename),'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

@router.get('/public/suppliers/{slug}/documents/{ident}')
def public_download(slug:str,ident:uuid.UUID,key:str|None=Header(default=None,alias='X-Onboarding-Key'),db:Session=Depends(get_db)):
    row = v.applicant(db,config(db,slug),key);doc = company_record(db,m.Document,ident,row.company_id)
    if doc.application_id != row.id:fail(404,'document_unavailable','This document is unavailable.')
    return file_response(doc)

@router.get('/onboarding/catalog')
def catalog(user:User=Depends(read)):
    return {'settings':shape(s.SettingsInput),'review':shape(s.Review),'verify':shape(s.Verification),'approve':shape(s.Approval),'activate':shape(s.Version),'link':shape(s.Link),'details':shape(s.Details)}

@router.get('/onboarding/settings')
def get_settings_route(user:User=Depends(read),db:Session=Depends(get_db)):return v.config_output(db,user.company_id)

@router.post('/onboarding/settings')
def save_settings(data:s.SettingsInput,request:Request,user:User=Depends(require_permission('onboarding.manage')),db:Session=Depends(get_db)):
    def execute():
        row = v.settings(db,user.company_id)
        if row:check_version(row,data.version);row.version += 1
        elif data.version is not None:fail(409,'settings_conflict','Reload registration settings.')
        else:row = m.Settings(company_id=user.company_id);db.add(row)
        for key in ('slug','title','is_enabled','validity_days','alert_days'):setattr(row,key,getattr(data,key))
        db.flush();return v.config_output(db,user.company_id)
    return c.command(db,user,request.state.request_id,'onboarding.settings',data,execute)

@router.get('/onboarding/applications')
def listing(q:str=Query(default='',max_length=100),status:str='',page:int=Query(default=1,ge=1),user:User=Depends(read),db:Session=Depends(get_db)):
    stmt = select(m.Application).where(m.Application.company_id == user.company_id)
    if status:stmt = stmt.where(m.Application.status == status)
    if q:stmt = stmt.where(or_(m.Application.code.icontains(q,autoescape=True),m.Application.data['business_name'].astext.icontains(q,autoescape=True)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    return {'items':[v.output(db,row,user) for row in db.scalars(stmt.order_by(m.Application.updated_at.desc(),m.Application.id).offset((page-1)*25).limit(25))],'total':total,'page':page,'page_size':25}

@router.get('/onboarding/applications/{ident}')
def detail(ident:uuid.UUID,user:User=Depends(read),db:Session=Depends(get_db)):return v.output(db,company_record(db,m.Application,ident,user.company_id),user)

@router.get('/onboarding/alerts')
def alerts(page:int=Query(default=1,ge=1),user:User=Depends(read),db:Session=Depends(get_db)):return v.alerts(db,user.company_id,page)

@router.get('/onboarding/documents/{ident}')
def download(ident:uuid.UUID,request:Request,user:User=Depends(read),db:Session=Depends(get_db)):
    doc = company_record(db,m.Document,ident,user.company_id)
    if doc.kind == 'bank_proof' and not c.permitted(user,'masters.supplier_bank.view'):fail(403,'bank_private','Finance permission is required to view bank evidence.')
    audit(db,user,request.state.request_id,'onboarding.document_download','supplier-application',doc.application_id,after={'document_id':str(doc.id)});db.commit();return file_response(doc)

@router.get('/onboarding/applications/{ident}/bank')
def bank(ident:uuid.UUID,request:Request,user:User=Depends(require_permission('onboarding.finance')),db:Session=Depends(get_db)):
    row = company_record(db,m.Application,ident,user.company_id)
    if not c.permitted(user,'masters.supplier_bank.view'):fail(403,'bank_private','Bank view permission is required.')
    audit(db,user,request.state.request_id,'onboarding.bank_revealed','supplier-application',row.id);db.commit()
    return {'bank_account':cipher().decrypt(row.bank_encrypted.encode()).decode() if row.bank_encrypted else ''}

def register_action(key,model,permission,handler):
    def action(ident:uuid.UUID,data,request:Request,user:User=Depends(require_permission(permission)),db:Session=Depends(get_db)):
        def execute():return handler(db,company_record(db,m.Application,ident,user.company_id),data,user)
        return c.command(db,user,request.state.request_id,'onboarding.'+key+':'+str(ident),data,execute)
    action.__annotations__['data'] = model
    router.add_api_route('/onboarding/applications/{ident}/'+key,action,methods=['POST'],name='onboarding_'+key,operation_id='onboarding_'+key)
register_action('procurement',s.Review,'onboarding.procurement',lambda db,r,d,u:v.review(db,r,d,u,'procurement'))
register_action('finance',s.Review,'onboarding.finance',lambda db,r,d,u:v.review(db,r,d,u,'finance'))
register_action('approve',s.Approval,'onboarding.approve',v.approve)
register_action('activate',s.Version,'onboarding.activate',v.activate)
register_action('link',s.Link,'onboarding.procurement',v.link)
register_action('request-changes',s.Version,'onboarding.procurement',v.request_changes)

@router.post('/onboarding/documents/{ident}/verify')
def verify(ident:uuid.UUID,data:s.Verification,request:Request,user:User=Depends(read),db:Session=Depends(get_db)):
    def execute():
        doc = company_record(db,m.Document,ident,user.company_id)
        return v.review_document(db,company_record(db,m.Application,doc.application_id,user.company_id),doc,data,user)
    return c.command(db,user,request.state.request_id,'onboarding.verify:'+str(ident),data,execute)

def renew(db,supplier,data):
    check_version(supplier,data.version)
    if db.scalar(select(m.Application.id).where(m.Application.company_id == supplier.company_id,m.Application.supplier_id == supplier.id,m.Application.status.notin_(('active','rejected')))):
        fail(409,'renewal_exists','This supplier already has an open revalidation application.')
    enrollment = db.scalar(select(m.Enrollment).where(m.Enrollment.company_id == supplier.company_id,m.Enrollment.supplier_id == supplier.id))
    previous = db.get(m.Application,enrollment.application_id) if enrollment else None
    row = m.Application(company_id=supplier.company_id,supplier_id=supplier.id,code=v.allocate_number(db,supplier.company_id,'SUPPLIER_APPLICATION','SUPREG'),token_hash=hash_token(data.receipt_key),
        data=dict(previous.data) if previous else {},bank_encrypted=supplier.bank_account_encrypted,bank_last4=supplier.bank_account_last4)
    db.add(row);db.flush();v.event(db,row,'revalidation_started');return row

@router.post('/onboarding/suppliers/{ident}/renewal')
def renewal(ident:uuid.UUID,data:s.Renewal,request:Request,user:User=Depends(require_permission('onboarding.procurement')),db:Session=Depends(get_db)):
    def execute():return v.output(db,renew(db,company_record(db,master.Supplier,ident,user.company_id),data),user)
    return c.command(db,user,request.state.request_id,'onboarding.renewal:'+str(ident),data,execute)

@router.get('/supplier/onboarding')
def supplier_status(user:User=Depends(require_permission('srm.portal')),db:Session=Depends(get_db)):
    from app.procurement.common import identity
    supplier = identity(db,user)
    row = db.scalar(select(m.Application).where(m.Application.company_id == user.company_id,m.Application.supplier_id == supplier.id).order_by(m.Application.created_at.desc(),m.Application.id).limit(1))
    return {'supplier_id':supplier.id,'supplier_version':supplier.version,'production_eligible':v.eligibility(db,supplier),'registration':v.config_output(db,user.company_id),
        'application':v.output(db,row,public=True) if row else None}

@router.post('/supplier/onboarding/renewal')
def supplier_renewal(data:s.Renewal,request:Request,user:User=Depends(require_permission('srm.portal')),db:Session=Depends(get_db)):
    from app.procurement.common import identity
    def execute():return v.output(db,renew(db,identity(db,user),data),public=True)
    return c.command(db,user,request.state.request_id,'onboarding.portal_renewal',data,execute)
