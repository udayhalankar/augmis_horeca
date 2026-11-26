import json
import uuid
from datetime import date,timedelta
from types import SimpleNamespace
import pytest
from sqlalchemy import select,text
from sqlalchemy.exc import DBAPIError
from app.documents import models as m,storage,service as v
from test_sales import sales,cmd,create
from test_commerce import shop

PDF=b'%PDF-1.4\nControlled document test\n%%EOF'

@pytest.fixture
def documents(client,sales,db,tmp_path,monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(),'upload_dir',tmp_path)
    monkeypatch.setattr(storage,'get_settings',lambda:SimpleNamespace(upload_dir=tmp_path))
    catalog=client.get('/api/v1/documents/catalog',headers=sales['owner']);assert catalog.status_code==200,catalog.text
    return {r['code']:r['id'] for r in catalog.json()['categories']}

def upload(client,sales,categories,actor='owner',raw=PDF,filename='agreement.pdf',**changes):
    body=cmd(**{'title':'Customer packaging supply agreement','category_id':categories['CUSTOMER_AGREEMENT'],'entity_type':'customer','entity_id':str(sales['customer'].id),'note':'Signed agreement received.',**changes})
    return client.post('/api/v1/documents/upload',headers=sales[actor],data={'metadata':json.dumps(body)},files={'file':(filename,raw,'application/pdf')})

def test_upload_replay_versions_download_immutable_evidence(client,sales,documents,db):
    command=str(uuid.uuid4());r=upload(client,sales,documents,command_id=command,expires_on='2027-12-31');assert r.status_code==200,r.text
    doc=r.json();assert doc['current_revision']==1
    assert upload(client,sales,documents,command_id=command,expires_on='2027-12-31').json()==doc
    assert upload(client,sales,documents,command_id=command,expires_on='2027-12-31',raw=PDF+b'changed').status_code==409
    url='/api/v1/documents/records/'+doc['id']
    data=cmd(version=doc['version'],note='Renewed agreement with corrected schedule.',expires_on='2028-12-31')
    r=client.post(url+'/versions',headers=sales['owner'],data={'metadata':json.dumps(data)},files={'file':('agreement-v2.pdf',PDF+b'\nRevision 2','application/pdf')});assert r.status_code==200,r.text
    updated=r.json();assert updated['current_revision']==2 and len(updated['revisions'])==2
    for number,raw in [(1,PDF),(2,PDF+b'\nRevision 2')]:
        download=client.get(url+f'/versions/{number}/download',headers=sales['owner']);assert download.status_code==200,download.text;assert download.content==raw
        assert download.headers['content-disposition'].startswith('attachment;')
    revision=db.scalar(select(m.Revision).where(m.Revision.document_id==uuid.UUID(doc['id']),m.Revision.number==1))
    assert PDF not in storage.path(revision.storage_key).read_bytes()
    for table in ('document_revisions','document_events'):
        with pytest.raises(DBAPIError):
            with db.begin_nested():db.execute(text(f'DELETE FROM {table} WHERE document_id=:id'),{'id':uuid.UUID(doc['id'])})

def test_rejects_bad_files_bad_sources_cross_company_and_scoped_customers(client,sales,documents,db):
    assert upload(client,sales,documents,raw=b'<script>bad</script>',filename='bad.html').status_code==415
    assert upload(client,sales,documents,raw=b'not an image',filename='fake.png').status_code==415
    assert upload(client,sales,documents,raw=b'').status_code==413
    assert upload(client,sales,documents,entity_id=str(uuid.uuid4())).status_code==404
    assert upload(client,sales,documents,entity_type='rfq',entity_id=str(sales['customer'].id)).status_code==404
    r=upload(client,sales,documents);assert r.status_code==200,r.text
    assert client.get('/api/v1/documents/records/'+r.json()['id'],headers=sales['other']).status_code==404
    sales['customer'].sales_executive_id=None;db.commit()
    assert client.get('/api/v1/documents/records/'+r.json()['id'],headers=sales['field']).status_code==404

def test_metadata_category_expiry_and_archive_controls(client,sales,documents,db):
    r=client.post('/api/v1/documents/categories',headers=sales['owner'],json=cmd(code='EXPIRING_AGREEMENT',name='Expiring Agreement',requires_expiry=True));assert r.status_code==200,r.text
    assert upload(client,sales,documents,category_id=r.json()['id']).status_code==422
    doc=upload(client,sales,documents).json()
    body={k:doc[k] for k in ('version','title','description','category_id','classification','shared','is_active')}
    r=client.post('/api/v1/documents/records/'+doc['id']+'/metadata',headers=sales['owner'],json=cmd(**{**body,'is_active':False},note='Retained historical evidence; agreement replaced.'));assert r.status_code==200,r.text
    assert not r.json()['is_active']
    assert client.post('/api/v1/documents/records/'+doc['id']+'/metadata',headers=sales['owner'],json=cmd(**body,note='Stale metadata update')).status_code==409
    # Archiving retains historical downloads for authorized internal users.
    assert client.get('/api/v1/documents/records/'+doc['id']+'/versions/1/download',headers=sales['owner']).content==PDF

