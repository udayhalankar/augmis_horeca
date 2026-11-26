from app.approvals.service import bridge as approval_bridge
import hashlib
import hmac
import time
import uuid
from datetime import timedelta
from types import SimpleNamespace
from sqlalchemy import delete, func, or_, select
from app.core.config import get_settings
from app.core.security import fail, hash_token
from app.db.models import Company, User, utcnow
from app.masters import models as master
from app.masters.service import allocate_number, check_version, cipher, company_record
from app.sales import common as c
from . import models as m, schemas as s

BANK = {'bank_name','account_holder','ifsc'}
EDITABLE = ('draft','changes_requested')
def settings(db,company):return db.get(m.Settings,company)
def config_output(db,company):
    row = settings(db,company)
    return {k:getattr(row,k) for k in ('slug','is_enabled','title','validity_days','alert_days','version')} if row else {
        'slug':'supplier-'+str(company)[:8],'is_enabled':False,'title':'NexaHORECA supplier registration','validity_days':365,'alert_days':30,'version':None}
def public_config(db,slug):
    row = db.scalar(select(m.Settings).join(Company,Company.id == m.Settings.company_id).where(m.Settings.slug == slug,m.Settings.is_enabled,Company.is_active))
    if not row:fail(404,'registration_unavailable','Supplier registration is unavailable.')
    return row
def lock_company(db,company):
    db.execute(select(Company.id).where(Company.id == company).with_for_update()).scalar_one()
