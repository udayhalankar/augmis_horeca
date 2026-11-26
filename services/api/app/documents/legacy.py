"""Read-through catalogue of existing linked evidence. Original workflows stay authoritative."""
import hashlib
from sqlalchemy import select
from app.core.security import fail
from app.masters.service import cipher,company_record
from app.sales import common as c
from . import sources as a, storage

def registry():
    from app.masters.models import ProductAttachment
    from app.crm.models import ExpenseAttachment
    from app.onboarding.models import Document
    from app.logistics.models import Evidence
    from app.customer_service.models import Attachment
    from app.commerce.models import EnquiryAttachment
    return {'product':(ProductAttachment,'product','product_id'), 'expense':(ExpenseAttachment,'expense','expense_id'),
        'supplier_compliance':(Document,'supplier_application','application_id'), 'pod':(Evidence,'pod','delivery_id'),
        'case':(Attachment,'customer_case','case_id'), 'packaging':(EnquiryAttachment,'packaging_enquiry','enquiry_id')}

def permitted(db,kind,row,user):
    if c.permitted(user,'commerce.customer') or c.permitted(user,'srm.portal'):return False
    _,entity,field=registry()[kind]
    if kind=='product' and not row.is_active:return False
    return bool(a.readable(db,entity,getattr(row,field),user))

def listing(db,user,entity='',entity_id=None):
    result=[]
    for kind,(model,source,field) in registry().items():
        if entity and source!=entity:continue
        stmt=select(model).where(model.company_id==user.company_id)
        if entity_id:stmt=stmt.where(getattr(model,field)==entity_id)
        for row in db.scalars(stmt):
            if not permitted(db,kind,row,user):continue
            result.append(c.encode({'id':str(row.id),'kind':kind,'filename':getattr(row,'filename','POD '+getattr(row,'kind','evidence')),
                'content_type':row.content_type,'size_bytes':getattr(row,'size_bytes',getattr(row,'size',None)),
                'created_at':row.created_at,'expires_on':getattr(row,'expires_on',None),'status':getattr(row,'status','source_controlled'),
                'source':a.info(db,source,getattr(row,field),user),'download_path':f'/documents/legacy/{kind}/{row.id}'}))
    return sorted(result,key=lambda r:(r['created_at'],r['id']),reverse=True)

def download(db,kind,ident,user):
    entry=registry().get(kind)
    if not entry:fail(404,'legacy_document','This evidence is unavailable.')
    row=company_record(db,entry[0],ident,user.company_id)
    if not permitted(db,kind,row,user):fail(404,'legacy_document','This evidence is unavailable.')
    if hasattr(row,'storage_key'):
        raw=storage.read(row.storage_key,encrypted=kind=='supplier_compliance',sha=getattr(row,'sha256',None))
    else:
        from cryptography.fernet import InvalidToken
        try:raw=cipher().decrypt(row.encrypted)
        except InvalidToken:fail(503,'legacy_integrity','The source evidence cannot be decrypted.')
        sha=getattr(row,'sha256',None)
        if sha and hashlib.sha256(raw).hexdigest()!=sha:fail(503,'legacy_integrity','The source evidence failed its integrity check.')
    return raw,row.content_type,getattr(row,'filename','pod-evidence.'+('png' if row.content_type=='image/png' else 'jpg'))
