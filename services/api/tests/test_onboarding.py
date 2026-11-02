import secrets
import uuid
from datetime import timedelta
from pathlib import Path
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from app.core.config import get_settings
from app.masters import models as master
from app.onboarding import models as m
from app.onboarding.service import eligibility
from test_procurement import procurement, send, sourcing, po_chain, action, receive
from test_sales import sales
from test_wms import inventory

@pytest.fixture
def onboard(client,procurement,db,monkeypatch,tmp_path):
    monkeypatch.setattr(get_settings(),'upload_dir',tmp_path)
    d = procurement
    cat = master.SupplierCategory(company_id=d['company'],code='REG-CAT',name='Food and packaging');db.add(cat);db.commit()
    send(client,d,'onboarding/settings','owner',slug='test-registration',title='Supplier registration',is_enabled=True)
    d['key'] = secrets.token_hex(32);d['public'] = {'X-Onboarding-Key':d['key']};d['base'] = '/api/v1/public/suppliers/test-registration'
    d['details'] = {'business_name':'New food supplier','legal_name':'New Food Supplier Pvt Ltd','registration_number':'REG-2026',
        'pan':'ABCDE1234F','gst_registered':True,'gstin':'27ABCDE1234F1Z5','address':{'line1':'1 Business Road','city':'Mumbai','country':'India'},
        'contact_name':'Supplier Contact','email':'new-supplier@example.com','phone':'9988776655','category_ids':[str(cat.id)],
        'bank_name':'Test Bank','account_holder':'New Food Supplier Pvt Ltd','bank_account':'123456789012','ifsc':'TEST0123456'}
    response = client.post(d['base']+'/start',json={'receipt_key':d['key']});assert response.status_code == 200,response.text
    d['application'] = response.json();return d

def edit(client,d,row,**changes):
    res = client.put(d['base']+'/application',headers=d['public'],json={**d['details'],**changes,'version':row['version']})
    assert res.status_code == 200,res.text
    return res.json()
def upload(client,d,row,kind,**query):
    res = client.post(d['base']+'/documents',headers=d['public'],params={'kind':kind,'version':row['version'],**query},files={'file':(kind+'.pdf',b'%PDF-1.7\nSupplier evidence','application/pdf')})
    assert res.status_code == 200,res.text
    return res.json()
def submitted(client,d):
    row = edit(client,d,d['application'])
    for kind in ('pan','gst','registration','bank_proof','compliance'):row = upload(client,d,row,kind,expires_on=str(d['day']+timedelta(days=100)))
    res = client.post(d['base']+'/submit',headers=d['public'],json={'version':row['version']});assert res.status_code == 200,res.text
    return res.json()
def verified(client,d,row):
    internal = client.get('/api/v1/onboarding/applications/'+row['id'],headers=d['owner']).json()
    for doc in internal['documents']:
        if doc['status']=='superseded':continue
        row = send(client,d,'onboarding/documents/'+doc['id']+'/verify','finance' if doc['kind']=='bank_proof' else 'buyer',version=doc['version'],decision='verified',note='Verified against independently obtained supplier evidence')
    return row
def review(client,d,row,stage,actor):return send(client,d,'onboarding/applications/'+row['id']+'/'+stage,actor,version=row['version'],decision='accept',note='Company and bank verification complete',evidence_reference='Independent contact callback REF-321')
def activated(client,d):
    row = verified(client,d,submitted(client,d));row = review(client,d,row,'procurement','manager');row = review(client,d,row,'finance','finance')
    row = send(client,d,'onboarding/applications/'+row['id']+'/approve','owner',version=row['version'],valid_until=str(d['day']+timedelta(days=90)),note='Independent final approval')
    return send(client,d,'onboarding/applications/'+row['id']+'/activate','owner',version=row['version'],note='Activate approved supplier')

