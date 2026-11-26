import uuid
from datetime import timedelta
from decimal import Decimal as D
import pytest
from sqlalchemy import select,func
from app.migration import dataset,service as v,schemas as s,models as m
from app.masters import models as master
from app.finance import posting as f,models as fm
from app.admin.models import CompanySettings,FinancialYear
from app.sales import common as c
from test_sales import sales,cmd

def setup(db,sales,accounts):
    user=accounts['owner'];day=c.today(db,user);setting=db.get(CompanySettings,user.company_id);setting.gst_enabled=False
    db.add(FinancialYear(company_id=user.company_id,name='Migration test FY',start_date=day-timedelta(days=100),end_date=day+timedelta(days=100)));db.flush()
    return user,day

def project(db,user,day,**expected):
    out=v.create_project(db,s.CreateProject(command_id=uuid.uuid4(),name='Opening books',reference='OPEN1',cutover_on=day,expected=expected),user)
    return db.get(m.Project,uuid.UUID(out['id']))

def batch(db,user,project,resource,rows):
    out=v.preview(db,project,resource,dataset.csv_bytes(rows),resource+'.csv',user,'test');return db.get(m.Batch,uuid.UUID(out['id']))

def commit(db,user,row):return v.commit_batch(db,row,s.Commit(command_id=uuid.uuid4(),version=row.version),user,'test')

def test_preview_atomicity_and_duplicate_source(client,db,sales,accounts):
    user,day=setup(db,sales,accounts);p=project(db,user,day)
    catalog=client.get('/api/v1/migration/catalog',headers=sales['owner']).json()
    assert catalog['company_today']==str(day)
    assert catalog['company_timezone']==db.get(CompanySettings,user.company_id).timezone
    rows=[{'source_key':'T1','code':'T1','name':'First territory'},{'source_key':'T2','code':'T2','name':''}]
    b=batch(db,user,p,'territories',rows)
    assert b.report['errors']==1
    assert not db.scalar(select(master.Territory.id).where(master.Territory.company_id==user.company_id,master.Territory.code=='T1'))
    with pytest.raises(Exception) as exc:commit(db,user,b)
    assert exc.value.status_code==409
    assert not db.scalar(select(master.Territory.id).where(master.Territory.company_id==user.company_id,master.Territory.code=='T1'))
    good=batch(db,user,p,'territories',rows[:1]);commit(db,user,good)
    replay=batch(db,user,p,'territories',[{**rows[0],'source_key':'T1'}]);assert replay.id==good.id
    changed=batch(db,user,p,'territories',[{**rows[0],'name':'Changed'}]);assert changed.report['errors']==1

def test_opening_reconcile_review_post_once_and_receivable(db,sales,accounts,client):
    user,day=setup(db,sales,accounts);p=project(db,user,day,ar=1250)
    b=batch(db,user,p,'opening-ar',[{'source_key':'OLD-1','customer_code':sales['customer'].code,'reference':'Old unpaid bill','issued_on':str(day-timedelta(days=60)),'due_on':str(day-timedelta(days=30)),'amount':'1250'}]);assert b.report['errors']==0;commit(db,user,b)
    assert v.reconciliation(db,p,user)[0]['ready']
    data=lambda:s.Decision(command_id=uuid.uuid4(),version=p.version,reference='Reviewed independent source totals')
    v.submit(db,p,data(),user)
    with pytest.raises(Exception) as exc:v.cutover(db,p,data(),user)
    assert exc.value.status_code==403
    reviewer=accounts['finance'];v.cutover(db,p,data(),reviewer)
    assert p.status=='completed' and f.balance(db,user,'AR')==1250
    invoice=db.scalar(select(fm.Document).where(fm.Document.company_id==user.company_id,fm.Document.kind=='opening_ar'))
    assert invoice.due_on==day-timedelta(days=30) and invoice.tax==0
    with pytest.raises(Exception):v.cutover(db,p,data(),reviewer)
    assert f.balance(db,user,'AR')==1250

def test_dataset_coherent_counts_prices_and_control_totals():
    from datetime import date
    data,images,manifest=dataset.build(date(2026,10,31))
    assert len(data['customers'])==100 and len(data['suppliers'])==20 and len(data['products'])==200 and len(images)==200
    assert len({p['code'] for p in data['products']})==200
    assert D(manifest['expected']['stock_value'])==sum(D(r['quantity'])*D(r['unit_cost']) for r in data['opening-stock'])
    assert all(D(p['standard_selling_price'])>D(p['standard_cost']) and D(p['conversion_factor'])>1 for p in data['products'])

