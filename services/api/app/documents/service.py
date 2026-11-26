import uuid
from datetime import timedelta
from sqlalchemy import select
from app.core.security import fail
from app.db.models import User, utcnow
from app.masters.service import check_version
from app.sales import common as c
from app.work.service import command
from . import models as m, sources as a, storage

DEFAULTS={'GENERAL':'General Attachment','SUPPLIER_CERTIFICATE':'Supplier Certificate','CUSTOMER_AGREEMENT':'Customer Agreement',
    'COMMERCIAL':'Commercial Document','RECEIVING':'Receiving Document','INVOICE':'Invoice Evidence','POD':'Proof of Delivery','RETURN':'Return Evidence'}

def seed(db,company):
    rows={r.code:r for r in db.scalars(select(m.Category).where(m.Category.company_id==company))}
    for code,name in DEFAULTS.items():
        if code not in rows:db.add(m.Category(company_id=company,code=code,name=name))
    db.flush()

def can_view(db,row,user):
    if row.company_id!=user.company_id or not c.permitted(user,'documents.view'):return False
    if row.classification=='restricted' and (a.external(user) or not c.permitted(user,'documents.restricted')):return False
    if a.external(user) and (not row.shared or not row.is_active):return False
    return bool(a.readable(db,row.entity_type,row.entity_id,user))

def get(db,ident,user,write=False):
    row=db.get(m.Document,ident,populate_existing=True)
    if not row or not can_view(db,row,user):fail(404,'document_missing','This document is unavailable.')
    if write:
        if not c.permitted(user,'documents.write'):fail(403,'document_write','Document upload permission is required.')
        a.source(db,row.entity_type,row.entity_id,user,True)
    return row

def category(db,ident,user,entity,expires):
    row=db.get(m.Category,ident)
    if not row or row.company_id!=user.company_id or not row.is_active:fail(422,'category_missing','Choose an active document category.')
    if row.requires_expiry and not expires:fail(422,'expiry_required','This document category requires an expiry date.')
    if row.code=='CUSTOMER_AGREEMENT' and entity!='customer':fail(422,'agreement_link','Link customer agreements to a customer.')
    if row.code=='SUPPLIER_CERTIFICATE' and entity not in ('supplier','supplier_application'):fail(422,'certificate_link','Link supplier certificates to a supplier or supplier application.')
    return row

def visibility(classification,shared,user):
    if classification=='restricted' and not c.permitted(user,'documents.restricted'):fail(403,'restricted_document','Restricted document permission is required.')
    if shared and (classification=='restricted' or not c.permitted(user,'documents.share')):fail(403,'document_sharing','Only authorized staff can explicitly share standard documents externally.')

def event(db,row,user,action,note,data=None):
    db.add(m.Event(company_id=row.company_id,document_id=row.id,actor_id=user.id,action=action,note=note,data=c.encode(data or {})))

def latest(db,row):
    return db.scalar(select(m.Revision).where(m.Revision.company_id==row.company_id,m.Revision.document_id==row.id,m.Revision.number==row.current_revision))

def output(db,row,user,detail=False):
    revision=latest(db,row);cat=db.get(m.Category,row.category_id);day=c.today(db,user)
    expires=revision.expires_on if revision else None
    result={key:getattr(row,key) for key in ('id','title','description','category_id','entity_type','entity_id','classification','shared','is_active','current_revision','version','created_at','updated_at')}
    can_write=bool(c.permitted(user,'documents.write') and a.readable(db,row.entity_type,row.entity_id,user,True))
    result.update(category=cat.name,source=a.info(db,row.entity_type,row.entity_id,user),can_write=can_write,
        expiry_status='archived' if not row.is_active else 'expired' if expires and expires<day else 'expiring' if expires and expires<=day+timedelta(days=30) else 'current' if expires else 'no_expiry',
        expires_on=expires,filename=revision.filename if revision else '',size_bytes=revision.size_bytes if revision else 0)
    if detail:
        result['revisions']=[{**{k:getattr(r,k) for k in ('id','number','filename','content_type','size_bytes','sha256','issued_on','expires_on','reference','note','created_at')},'uploaded_by':db.get(User,r.uploaded_by).full_name} for r in db.scalars(select(m.Revision).where(m.Revision.company_id==user.company_id,m.Revision.document_id==row.id).order_by(m.Revision.number.desc())) if not a.external(user) or r.number==row.current_revision]
        result['history']=[{'id':e.id,'action':e.action,'note':e.note,'data':e.data,'actor':db.get(User,e.actor_id).full_name,'created_at':e.created_at} for e in db.scalars(select(m.Event).where(m.Event.company_id==user.company_id,m.Event.document_id==row.id).order_by(m.Event.created_at,m.Event.id))]
    if a.external(user):
        result.pop('history',None)
        result['description']=''
        for revision in result.get('revisions',[]):
            revision['note']=''
            revision['uploaded_by']=''
    return c.encode(result)

