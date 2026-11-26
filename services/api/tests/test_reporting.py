import csv,io,uuid,zipfile
from datetime import date,timedelta,datetime,time,timezone
from decimal import Decimal as D
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo
import pytest
from sqlalchemy import select
from app.reporting.catalog import BY_KEY
from app.reporting.exports import csv_bytes,xlsx_bytes
from app.reporting.service import totals
from app.db.models import Role
from app.sales.models import SalesOrder
from app.masters.service import seed_company
from test_sales import sales,create,action
from test_finance import finance,invoice
from test_customer_service import complaint
URL='/api/v1/reports'

def get(client,sales,key,actor='owner',**query):
    return client.get(URL+'/run/'+key,headers=sales[actor],params=query)

def test_catalog_scopes_and_source_permissions(client,sales,db):
    owner=client.get(URL+'/catalog',headers=sales['owner']);assert owner.status_code==200
    assert len(owner.json()['reports'])==18
    field=client.get(URL+'/catalog',headers=sales['field']).json()
    assert {r['module'] for r in field['reports']}=={'sales','crm'}
    assert get(client,sales,'finance-journal','field').status_code==403
    assert client.get(URL+'/catalog').status_code==401
    assert get(client,sales,'missing').status_code==404
    assert owner.json()['pdf']=='planned' and owner.json()['scheduled_reports']=='planned'

def test_all_report_providers_share_response_contract(client,sales,db,finance):
    for key in BY_KEY:
        response=get(client,sales,key)
        assert response.status_code==200,(key,response.text)
        data=response.json()
        assert data['key']==key and data['page_size']==25
        assert data['basis'] and data['columns'] and data['timezone']=='Asia/Kolkata'
        assert 'no-store' in response.headers['cache-control']

def test_executive_scope_company_and_role_filters(client,sales,db):
    a=create(client,sales)
    sales['customer'].sales_executive_id=sales['accounts']['owner'].id;db.commit()
    b=create(client,sales,actor='owner',executive_id=str(sales['accounts']['owner'].id))
    field=get(client,sales,'sales-orders','field').json()
    assert field['total']==1 and field['items'][0]['reference']==a['code']
    historical=client.get(URL+'/lookups/sales-orders/customer',headers=sales['field'],params={'include':str(sales['customer'].id)}).json()
    assert len(historical)==1
    assert get(client,sales,'sales-orders').json()['total']==2
    role=db.scalar(select(Role).where(Role.code=='sales_executive',Role.company_id.is_(None)))
    rows=get(client,sales,'sales-orders',role_id=str(role.id)).json()
    assert rows['total']==1 and rows['items'][0]['reference']==a['code']
    seed_company(db,sales['accounts']['other'].company_id);db.commit()
    assert get(client,sales,'sales-orders','other').json()['total']==0
    assert get(client,sales,'sales-orders',customer_id=str(uuid.uuid4())).json()['total']==0
    assert client.get(URL+'/lookups/sales-orders/customer',headers=sales['other'],params={'include':str(sales['customer'].id)}).json()==[]

def test_filter_validation_and_periods_are_not_silently_ignored(client,sales):
    assert get(client,sales,'stock-balances',customer_id=str(sales['customer'].id)).status_code==422
    assert get(client,sales,'sales-orders',supplier_id=str(uuid.uuid4())).status_code==422
    assert get(client,sales,'sales-orders',invented='ignored').status_code==422
    assert get(client,sales,'sales-orders',group_by='role').status_code==422
    assert get(client,sales,'sales-orders',page=0).status_code==422
    day=date.fromisoformat(sales['today'])
    assert get(client,sales,'sales-orders',starts_on=str(day),ends_on=str(day-timedelta(days=1))).status_code==422
    assert get(client,sales,'sales-orders',ends_on=str(day+timedelta(days=1))).status_code==422
    assert get(client,sales,'sales-orders',starts_on=str(day-timedelta(days=400)),ends_on=str(day)).status_code==200
    assert get(client,sales,'ar-aging').status_code==409