def test_public_intake_private_bank_encryption_and_activation(client,onboard,db):
    d = onboard;row = activated(client,d)
    assert row['status'] == 'active' and row['supplier_id']
    from app.db.models import User
    assert db.scalar(select(User.id).where(User.email==d['details']['email'])) is None
    assert row['category_names']==['Food and packaging']
    supplier = db.get(master.Supplier,uuid.UUID(row['supplier_id']))
    assert supplier.status == 'approved' and supplier.onboarding_status == 'completed' and eligibility(db,supplier)
    assert supplier.bank_account_encrypted and '123456789012' not in supplier.bank_account_encrypted
    assert str(supplier.id) in {r['id'] for r in row['duplicate_candidates']}
    view = client.get('/api/v1/onboarding/applications/'+row['id'],headers=d['buyer']).json()
    assert not set(view['data']) & {'bank_name','account_holder','ifsc'} and not view['bank_account_masked']
    assert all(doc['kind'] != 'bank_proof' for doc in view['documents'])
    assert '123456789012' not in str(view)
    bank = client.get('/api/v1/onboarding/applications/'+row['id']+'/bank',headers=d['finance']);assert bank.json()['bank_account'] == '123456789012'
    doc = row['documents'][0]
    assert client.get('/api/v1/onboarding/documents/'+doc['id'],headers=d['buyer']).content.startswith(b'%PDF-')
    file = db.get(m.Document,uuid.UUID(doc['id']));assert not (get_settings().upload_dir/file.storage_key).read_bytes().startswith(b'%PDF-')
    assert client.get(d['base']+'/documents/'+doc['id'],headers=d['public']).content.startswith(b'%PDF-')
    assert client.get(d['base']+'/application').status_code == 401
    assert client.get('/api/v1/onboarding/applications/'+row['id'],headers=d['other']).status_code == 404

def test_reviews_are_ordered_independent_and_documents_required(client,onboard):
    d=onboard;row=edit(client,d,d['application'])
    assert client.post(d['base']+'/submit',headers=d['public'],json={'version':row['version']}).status_code == 422
    for kind in ('pan','gst','registration','bank_proof','compliance'):row=upload(client,d,row,kind)
    row=client.post(d['base']+'/submit',headers=d['public'],json={'version':row['version']}).json()
    path='/api/v1/onboarding/applications/'+row['id']
    assert client.put(d['base']+'/application',headers=d['public'],json={**d['details'],'version':row['version']}).status_code == 409
    assert client.post(path+'/procurement',headers=d['manager'],json={'command_id':str(uuid.uuid4()),'version':row['version'],'decision':'accept','note':'checked','evidence_reference':'REF-1'}).status_code == 409
    row=verified(client,d,row);row=review(client,d,row,'procurement','owner')
    res=client.post(path+'/finance',headers=d['owner'],json={'command_id':str(uuid.uuid4()),'version':row['version'],'decision':'accept','note':'checked','evidence_reference':'REF-1'})
    assert res.status_code==403
    row=review(client,d,row,'finance','finance')
    assert client.post(path+'/approve',headers=d['owner'],json={'command_id':str(uuid.uuid4()),'version':row['version'],'valid_until':d['valid'],'note':'checked'}).status_code==403
    assert client.post(path+'/activate',headers=d['owner'],json={'command_id':str(uuid.uuid4()),'version':row['version']}).status_code==409

def test_expiry_blocks_new_rfq_and_po_and_alerts_derive_current_date(client,onboard,db):
    d=onboard;row=activated(client,d)
    supplier=db.get(master.Supplier,uuid.UUID(row['supplier_id']));enrollment=db.scalar(select(m.Enrollment).where(m.Enrollment.supplier_id==supplier.id))
    # A production RFQ can target the activated canonical supplier.
    old=d['supplier_id'];d['supplier_id']=str(supplier.id)
    from test_procurement import approve
    req=send(client,d,'srm/requirements',product_id=str(d['product'].id),warehouse_id=d['warehouse_id'],quantity=5,needed_on=d['due'])
    pr=send(client,d,'srm/requisitions',needed_on=d['due'],lines=[{'requirement_id':req['id'],'quantity':5}]);pr=approve(client,d,action(client,d,pr,'submit'))
    rfq=send(client,d,'srm/rfqs',requisition_id=pr['id'],closes_on=d['today'],supplier_ids=[str(supplier.id)])
    enrollment.valid_until=d['day']-timedelta(days=1);db.commit()
    assert not eligibility(db,supplier)
    res=client.post('/api/v1/srm/documents/'+rfq['id']+'/distribute',headers=d['buyer'],json={'command_id':str(uuid.uuid4()),'version':rfq['version']})
    assert res.status_code==409 and res.json()['error']['code']=='supplier_onboarding_expired'
    alert=client.get('/api/v1/onboarding/alerts',headers=d['manager']).json()['items'][0]
    assert alert['severity']=='expired' and not alert['production_eligible']
    d['supplier_id']=old
    # Existing approved-PO accounting/receiving is not blocked by revalidation expiry.
    po=po_chain(client,d)[-1]
    existing=db.get(master.Supplier,uuid.UUID(old));e=m.Enrollment(company_id=d['company'],supplier_id=existing.id,application_id=uuid.UUID(row['id']),valid_until=d['day']-timedelta(days=1));db.add(e);db.commit()
    assert not eligibility(db,existing)
    receive(client,d,po)
    # A new PO cannot be created against an offer awarded before the expiry.
    e.valid_until=d['day']+timedelta(days=7);db.commit()
    req,pr,rfq,quote=sourcing(client,d)
    award=send(client,d,'srm/awards',quotation_id=quote['id'],note='Best valid offer')
    award=approve(client,d,award)
    e.valid_until=d['day']-timedelta(days=1);db.commit()
    res=client.post('/api/v1/srm/purchase-orders',headers=d['buyer'],json={'command_id':str(uuid.uuid4()),'award_id':award['id']})
    assert res.status_code==409 and res.json()['error']['code']=='supplier_onboarding_expired'