def test_opening_stock_ap_settlement_and_no_repeated_cutover(db,sales,accounts,client):
    user,day=setup(db,sales,accounts)
    wh=master.Warehouse(company_id=user.company_id,code='IMPORT-WH',name='Opening warehouse');supplier=master.Supplier(company_id=user.company_id,code='IMPORT-SUP',name='Opening supplier',legal_name='Opening supplier',status='approved')
    db.add_all([wh,supplier]);db.flush();bin=master.Bin(company_id=user.company_id,code='IMPORT-BIN',name='Opening storage',warehouse_id=wh.id,area_type='storage');db.add(bin);db.flush()
    p=project(db,user,day,stock_quantity=10,stock_value=600,ap=1000)
    for resource,rows in [('opening-stock',[{'source_key':'STOCK1','product_code':sales['product'].code,'bin_code':bin.code,'quantity':10,'unit_cost':60}]),('opening-ap',[{'source_key':'BILL1','supplier_code':supplier.code,'reference':'OLD-BILL-1','issued_on':str(day-timedelta(days=50)),'due_on':str(day-timedelta(days=20)),'amount':1000}])]:
        b=batch(db,user,p,resource,rows);assert b.report['errors']==0;commit(db,user,b)
    v.submit(db,p,s.Decision(command_id=uuid.uuid4(),version=p.version,reference='Reviewed'),user)
    v.cutover(db,p,s.Decision(command_id=uuid.uuid4(),version=p.version,reference='Checked'),accounts['finance']);db.commit()
    assert f.balance(db,user,'STOCK')==600 and f.balance(db,user,'AP')==-1000
    from app.finance import service as fv,schemas as fs
    bank=fv.bank_create(db,fs.FinanceBank(command_id=uuid.uuid4(),code='MIGBANK',name='Bank',opening_balance=5000,reference='Bank evidence'),user)
    opening=db.scalar(select(fm.Document).where(fm.Document.company_id==user.company_id,fm.Document.kind=='bank_opening'))
    fv.review(db,opening,fs.FinanceReview(command_id=uuid.uuid4(),version=opening.version,decision='approve',reference='Checked',note='Independent review'),accounts['finance'])
    invoice=db.scalar(select(fm.Document).where(fm.Document.company_id==user.company_id,fm.Document.kind=='opening_ap'))
    payment=fv.opening_payment(db,fs.OpeningPayment(command_id=uuid.uuid4(),invoice_id=invoice.id,bank_account_id=bank['id'],amount=800,paid_on=day,reference='OLD-AP-SETTLE'),user)
    with pytest.raises(Exception) as exc,db.begin_nested():fv.opening_payment(db,fs.OpeningPayment(command_id=uuid.uuid4(),invoice_id=invoice.id,bank_account_id=bank['id'],amount=300,paid_on=day,reference='OVER'),user)
    assert exc.value.status_code==409
    payment=db.get(fm.Document,uuid.UUID(payment['id']));fv.review(db,payment,fs.FinanceReview(command_id=uuid.uuid4(),version=payment.version,decision='approve',reference='Checked bank evidence',note='Independent check'),accounts['finance'])
    assert f.available(db,invoice)==200 and f.balance(db,user,'AP')==-200
    debit=fv.debit_note(db,fs.DebitNote(command_id=uuid.uuid4(),invoice_id=invoice.id,amount=200,tax=0,reference='OLD-CREDIT',note='Historical supplier adjustment'),user)
    row=db.get(fm.Document,uuid.UUID(debit['id']));fv.review(db,row,fs.FinanceReview(command_id=uuid.uuid4(),version=row.version,decision='approve',reference='Checked credit',note='Independent check'),accounts['finance'])
    assert f.available(db,invoice)==0 and f.balance(db,user,'AP')==0