def test_restricted_document_does_not_bypass_business_scope(client,sales,documents):
    r=upload(client,sales,documents,classification='restricted');assert r.status_code==200,r.text
    ident=r.json()['id']
    assert client.get('/api/v1/documents/records/'+ident,headers=sales['field']).status_code==404
    # Finance can read Customer Master and restricted evidence, but cannot read unrelated companies.
    assert client.get('/api/v1/documents/records/'+ident,headers=sales['finance']).status_code==200
    assert upload(client,sales,documents,actor='field',classification='restricted').status_code==403
    assert upload(client,sales,documents,classification='restricted',shared=True).status_code==422

def test_integrity_failure_never_returns_tampered_bytes(client,sales,documents,db):
    doc=upload(client,sales,documents).json();row=db.scalar(select(m.Revision).where(m.Revision.document_id==uuid.UUID(doc['id'])))
    storage.path(row.storage_key).write_bytes(b'tampered')
    r=client.get('/api/v1/documents/records/'+doc['id']+'/versions/1/download',headers=sales['owner']);assert r.status_code==503 and b'tampered' not in r.content

def test_sales_documents_link_to_exact_quotation_and_order(client,sales,documents):
    for kind,collection in [('quotation','quotations'),('so','orders')]:
        source=create(client,sales,collection)
        r=upload(client,sales,documents,category_id=documents['COMMERCIAL'],entity_type=kind,entity_id=source['id']);assert r.status_code==200,r.text
        assert r.json()['source']['code']==source['code']
        assert client.get('/api/v1/documents/records?entity='+kind+'&entity_id='+source['id'],headers=sales['field']).json()['total']==1

def test_all_operational_links_use_real_related_records_without_posting_transactions(client,sales,documents,db):
    from app.db.models import utcnow
    from app.masters import models as master
    from app.procurement.models import Document as Purchase
    from app.wms.models import Operation,Ledger
    from app.finance.models import Document as Invoice,Journal
    from app.logistics.models import Delivery
    from app.customer_service.models import Case,Rma
    company=sales['company'];owner=sales['accounts']['owner'].id;day=date.fromisoformat(sales['today'])
    supplier=master.Supplier(company_id=company,code='DOC-SUPPLIER',name='Document Supplier',legal_name='Document Supplier LLP')
    rfq=Purchase(company_id=company,code='DOC-RFQ',kind='rfq',status='draft',currency='INR',created_by=owner)
    po=Purchase(company_id=company,code='DOC-PO',kind='po',status='draft',currency='INR',created_by=owner)
    grn=Operation(company_id=company,code='DOC-GRN',kind='receiving',status='completed',created_by=owner)
    invoice=Invoice(company_id=company,code='DOC-INVOICE',kind='customer_invoice',status='posted',posted_on=day,currency='INR',created_by=owner,customer_id=sales['customer'].id)
    db.add_all([supplier,rfq,po,grn,invoice]);db.flush()
    order=create(client,sales);ident=uuid.UUID(order['id'])
    delivery=Delivery(company_id=company,code='DOC-DELIVERY',order_id=ident,planned_date=day,promised_date=day,status='draft',created_by=owner,latitude=12.9,longitude=77.5,data={})
    case=Case(company_id=company,code='DOC-CASE',order_id=ident,customer_id=sales['customer'].id,created_by=owner,category='quality',priority='normal',subject='Review packaging quality',description='Supporting return evidence',complainant='Customer contact',email='contact@example.com',phone='9000000000',response_due=utcnow()+timedelta(hours=4),resolution_due=utcnow()+timedelta(days=2),lines=[],tracking_hash=uuid.uuid4().hex)
    db.add_all([delivery,case]);db.flush();rma=Rma(company_id=company,code='DOC-RMA',case_id=case.id,created_by=owner,status='pending_approval',lines=[],reference='Return supporting documents');db.add(rma);db.commit()
    for kind,row in [('supplier',supplier),('rfq',rfq),('po',po),('grn',grn),('invoice',invoice),('pod',delivery),('rma',rma)]:
        r=upload(client,sales,documents,entity_type=kind,entity_id=str(row.id),category_id=documents['GENERAL']);assert r.status_code==200,(kind,r.text)
        assert r.json()['entity_id']==str(row.id)
    assert not list(db.scalars(select(Ledger).where(Ledger.company_id==company)))
    assert not list(db.scalars(select(Journal).where(Journal.company_id==company)))