def test_replacement_invalidates_reviews_and_expiry_limits_approval(client,onboard):
    d=onboard;row=verified(client,d,submitted(client,d));path='onboarding/applications/'+row['id']
    row=send(client,d,path+'/request-changes','manager',version=row['version'],note='Correct bank holder and upload renewed evidence')
    row=edit(client,d,row,account_holder='Corrected holder',bank_account=None)
    assert all(doc['status']=='pending' for doc in row['documents']) and row['bank_account_masked'].endswith('9012')
    row=upload(client,d,row,'bank_proof',expires_on=d['valid'])
    assert len([doc for doc in row['documents'] if doc['kind']=='bank_proof' and doc['status']!='superseded'])==1
    row=client.post(d['base']+'/submit',headers=d['public'],json={'version':row['version']}).json();row=verified(client,d,row)
    row=review(client,d,row,'procurement','manager');row=review(client,d,row,'finance','finance')
    res=client.post('/api/v1/'+path+'/approve',headers=d['owner'],json={'command_id':str(uuid.uuid4()),'version':row['version'],'valid_until':str(d['day']+timedelta(days=91)),'note':'Approved'})
    assert res.status_code==409 and res.json()['error']['code']=='document_expired'

def test_activation_is_idempotent_and_reviewed_master_fields_protected(client,onboard,db):
    d=onboard;row=activated(client,d);supplier=db.get(master.Supplier,uuid.UUID(row['supplier_id']))
    from app.masters.registry import BY_KEY
    from app.masters.service import values
    from fastapi.encoders import jsonable_encoder
    fields=jsonable_encoder(values(BY_KEY['suppliers'],supplier,d['accounts']['owner']))
    res=client.put('/api/v1/masters/suppliers/'+str(supplier.id),headers=d['owner'],json={**fields,'bank_account':'9999999999'})
    assert res.status_code==409 and res.json()['error']['code']=='reviewed_supplier_fields'
    assert client.post(d['base']+'/start',json={'receipt_key':d['key']}).json()['id']==row['id']
    renewal_key=secrets.token_hex(32)
    payload={'command_id':str(uuid.uuid4()),'version':supplier.version,'receipt_key':renewal_key,'note':'Scheduled renewal'}
    path='/api/v1/onboarding/suppliers/'+str(supplier.id)+'/renewal'
    a=client.post(path,headers=d['manager'],json=payload);b=client.post(path,headers=d['manager'],json=payload)
    assert a.status_code==200 and a.json()==b.json()
    assert a.json()['supplier_id']==str(supplier.id) and eligibility(db,supplier)
    assert client.get(d['base']+'/application',headers={'X-Onboarding-Key':renewal_key}).json()['id']==a.json()['id']

def test_duplicate_supplier_requires_reviewed_link_and_bank_proof_private(client,onboard,db):
    d=onboard;row=verified(client,d,submitted(client,d));existing=db.get(master.Supplier,uuid.UUID(d['supplier_id']));existing.pan=d['details']['pan'];existing.name=d['details']['business_name'];db.commit()
    path='onboarding/applications/'+row['id']
    assert any(r['id']==str(existing.id) for r in row['duplicate_candidates']) is False
    row=send(client,d,path+'/link','manager',version=row['version'],supplier_id=str(existing.id),note='Same legal business, independently verified PAN')
    row=review(client,d,row,'procurement','manager');row=review(client,d,row,'finance','finance');row=send(client,d,path+'/approve','owner',version=row['version'],valid_until=d['valid'],note='Independent approval')
    row=send(client,d,path+'/activate','owner',version=row['version'])
    assert row['supplier_id']==str(existing.id)
    proof=next(doc for doc in row['documents'] if doc['kind']=='bank_proof')
    assert client.get('/api/v1/onboarding/documents/'+proof['id'],headers=d['buyer']).status_code==403
    assert client.post('/api/v1/onboarding/documents/'+proof['id']+'/verify',headers=d['buyer'],json={'command_id':str(uuid.uuid4()),'version':proof['version'],'decision':'verified','note':'Fake'}).status_code==409