def test_api_scope_templates_validation_and_transaction_freeze(db,sales,accounts,client):
    user,day=setup(db,sales,accounts);p=project(db,user,day);db.commit()
    assert client.get('/api/v1/migration/catalog',headers=sales['field']).status_code==403
    assert client.get('/api/v1/migration/projects/'+str(p.id)+'/report',headers=sales['other']).status_code==404
    template=client.get('/api/v1/migration/templates/products.csv',headers=sales['owner']);assert template.status_code==200 and 'purchase_uom_code' in template.text and 'password' not in template.text
    assert client.post('/api/v1/sales/orders',headers=sales['owner'],json=cmd(customer_id=str(sales['customer'].id),lines=[{'product_id':str(sales['product'].id),'quantity':1}])).status_code==409
    upload=client.post(f'/api/v1/migration/projects/{p.id}/preview/users',headers=sales['owner'],files={'file':('users.csv',b'source_key,email,password\nX,x@example.com,secret\n','text/csv')});assert upload.status_code==422
    assert client.get('/api/v1/migration/demo/logins',headers=sales['field']).status_code==403

def test_controls_mismatch_blocks_review_and_old_operational_data(db,sales,accounts):
    user,day=setup(db,sales,accounts);p=project(db,user,day,ar=100)
    assert not v.reconciliation(db,p,user)[0]['ready']
    with pytest.raises(Exception) as exc:v.submit(db,p,s.Decision(command_id=uuid.uuid4(),version=p.version,reference='Unchecked'),user)
    assert exc.value.status_code==409


@pytest.mark.parametrize('content',[b'source_key,code,name\nA,T1\n',b'source_key,code,name\nA,T1,Territory,extra\n'])
def test_csv_column_mismatch_has_line_error_and_creates_no_batch(client,db,sales,accounts,content):
    user,day=setup(db,sales,accounts);p=project(db,user,day);db.commit()
    response=client.post(f'/api/v1/migration/projects/{p.id}/preview/territories',headers=sales['owner'],files={'file':('territories.csv',content,'text/csv')})
    assert response.status_code==422 and 'CSV line 2' in response.text
    assert not db.scalar(select(m.Batch.id).where(m.Batch.project_id==p.id))


def test_csv_explicit_empty_cells_and_streamed_row_limit():
    from app.migration.importer import parse_csv
    from fastapi import HTTPException
    assert parse_csv(b'source_key,code,name\nA,T1,\n')==[{'source_key':'A','code':'T1'}]
    with pytest.raises(HTTPException) as error:parse_csv(('source_key\n'+'row\n'*2001).encode())
    assert error.value.status_code==413


@pytest.mark.parametrize('status',['draft','in_review'])
def test_migration_freezes_logistics_and_event_dispatch_then_resumes(client,db,sales,accounts,status):
    from app.business_events import models as em,service as events
    from app.procurement.models import Requirement
    user,day=setup(db,sales,accounts);p=project(db,user,day)
    if status=='in_review':v.submit(db,p,s.Decision(command_id=uuid.uuid4(),version=p.version,reference='Review zero opening totals'),user)
    warehouse=master.Warehouse(company_id=user.company_id,code='MIG-PAUSED',name='Migration freeze warehouse');db.add(warehouse);db.flush()
    source=events.emit(db,user,'inventory.shortage','product',sales['product'].id,{'warehouse_id':warehouse.id,'product_id':sales['product'].id,'quantity':5},'migration-pause-test')
    db.commit()
    response=client.post('/api/v1/logistics/deliveries',headers=sales['owner'],json=cmd(order_id=str(uuid.uuid4()),planned_date=str(day)))
    assert response.status_code==409 and 'migration_in_progress' in response.text
    assert v.opening_in_progress(db,user.company_id) and not v.opening_in_progress(db,accounts['other'].company_id)
    assert events.dispatch_company(db,user.company_id)==0
    delivery=db.scalar(select(em.Delivery).where(em.Delivery.event_id==source.id))
    assert delivery.status=='pending' and delivery.attempts==0
    assert not db.scalar(select(Requirement.id).where(Requirement.company_id==user.company_id))
    assert any('business events' in message for message in v.reconciliation(db,p,user)[0]['issues'])
    if status=='in_review':v.return_project(db,p,s.Decision(command_id=uuid.uuid4(),version=p.version,reference='Review',note='Return before abandoning'),user)
    v.abandon(db,p,s.Decision(command_id=uuid.uuid4(),version=p.version,reference='Cancel',note='Existing operational handoff requires normal processing'),user);db.commit()
    assert events.dispatch_company(db,user.company_id)==1
    db.refresh(delivery);assert delivery.status=='processed' and delivery.attempts==1
    assert db.scalar(select(Requirement.quantity).where(Requirement.company_id==user.company_id))==5