def upload(db,data,raw,filename,user,request_id,ident=None):
    name,mime,sha=storage.validate(filename,raw);created=[]
    key='documents.upload.'+str(ident or 'new')
    # Content and filename are part of replay identity, not just multipart metadata.
    class Body:
        command_id=data.command_id
        def model_dump(self,**kwargs):return {**data.model_dump(mode='json'),'sha256':sha,'filename':name}
    def execute():
        if ident:
            row=get(db,ident,user,True);check_version(row,data.version)
            if not row.is_active:fail(409,'document_archived','Restore the document before adding a version.')
            category(db,row.category_id,user,row.entity_type,data.expires_on)
            row.current_revision+=1;row.version+=1;row.updated_at=utcnow()
        else:
            a.source(db,data.entity_type,data.entity_id,user,True);visibility(data.classification,data.shared,user)
            category(db,data.category_id,user,data.entity_type,data.expires_on)
            row=m.Document(company_id=user.company_id,title=data.title,description=data.description,category_id=data.category_id,
                entity_type=data.entity_type,entity_id=data.entity_id,classification=data.classification,shared=data.shared,created_by=user.id)
            db.add(row);db.flush()
        blob=storage.write(user.company_id,raw);created.append(blob)
        revision=m.Revision(company_id=user.company_id,document_id=row.id,number=row.current_revision,filename=name,content_type=mime,size_bytes=len(raw),sha256=sha,
            storage_key=blob,issued_on=data.issued_on,expires_on=data.expires_on,reference=data.reference,note=data.note,uploaded_by=user.id)
        db.add(revision);db.flush();event(db,row,user,'version_uploaded',data.note,{'revision':revision.number,'sha256':sha,'filename':name,'expires_on':data.expires_on})
        return output(db,row,user,True)
    try:
        # Replays must still satisfy current access controls.
        if ident:get(db,ident,user,True)
        else:
            a.source(db,data.entity_type,data.entity_id,user,True)
            visibility(data.classification,data.shared,user)
        return command(db,user,request_id,key,Body(),execute)
    except Exception:
        db.rollback()
        for blob in created:storage.path(blob).unlink(missing_ok=True)
        raise

def update(db,row,data,user):
    check_version(row,data.version)
    if not data.is_active and not c.permitted(user,'documents.manage'):fail(403,'document_archive','Document administration is required to archive evidence.')
    if row.is_active!=data.is_active and not c.permitted(user,'documents.manage'):fail(403,'document_archive','Document administration is required to restore evidence.')
    visibility(data.classification,data.shared,user)
    if row.shared!=data.shared and not c.permitted(user,'documents.share'):fail(403,'document_sharing','Document sharing permission is required.')
    category(db,data.category_id,user,row.entity_type,latest(db,row).expires_on)
    before={key:getattr(row,key) for key in ('title','description','category_id','classification','shared','is_active')}
    for key in before:setattr(row,key,getattr(data,key))
    row.version+=1;row.updated_at=utcnow();event(db,row,user,'metadata_updated',data.note,{'before':before,'after':{k:getattr(row,k) for k in before}})
    return output(db,row,user,True)