def test_public_scope_formats_file_guards_and_persisted_start_limit(client,onboard,db):
    d=onboard
    assert client.get('/api/v1/public/suppliers/unknown').status_code==404
    assert client.put(d['base']+'/application',headers=d['public'],json={**d['details'],'version':1,'gstin':'27ZZZZZ1234F1Z5'}).status_code==422
    row=edit(client,d,d['application'])
    assert client.post(d['base']+'/documents',headers=d['public'],params={'kind':'pan','version':row['version']},files={'file':('bad.html',b'<script>bad</script>','text/html')}).status_code==415
    assert client.post(d['base']+'/submit',headers={'X-Onboarding-Key':secrets.token_hex(32)},json={'version':row['version']}).status_code==401
    assert client.post(d['base']+'/documents?kind=pan&version=1',headers={'Content-Length':str(12*1024*1024)},content=b'oversized').status_code==413
    for i in range(9):assert client.post(d['base']+'/start',json={'receipt_key':secrets.token_hex(32)}).status_code==200
    assert client.post(d['base']+'/start',json={'receipt_key':secrets.token_hex(32)}).status_code==429
    assert client.post(d['base']+'/start',json={'receipt_key':d['key']}).status_code==200

def test_onboarding_history_is_append_only(client,onboard,db):
    row=edit(client,onboard,onboard['application'])
    with pytest.raises(DBAPIError):
        with db.begin_nested():db.execute(text('UPDATE supplier_onboarding_events SET note = :note WHERE application_id = :id'),{'note':'tampered','id':row['id']})

def test_duplicate_cannot_activate_or_skip_canonical_identity(client,onboard,db):
    d=onboard;row=verified(client,d,submitted(client,d));existing=db.get(master.Supplier,uuid.UUID(d['supplier_id']));existing.pan=d['details']['pan'];db.commit()
    row=review(client,d,row,'procurement','manager');row=review(client,d,row,'finance','finance')
    row=send(client,d,'onboarding/applications/'+row['id']+'/approve','owner',version=row['version'],valid_until=d['valid'],note='Approved with duplicate warning unresolved')
    response=client.post('/api/v1/onboarding/applications/'+row['id']+'/activate',headers=d['owner'],json={'command_id':str(uuid.uuid4()),'version':row['version']})
    assert response.status_code==409 and response.json()['error']['code']=='duplicate_supplier'

def test_supplier_portal_renewal_cannot_target_another_supplier(client,onboard,db):
    d=onboard;row=activated(client,d)
    from app.procurement.models import SupplierAccess
    access=db.scalar(select(SupplierAccess).where(SupplierAccess.user_id==d['accounts']['vendor'].id));access.supplier_id=uuid.UUID(row['supplier_id']);db.commit()
    supplier=db.get(master.Supplier,uuid.UUID(row['supplier_id']));key=secrets.token_hex(32)
    renewal=send(client,d,'supplier/onboarding/renewal','vendor',version=supplier.version,receipt_key=key)
    assert renewal['supplier_id']==row['supplier_id']
    own=client.get('/api/v1/supplier/onboarding',headers=d['vendor']).json();assert own['application']['id']==renewal['id']
    assert client.post('/api/v1/supplier/onboarding/renewal',headers=d['vendor'],json={'command_id':str(uuid.uuid4()),'version':supplier.version,'receipt_key':secrets.token_hex(32),'supplier_id':d['supplier2_id']}).status_code==422
    assert client.get('/api/v1/onboarding/applications',headers=d['vendor']).status_code==403

def test_supplier_master_managers_cannot_grant_supplier_approval(client,onboard):
    d=onboard
    response=client.post('/api/v1/masters/suppliers',headers=d['manager'],json={'code':'NO-SELF-APPROVAL','name':'Pending legal supplier','legal_name':'Pending legal supplier','status':'approved'})
    assert response.status_code==403 and response.json()['error']['code']=='supplier_approval_authority'
    response=client.post('/api/v1/masters/suppliers',headers=d['manager'],json={'code':'PENDING-APPROVAL','name':'Pending legal supplier','legal_name':'Pending legal supplier','status':'pending'})
    assert response.status_code==200,response.text
    pending=response.json()
    response=client.put('/api/v1/masters/suppliers/'+pending['id'],headers=d['manager'],json={**pending['values'],'status':'approved'})
    assert response.status_code==403 and response.json()['error']['code']=='supplier_approval_authority'