def test_shared_customer_document_exposes_only_current_revision_and_no_internal_history(client,sales,documents,shop):
    doc=upload(client,sales,documents,shared=True).json();path='/api/v1/documents/records/'+doc['id']
    r=client.get(path,headers=shop['buyer']);assert r.status_code==200,r.text
    data=cmd(version=doc['version'],note='Renewed customer-facing agreement.')
    r=client.post(path+'/versions',headers=sales['owner'],data={'metadata':json.dumps(data)},files={'file':('new-agreement.pdf',PDF+b'new','application/pdf')});assert r.status_code==200,r.text
    external=client.get(path,headers=shop['buyer']).json();assert len(external['revisions'])==1 and external['revisions'][0]['number']==2
    assert 'history' not in external
    assert external['description']=='' and external['revisions'][0]['note']=='' and external['revisions'][0]['uploaded_by']==''
    assert client.get(path+'/versions/1/download',headers=shop['buyer']).status_code==404
    assert client.get(path+'/versions/2/download',headers=shop['buyer']).status_code==200
    assert client.get(path,headers=shop['unlinked']).status_code==404
    assert client.post('/api/v1/documents/upload',headers=shop['buyer'],data={'metadata':'{}'},files={'file':('test.pdf',PDF)}).status_code==403

def test_managed_expiry_task_respects_document_access_and_renewal_resolves_it(client,sales,documents,db):
    from app.work import service as work,models as wm
    day=date.fromisoformat(sales['today']);doc=upload(client,sales,documents,classification='restricted',expires_on=str(day-timedelta(days=1))).json()
    work.sync(db,sales['company']);db.commit()
    task=db.scalar(select(wm.Task).where(wm.Task.source_key=='document_expiry:managed:'+doc['id']));assert task and task.assigned_to
    assert client.get('/api/v1/work/tasks/'+str(task.id),headers=sales['field']).status_code==404
    assert client.get('/api/v1/work/tasks/'+str(task.id),headers=sales['owner']).status_code==200
    data=cmd(version=doc['version'],expires_on=str(day+timedelta(days=365)),note='Renewal certificate received and retained.')
    r=client.post('/api/v1/documents/records/'+doc['id']+'/versions',headers=sales['owner'],data={'metadata':json.dumps(data)},files={'file':('renewed.pdf',PDF+b'renewed')});assert r.status_code==200,r.text
    work.sync(db,sales['company']);db.commit();db.refresh(task);assert task.status=='resolved'

def test_existing_product_evidence_is_discoverable_without_copying_or_losing_source_controls(client,sales,documents,db):
    source='/api/v1/masters/products/'+str(sales['product'].id)+'/files'
    r=client.post(source,headers=sales['owner'],files={'file':('specification.txt',b'Paper packaging specification','text/plain')});assert r.status_code==200,r.text
    ident=r.json()['id'];rows=client.get('/api/v1/documents/legacy?entity=product',headers=sales['owner']).json()['items'];assert len(rows)==1 and rows[0]['id']==ident
    assert client.get('/api/v1/documents/legacy/product/'+ident,headers=sales['owner']).content==b'Paper packaging specification'
    assert not list(db.scalars(select(m.Document).where(m.Document.company_id==sales['company'])))
    client.delete(source+'/'+ident,headers=sales['owner'])
    assert client.get('/api/v1/documents/legacy/product/'+ident,headers=sales['owner']).status_code==404

def test_upload_replay_rechecks_later_restricted_classification(client,sales,documents):
    command=str(uuid.uuid4());r=upload(client,sales,documents,actor='field',command_id=command);assert r.status_code==200,r.text
    doc=r.json();body={k:doc[k] for k in ('version','title','description','category_id','classification','shared','is_active')}
    body.update(classification='restricted',note='Agreement is now restricted to authorized reviewers.')
    r=client.post('/api/v1/documents/records/'+doc['id']+'/metadata',headers=sales['owner'],json=cmd(**body));assert r.status_code==200,r.text
    assert upload(client,sales,documents,actor='field',command_id=command).status_code==404

def test_lookup_search_filters_before_source_authorization_and_pages_are_bounded(client,sales,documents,db,monkeypatch):
    from app.masters.models import Customer
    from app.documents import sources
    company=sales['company']
    for n in range(120):db.add(Customer(company_id=company,code=f'LOOKUP-{n:03}',name=f'Lookup restaurant {n}',legal_name=f'Lookup restaurant {n} LLP'))
    db.commit();original=sources.readable;checked=[]
    def track(db,kind,ident,user,write=False):
        checked.append(ident);return original(db,kind,ident,user,write)
    monkeypatch.setattr(sources,'readable',track)
    r=client.get('/api/v1/documents/lookups/customer?q=LOOKUP-119&write=true',headers=sales['owner']);assert r.status_code==200,r.text
    assert len(r.json())==1 and r.json()[0]['code']=='LOOKUP-119' and len(checked)==1
    checked.clear();r=client.get('/api/v1/documents/lookups/customer?write=true',headers=sales['owner']);assert len(r.json())==50 and len(checked)==50