def throttle(db,company,key,limit):
    # Persisted across workers/restarts. Caller holds the company transaction lock.
    window = int(time.time()//3600)
    digest = hmac.new(get_settings().jwt_secret.encode(),key.encode(),hashlib.sha256).hexdigest()
    db.execute(delete(m.RateBucket).where(m.RateBucket.company_id == company,m.RateBucket.window < window-1))
    row = db.get(m.RateBucket,(company,digest,window))
    if row and row.count >= limit:fail(429,'registration_rate_limit','Too many registration attempts. Please try again later.')
    if not row:row = m.RateBucket(company_id=company,key=digest,window=window,count=0);db.add(row)
    row.count += 1
def applicant(db,config,key,lock=False):
    if not key or len(key) != 64:fail(401,'application_key_required','Supply your private application recovery key.')
    if lock:lock_company(db,config.company_id)
    row = db.scalar(select(m.Application).where(m.Application.company_id == config.company_id,m.Application.token_hash == hash_token(key)).execution_options(populate_existing=True))
    if not row:fail(401,'application_key_invalid','The application recovery key is invalid.')
    return row
def documents(db,row):
    return list(db.scalars(select(m.Document).where(m.Document.application_id == row.id,m.Document.company_id == row.company_id).order_by(m.Document.created_at,m.Document.id)))
def event(db,row,action,user=None,note='',data=None):
    if data is None:
        data = {'status':row.status,'version':row.version,'snapshot':{key:value for key,value in row.data.items() if key not in BANK},
            'bank_fingerprint':hash_token(row.bank_encrypted) if row.bank_encrypted else None,
            'documents':[{'id':str(doc.id),'sha256':doc.sha256,'status':doc.status,'version':doc.version} for doc in documents(db,row)]}
    db.add(m.Event(company_id=row.company_id,application_id=row.id,actor_id=user.id if user else None,action=action,note=note,data=c.encode(data or {'status':row.status,'version':row.version})))
def doc_output(item):
    return {k:getattr(item,k) for k in ('id','kind','filename','content_type','size_bytes','sha256','expires_on','status','version','review_note','verified_by','created_at')}
def output(db,row,user=None,public=False):
    data = dict(row.data)
    bank_view = public or (user and c.permitted(user,'masters.supplier_bank.view'))
    if not bank_view:
        for key in BANK:data.pop(key,None)
    history = list(db.scalars(select(m.Event).where(m.Event.company_id == row.company_id,m.Event.application_id == row.id).order_by(m.Event.created_at,m.Event.id)))
    result = {k:getattr(row,k) for k in ('id','code','supplier_id','status','version','valid_until','created_at','updated_at')}
    result.update(data=data,bank_account_masked=('••••'+row.bank_last4) if bank_view and row.bank_last4 else '',
        category_names=list(db.scalars(select(master.SupplierCategory.name).where(master.SupplierCategory.company_id == row.company_id,
            master.SupplierCategory.id.in_([uuid.UUID(ident) for ident in row.data.get('category_ids',[])])))),
        documents=[doc_output(d) for d in documents(db,row) if bank_view or d.kind != 'bank_proof'],
        history=[{'action':e.action,'note':e.note,'created_at':e.created_at,**({} if public else {'actor_id':e.actor_id,'data':e.data})} for e in history])
    if not public:
        result.update(procurement_by=row.procurement_by,finance_by=row.finance_by,approved_by=row.approved_by)
        result['duplicate_candidates'] = duplicates(db,row)
    return c.encode(result)
def duplicates(db,row):
    if not row.data:return []
    data = row.data
    stmt = select(master.Supplier).where(master.Supplier.company_id == row.company_id,or_(master.Supplier.pan == data['pan'],
        master.Supplier.gstin == data['gstin'] if data['gstin'] else False,func.lower(master.Supplier.name) == data['business_name'].lower(),
        func.lower(master.Supplier.email) == data['email'].lower()))
    return [{'id':str(r.id),'code':r.code,'name':r.name} for r in db.scalars(stmt.limit(50))]
def finish(db,row,action,user=None,note=''):
    row.version += 1;db.flush();event(db,row,action,user,note)
    db.flush();return output(db,row,user,public=user is None)
def edit(db,row,data):
    check_version(row,data.version)
    if row.status not in EDITABLE:fail(409,'application_locked','Request changes before editing a submitted application.')
    values = data.model_dump(mode='json',exclude={'version','bank_account'})
    for ident in data.category_ids:
        cat = company_record(db,master.SupplierCategory,ident,row.company_id)
        if not cat.is_active:fail(422,'category_inactive','Choose active supplied product categories.')
    if data.bank_account:
        row.bank_encrypted = cipher().encrypt(data.bank_account.encode()).decode();row.bank_last4 = data.bank_account[-4:]
    if not row.bank_encrypted:fail(422,'bank_account_required','Supply the bank account number.')
    row.data = values;row.procurement_by = row.finance_by = row.approved_by = None;row.valid_until = None
    # Every change invalidates all previous document decisions, including a bank change.
    for doc in documents(db,row):
        if doc.status != 'superseded':doc.status = 'pending';doc.verified_by = None;doc.review_note = '';doc.version += 1
    return finish(db,row,'details_saved')
def required(row):return {'pan','registration','bank_proof','compliance'} | ({'gst'} if row.data.get('gst_registered') else set())
def validate_docs(db,row,verified=False,through=None):
    day = c.today(db,SimpleNamespace(company_id=row.company_id))
    docs = [doc for doc in documents(db,row) if doc.status != 'superseded']
    if not row.data or not row.bank_encrypted:fail(422,'details_required','Complete company and bank details first.')
    if not required(row).issubset({d.kind for d in docs}):fail(422,'documents_missing','Upload PAN, registration, bank proof, compliance and GST evidence when registered.')
    if any(d.expires_on and d.expires_on < (through or day) for d in docs):fail(409,'document_expired','A document expires before the proposed validity date. Replace it or shorten the approval period.')
    if verified and any(d.status != 'verified' for d in docs):fail(409,'documents_unverified','Every current document must be verified before review or activation.')
def submit(db,row,data):
    check_version(row,data.version)
    if row.status not in EDITABLE:fail(409,'application_state','This application is already submitted or closed.')
    validate_docs(db,row);row.status = 'submitted'
    return finish(db,row,'submitted')
def review_document(db,row,doc,data,user):
    check_version(doc,data.version)
    if row.status != 'submitted' or doc.status == 'superseded':fail(409,'document_locked','Verify current documents while the application is submitted.')
    if not data.note:fail(422,'evidence_required','Record document verification evidence or rejection reason.')
    if doc.kind == 'bank_proof' and not c.permitted(user,'onboarding.finance'):fail(403,'finance_required','Finance must verify the bank evidence.')
    if doc.kind != 'bank_proof' and not c.permitted(user,'onboarding.verify'):fail(403,'verification_required','Document verification permission is required.')
    day = c.today(db,user)
    if data.decision == 'verified' and doc.expires_on and doc.expires_on < day:fail(409,'document_expired','Expired documents cannot be verified.')
    doc.status = data.decision;doc.verified_by = user.id;doc.review_note = data.note;doc.version += 1
    return finish(db,row,'document_'+data.decision,user,data.note)
def review(db,row,data,user,stage):
    check_version(row,data.version)
    if not data.note:fail(422,'review_reason_required','Record the review decision and supporting evidence.')
    expected = 'submitted' if stage == 'procurement' else 'procurement_reviewed'
    if row.status != expected:fail(409,'review_order','Complete the preceding review stage first.')
    if stage == 'finance' and row.procurement_by == user.id:fail(403,'independent_review','Finance validation requires a different person from procurement review.')
    if data.decision == 'accept':
        validate_docs(db,row,verified=True)
        if stage == 'procurement':row.procurement_by = user.id;row.status = 'procurement_reviewed'
        else:row.finance_by = user.id;row.status = 'finance_validated'
    else:
        row.status = data.decision;row.procurement_by = row.finance_by = row.approved_by = None
    return finish(db,row,stage+'_'+data.decision,user,data.note+' | Evidence: '+data.evidence_reference)
@approval_bridge('supplier')
def approve(db,row,data,user):
    check_version(row,data.version)
    if row.status != 'finance_validated':fail(409,'approval_order','Complete procurement and finance reviews before approval.')
    if user.id in (row.procurement_by,row.finance_by):fail(403,'independent_approval','A third authorized person must approve the reviewed application.')
    if not data.note:fail(422,'approval_reason_required','Record approval evidence.')
    config = settings(db,row.company_id);day = c.today(db,user)
    if not day <= data.valid_until <= day+timedelta(days=config.validity_days):fail(422,'approval_validity','Use a current validity date within the configured revalidation period.')
    validate_docs(db,row,True,data.valid_until)
    row.approved_by = user.id;row.valid_until = data.valid_until;row.status = 'approved'
    return finish(db,row,'approved',user,data.note)
def link(db,row,data,user):
    check_version(row,data.version)
    if row.status not in ('submitted','changes_requested'):fail(409,'link_locked','Resolve duplicate suppliers before procurement review.')
    target = company_record(db,master.Supplier,data.supplier_id,row.company_id)
    if row.supplier_id and row.supplier_id != target.id:fail(409,'supplier_link_immutable','The supplier identity cannot be reassigned.')
    if not data.note:fail(422,'link_reason','Record evidence that this is the same legal supplier.')
    if target.pan and row.data.get('pan') != target.pan:fail(409,'supplier_identity','The supplier PAN does not match this application.')
    if db.scalar(select(m.Application.id).where(m.Application.company_id == row.company_id,m.Application.supplier_id == target.id,m.Application.id != row.id,m.Application.status.notin_(('active','rejected')))):
        fail(409,'renewal_exists','This supplier already has an open application.')
    row.supplier_id = target.id
    return finish(db,row,'canonical_supplier_linked',user,data.note)
def activate(db,row,data,user):
    check_version(row,data.version)
    if row.status != 'approved':fail(409,'activation_order','Only approved applications can activate a supplier.')
    validate_docs(db,row,True,row.valid_until)
    if row.valid_until < c.today(db,user):fail(409,'approval_expired','This approval expired before activation.')
    candidates = duplicates(db,row)
    if any(candidate['id'] != str(row.supplier_id) for candidate in candidates):fail(409,'duplicate_supplier','Resolve the duplicate supplier master before activation. Link the existing legal supplier during review.')
    supplier = company_record(db,master.Supplier,row.supplier_id,row.company_id) if row.supplier_id else None
    if supplier and (supplier.status == 'blocked' or not supplier.is_active):fail(409,'supplier_blocked','An administrator must resolve the supplier block before activation.')
    if not supplier:
        supplier = master.Supplier(company_id=row.company_id,code=allocate_number(db,row.company_id,'SUPPLIER'),name=row.data['business_name']);db.add(supplier);db.flush();row.supplier_id = supplier.id
    values = row.data
    supplier.name = values['business_name']
    for key in ('legal_name','gstin','pan','address','contact_name','phone','email','lead_time_days','bank_name','account_holder','ifsc'):setattr(supplier,key,values[key])
    supplier.supplied_categories = [company_record(db,master.SupplierCategory,uuid.UUID(ident),row.company_id) for ident in values['category_ids']]
    if any(not category.is_active for category in supplier.supplied_categories):fail(409,'category_inactive','A supplied category was deactivated; request updated details.')
    supplier.bank_account_encrypted = row.bank_encrypted;supplier.bank_account_last4 = row.bank_last4
    supplier.status = 'approved';supplier.onboarding_status = 'completed';supplier.is_active = True;supplier.version = (supplier.version or 0)+1
    enrollment = db.scalar(select(m.Enrollment).where(m.Enrollment.supplier_id == supplier.id,m.Enrollment.company_id == row.company_id))
    if not enrollment:enrollment = m.Enrollment(company_id=row.company_id,supplier_id=supplier.id);db.add(enrollment)
    enrollment.application_id = row.id;enrollment.valid_until = row.valid_until;row.status = 'active'
    return finish(db,row,'supplier_activated',user,data.note)
def eligibility(db,supplier):
    if not supplier.is_active or supplier.status != 'approved':return False
    enrollment = db.scalar(select(m.Enrollment).where(m.Enrollment.company_id == supplier.company_id,m.Enrollment.supplier_id == supplier.id))
    if not enrollment:return True  # Trusted Master approvals require supplier approval authority.
    application = db.get(m.Application,enrollment.application_id)
    return application.status == 'active' and enrollment.valid_until >= c.today(db,SimpleNamespace(company_id=supplier.company_id))
def require_eligible(db,supplier):
    if not eligibility(db,supplier):fail(409,'supplier_onboarding_expired','Only active approved suppliers with current onboarding validity can receive production RFQs or POs.')
def protect_master(db,item,data):
    if not item or not db.scalar(select(m.Enrollment.id).where(m.Enrollment.supplier_id == item.id)):return
    keys = ('name','legal_name','gstin','pan','address','contact_name','phone','email','bank_name','account_holder','ifsc','onboarding_status')
    changed = any(c.encode(data.get(key)) != c.encode(getattr(item,key)) for key in keys if key in data)
    changed |= bool(data.get('bank_account') or data.get('clear_bank_account'))
    changed |= set(data.get('supplied_category_ids',[])) != {category.id for category in item.supplied_categories}
    if changed:fail(409,'reviewed_supplier_fields','Update reviewed company, categories or bank details through a supplier revalidation application.')
def request_changes(db,row,data,user):
    check_version(row,data.version)
    if row.status in ('draft','active','rejected'):fail(409,'application_state','Only an open submitted application can be returned for changes.')
    if not data.note:fail(422,'reason_required','Explain the changes required.')
    row.status = 'changes_requested';row.procurement_by = row.finance_by = row.approved_by = None;row.valid_until = None
    return finish(db,row,'changes_requested',user,data.note)
def alerts(db,company,page=1):
    config = config_output(db,company);day = c.today(db,SimpleNamespace(company_id=company));cutoff = day+timedelta(days=config['alert_days'])
    query = select(m.Enrollment).where(m.Enrollment.company_id == company,m.Enrollment.valid_until <= cutoff)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    result = []
    for e in db.scalars(query.order_by(m.Enrollment.valid_until,m.Enrollment.id).offset((page-1)*25).limit(25)):
        supplier = db.get(master.Supplier,e.supplier_id)
        result.append({'supplier_id':supplier.id,'supplier_code':supplier.code,'supplier_name':supplier.name,'application_id':e.application_id,'valid_until':e.valid_until,
            'days_remaining':(e.valid_until-day).days,'severity':'expired' if e.valid_until < day else 'expiring','production_eligible':eligibility(db,supplier)})
    return c.encode({'items':result,'total':total,'page':page,'page_size':25})