def test_local_dates_pagination_group_totals_and_full_exports(client,sales,db):
    for _ in range(27):create(client,sales)
    role=db.scalar(select(Role).where(Role.code=='sales_executive',Role.company_id.is_(None)))
    query={'product_id':str(sales['product'].id),'role_id':str(role.id)}
    first=get(client,sales,'sales-orders',group_by='customer',**query).json()
    assert first['total']==27 and len(first['items'])==25
    second=get(client,sales,'sales-orders',page=2,**query).json()
    assert len(second['items'])==2
    assert {r['id'] for r in first['items']}.isdisjoint(r['id'] for r in second['items'])
    net=next(t for t in first['totals'] if t['key']=='net')
    assert D(net['value'])==2700
    assert first['groups'][0]['rows']==27
    exported=client.get(URL+'/export/sales-orders/csv',headers=sales['owner'],params=query)
    rows=list(csv.reader(io.StringIO(exported.content.decode('utf-8-sig'))))
    assert len(rows)==28 and rows[0]==[c['label'] for c in first['columns']]
    assert exported.headers['x-report-rows']=='27'
    assert 'attachment;' in exported.headers['content-disposition']
    xlsx=client.get(URL+'/export/sales-orders/xlsx',headers=sales['owner'],params=query)
    assert xlsx.status_code==200
    with zipfile.ZipFile(io.BytesIO(xlsx.content)) as book:
        for name in book.namelist():ET.fromstring(book.read(name))
        sheet=ET.fromstring(book.read('xl/worksheets/sheet1.xml'))
        ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
        assert len(sheet.findall('s:sheetData/s:row',ns))==28
        assert sheet.find('s:autoFilter',ns) is not None
        assert b'Sales Executive' in book.read('xl/worksheets/sheet2.xml')
    assert client.get(URL+'/export/sales-orders/pdf',headers=sales['owner']).status_code==404
    assert client.get(URL+'/export/sales-orders/csv?page=1',headers=sales['owner']).status_code==422

def test_invoiced_report_agrees_with_control_tower_and_actual_cogs(client,sales,db,finance):
    doc,order=invoice(client,sales,db)
    report=get(client,sales,'invoiced-sales').json()
    net=next(t for t in report['totals'] if t['key']=='net')
    tower=client.get('/api/v1/control-tower/report',headers=sales['owner']).json()
    value=next(m['value'] for m in tower['metrics'] if m['key']=='sales_revenue')
    assert D(net['value'])==D(value)==100
    assert report['items'][0]['reference']==doc['code']
    assert report['items'][0]['order_code']==order['code']
    assert get(client,sales,'invoiced-sales',product_id=str(sales['product'].id)).json()['total']==1
    complaint(client,sales,order)
    cases=get(client,sales,'service-cases',product_id=str(sales['product'].id))
    assert cases.status_code==200,cases.text
    case=cases.json()['items'][0]
    assert case['category']=='damage' and case['order_code']==order['code']
    assert 'email' not in case and 'description' not in case

def test_csv_and_xlsx_treat_formula_like_text_as_data():
    definition=BY_KEY['prospects']
    data=[{'reference':' =HYPERLINK("https://example.com")','status':'new','currency':'INR','potential':D('-10.50')}]
    raw=csv_bytes(definition,data).decode('utf-8-sig')
    assert "' =HYPERLINK" in raw
    metadata={'generated_at':'2026-11-23T00:00:00Z','timezone':'Asia/Kolkata','starts_on':'2026-11-01','ends_on':'2026-11-23','totals':[]}
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes(definition,data,metadata))) as book:
        xml=book.read('xl/worksheets/sheet1.xml')
        assert b'<f' not in xml and b'HYPERLINK' in xml
        assert b'<v>-10.50</v>' in xml


def test_company_local_date_boundaries(client,sales,db):
    first=create(client,sales);second=create(client,sales)
    day=date.fromisoformat(sales['today']);zone=ZoneInfo('Asia/Kolkata')
    a=db.get(SalesOrder,uuid.UUID(first['id']));b=db.get(SalesOrder,uuid.UUID(second['id']))
    a.created_at=datetime.combine(day,time(0,15),zone).astimezone(timezone.utc)
    b.created_at=datetime.combine(day-timedelta(days=1),time(23,45),zone).astimezone(timezone.utc)
    db.commit()
    data=get(client,sales,'sales-orders',starts_on=str(day),ends_on=str(day)).json()
    assert data['total']==1 and data['items'][0]['reference']==first['code']


def test_historical_stock_and_separate_uom_totals(client,sales,db):
    from app.masters import models as master
    from wms_support import setup,stock
    loc=setup(client,sales,db,20)
    uom=master.Uom(company_id=sales['company'],code='CASE-RPT',name='Case',decimal_places=0)
    db.add(uom);db.flush()
    product=master.Product(company_id=sales['company'],code='RPT-CASE',name='Case of packaging',uom_id=uom.id,purchase_uom_id=uom.id,sales_uom_id=uom.id,standard_cost=20,standard_selling_price=30)
    db.add(product);db.commit();stock(client,sales,{**loc,'product_id':str(product.id)},6)
    data=get(client,sales,'stock-balances').json()
    quantities=[t for t in data['totals'] if t['key']=='quantity']
    assert {t['partition']:D(t['value']) for t in quantities}=={'EA':D(20),'CASE-RPT':D(6)}
    day=date.fromisoformat(sales['today'])
    past=get(client,sales,'stock-balances',ends_on=str(day-timedelta(days=1)))
    assert past.status_code==200 and past.json()['total']==0
    current=get(client,sales,'stock-balances',product_id=str(product.id)).json()
    assert current['total']==1 and D(current['items'][0]['quantity'])==6


