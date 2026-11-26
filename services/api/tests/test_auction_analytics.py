import csv,io,uuid,zipfile
from datetime import date
from decimal import Decimal as D
import pytest
from sqlalchemy import select,text,event
from sqlalchemy.exc import DBAPIError
from app.auctions import models as m,schemas as s
from app.db.models import AuditEvent
from test_auction_awards import closed,commercial_room,recommend,review
from test_auction_live import room
from test_auction_participants import published,invite,qualify,post
from test_auctions import auction_data
from test_sales import sales,cmd
from test_wms import inventory
from test_procurement import procurement


@pytest.fixture
def baseline_closed(auction_data,request):
    amount=getattr(request,'param','9000.00');data=auction_data[0]
    auction_data[1]['savings_baseline']={'amount':amount,'reference':'Verified packaging budget INDIA-BASE-28','recorded_on':data['today']}
    return request.getfixturevalue('closed')


def dashboard(client,data,auction):
    response=client.get('/api/v1/auctions/analytics',params={'auction_id':auction['id']},headers=data['buyer']);assert response.status_code==200,response.text
    return response.json()


@pytest.mark.parametrize('baseline_closed',['9000.00','7000.00'],indirect=True)
def test_dashboard_queues_savings_and_exports_reconcile_to_approved_award(client,baseline_closed,db):
    data,auction,parts,now,first,second=baseline_closed
    info=dashboard(client,data,auction);assert info['all_history'] and info['metrics']['completed']==1 and info['metrics']['awaiting_evaluation']==1
    assert info['metrics']['accepted_bids']==2 and info['metrics']['supplier_participations']==2
    assert info['metrics']['baseline_awards']==0
    before=client.get('/api/v1/auctions/export/comparison/csv',params={'auction_id':auction['id']},headers=data['buyer']);assert before.headers['X-Report-Rows']=='0'
    private=client.get('/api/v1/supplier/auctions/'+parts[0]['id'],headers=data['vendor']).json()
    assert 'savings_baseline' not in private['config'] and 'INDIA-BASE-28' not in str(private)
    award=recommend(client,data,auction,second['bid']['id']);assert dashboard(client,data,auction)['metrics']['awaiting_award_approval']==1
    review(client,data,award)
    info=dashboard(client,data,auction);savings=info['items'][0]['negotiated_savings'];expected=D(auction['config']['savings_baseline']['amount'])-D('7190')
    assert D(savings['amount'])==expected and D(info['metrics']['negotiated_savings'])==expected
    assert info['items'][0]['po_status']=='draft' and info['items'][0]['selected_supplier']
    assert info['metrics']['awaiting_award_approval']==0 and info['metrics']['baseline_awards']==1
    for kind in ('history','comparison','awards'):
        response=client.get('/api/v1/auctions/export/'+kind+'/csv',params={'auction_id':auction['id']},headers=data['buyer']);assert response.status_code==200,response.text
        rows=list(csv.DictReader(io.StringIO(response.content.decode('utf-8-sig'))));assert len(rows)==int(response.headers['X-Report-Rows']) and rows
        assert all(row['Auction']==auction['code'] for row in rows)
        if kind=='awards':assert D(rows[0]['Negotiated award savings'])==expected and rows[0]['Standard PO']==info['items'][0]['po_code']
        excel=client.get('/api/v1/auctions/export/'+kind+'/xlsx',params={'auction_id':auction['id']},headers=data['buyer']);assert excel.status_code==200,excel.text
        with zipfile.ZipFile(io.BytesIO(excel.content)) as book:assert b'INDIA-BASE-28' in book.read('xl/worksheets/sheet1.xml') if kind=='awards' else 'xl/workbook.xml' in book.namelist()