def test_csv_exports_cannot_bypass_permission_or_filters(client,sales):
    assert client.get(URL+'/export/finance-journal/csv',headers=sales['field']).status_code==403
    assert client.get(URL+'/export/sales-orders/xlsx').status_code==401
    duplicate=client.get(URL+'/run/sales-orders?customer_id='+str(sales['customer'].id)+'&customer_id='+str(sales['customer'].id),headers=sales['owner'])
    assert duplicate.status_code==422


def test_excel_limit_does_not_limit_full_screen_or_csv(client,sales,monkeypatch):
    from app.reporting import exports
    create(client,sales);create(client,sales)
    monkeypatch.setattr(exports,'MAX_EXCEL_ROWS',1)
    assert get(client,sales,'sales-orders').json()['total']==2
    response=client.get(URL+'/export/sales-orders/csv',headers=sales['owner'])
    assert response.status_code==200
    assert len(list(csv.reader(io.StringIO(response.content.decode('utf-8-sig')))))==3
    assert client.get(URL+'/export/sales-orders/xlsx',headers=sales['owner']).status_code==422


def test_reporting_grants_do_not_replace_source_access_or_allow_admin_portals(client,sales,db):
    from app.db.models import Permission,User
    from test_foundation import sign_in,header
    permissions=list(db.scalars(select(Permission).where(Permission.code.in_(['reports.view','reports.finance.view']))))
    role=Role(company_id=sales['company'],code='report-only',name='Reporting without Finance source',permissions=permissions)
    person=User(company_id=sales['company'],email='report-only@example.com',full_name='Report-only operator',password_hash=sales['accounts']['owner'].password_hash,roles=[role])
    db.add_all([role,person]);db.commit();sales['accounts']['reportonly']=person
    headers=header(sign_in(client,sales['accounts'],'reportonly'))
    assert client.get(URL+'/catalog',headers=headers).json()['reports']==[]
    assert client.get(URL+'/run/finance-journal',headers=headers).status_code==403
    for code in ('system_admin','customer','supplier','driver'):
        assigned=db.scalar(select(Role).where(Role.company_id.is_(None),Role.code==code))
        user=User(company_id=sales['company'],email='report-'+code+'@example.com',full_name='Portal / admin scope test',password_hash=sales['accounts']['owner'].password_hash,roles=[assigned])
        db.add(user);db.commit();sales['accounts'][code]=user
        headers=header(sign_in(client,sales['accounts'],code))
        assert client.get(URL+'/catalog',headers=headers).status_code==403
        assert client.get(URL+'/export/finance-journal/xlsx',headers=headers).status_code==403


def test_blank_dates_include_all_history_and_exports_keep_the_same_scope(client,sales,db):
    old=create(client,sales);recent=create(client,sales)
    day=date.fromisoformat(sales['today'])
    db.get(SalesOrder,uuid.UUID(old['id'])).created_at=datetime.combine(day-timedelta(days=800),time(12),ZoneInfo('Asia/Kolkata'))
    db.commit()
    data=get(client,sales,'sales-orders').json()
    assert data['total']==2 and data['all_history']
    assert data['date_filters']=={'starts_on':None,'ends_on':None}
    assert data['starts_on']==str(day-timedelta(days=800))
    assert not get(client,sales,'sales-orders',starts_on=str(day)).json()['all_history']
    assert get(client,sales,'sales-orders',starts_on=str(day)).json()['total']==1
    before=get(client,sales,'sales-orders',ends_on=str(day-timedelta(days=1))).json()
    assert before['all_history'] and before['total']==1 and before['items'][0]['reference']==old['code']
    response=client.get(URL+'/export/sales-orders/csv',headers=sales['owner'])
    assert old['code'] in response.text and recent['code'] in response.text
    assert client.get(URL+'/catalog',headers=sales['owner']).json()['max_rows'] is None


def test_full_history_gst_spans_years_without_duplicate_boundary_rows(client,sales,db,finance):
    from app.finance.models import Document
    doc,_=invoice(client,sales,db)
    original=db.get(Document,uuid.UUID(doc['id']))
    day=date.fromisoformat(sales['today'])
    dates=[day-timedelta(days=800),day-timedelta(days=434),day-timedelta(days=433)]
    for index,posted in enumerate(dates):
        db.add(Document(company_id=sales['company'],code='GST-HISTORY-'+str(index),kind='customer_invoice',status='posted',posted_on=posted,currency='INR',customer_id=sales['customer'].id,created_by=sales['accounts']['owner'].id,amount=original.amount,net=original.net,tax=original.tax,data=original.data))
    db.commit()
    response=get(client,sales,'gst-register')
    assert response.status_code==200,response.text
    data=response.json();assert data['all_history'] and data['total']==4
    assert len({row['reference'] for row in data['items']})==4
    tax=next(total for total in data['totals'] if total['key']=='tax')
    assert D(tax['value'])==original.tax*4