def test_export_security_safe_cells_immutable_history_and_baseline_lock(client,baseline_closed,db):
    data,auction,parts,now,first,second=baseline_closed
    for path in ('analytics','export/history/csv','export/comparison/xlsx','export/awards/csv'):
        assert client.get('/api/v1/auctions/'+path,headers=data['vendor']).status_code==403
        assert client.get('/api/v1/auctions/'+path,params={'auction_id':auction['id']},headers=data['other']).status_code==404
    record=m.Event(company_id=data['company'],auction_id=uuid.UUID(auction['id']),actor_id=data['accounts']['buyer'].id,revision=1,action='test_evidence',note='=HYPERLINK("https://invalid.example")')
    db.add(record);db.commit()
    response=client.get('/api/v1/auctions/export/history/csv',params={'auction_id':auction['id']},headers=data['buyer']);assert "'=HYPERLINK" in response.content.decode('utf-8-sig')
    assert 'no-store' in response.headers['Cache-Control']
    audit=db.scalar(select(AuditEvent).where(AuditEvent.company_id==data['company'],AuditEvent.action=='auction.export'))
    assert audit is not None
    for table,ident,column,value in [('sourcing_auction_events',record.id,'note',"'changed'"),('audit_events',audit.id,'action',"'changed'")]:
        with pytest.raises(DBAPIError),db.begin_nested():db.execute(text(f'UPDATE {table} SET {column}={value} WHERE id=:id'),{'id':ident})
    payload={key:value for key,value in auction['config'].items() if key in s.Configuration.model_fields}
    payload.update(title=auction['title'],source_id=auction['source_id'],owner_id=auction['owner_id'],version=auction['version'],savings_baseline={'amount':'999999','reference':'Retroactive baseline','recorded_on':data['today']})
    assert client.put('/api/v1/auctions/'+auction['id'],headers=data['buyer'],json=cmd(**payload)).status_code==409


def test_full_report_date_filters_invalid_parameters_and_no_invented_savings(client,closed):
    data,auction,parts,now,first,second=closed
    award=recommend(client,data,auction,second['bid']['id']);review(client,data,award)
    info=dashboard(client,data,auction);assert info['items'][0]['negotiated_savings'] is None and info['metrics']['baseline_awards']==0
    opening=date.fromisoformat(auction['config']['opens_at'][:10])
    assert client.get('/api/v1/auctions/analytics',params={'starts_on':'2099-01-01'},headers=data['buyer']).json()['items']==[]
    assert client.get('/api/v1/auctions/analytics?starts_on=2026-01-01&starts_on=2026-01-02',headers=data['buyer']).status_code==422
    assert client.get('/api/v1/auctions/analytics?starts_on=2099-01-01&ends_on=2026-01-01',headers=data['buyer']).status_code==422
    assert client.get('/api/v1/auctions/analytics?status=unknown',headers=data['buyer']).status_code==422
    assert client.get('/api/v1/auctions/analytics?unexpected=x',headers=data['buyer']).status_code==422


def test_dashboard_populated_query_budget_and_upcoming_counts(client,published,db):
    data,auction,coverage=published
    from app.auctions.analytics import Dataset
    from app.db.models import User
    from app.procurement import models as pm
    from time import perf_counter
    original=db.get(m.Auction,uuid.UUID(auction['id']))
    for i in range(25):
        pr=pm.Document(company_id=data['company'],code='BENCH-PR-'+str(i),kind='requisition',status='approved',created_by=original.created_by,currency='INR')
        db.add(pr);db.flush();db.add(m.Auction(company_id=data['company'],code='BENCH-RA-'+str(i),title='Packaging benchmark '+str(i),status='scheduled',
            source_id=pr.id,requisition_id=pr.id,created_by=original.created_by,owner_id=original.owner_id,edited_by=original.edited_by,config=dict(original.config)))
    db.commit();queries=[]
    def count(*args):queries.append(1)
    connection=db.connection();event.listen(connection,'before_cursor_execute',count)
    beginning=perf_counter()
    try:result=Dataset(db,data['accounts']['buyer']).dashboard()
    finally:event.remove(connection,'before_cursor_execute',count)
    elapsed=perf_counter()-beginning
    assert result['metrics']['auctions']==26 and result['metrics']['upcoming']==26
    assert len(queries)<=14 and elapsed<2,{'queries':len(queries),'seconds':elapsed}
