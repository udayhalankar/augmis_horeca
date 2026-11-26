from datetime import date, timedelta
from decimal import Decimal as D
import uuid
import pytest
from sqlalchemy import select, func
from app.control_tower.service import Report
from app.finance import models as fin
from app.sales import models as sales_models
from app.masters import models as master
from app.db.models import utcnow
from test_sales import sales, create, action
from test_finance import finance

URL='/api/v1/control-tower'

def metrics(data):return {r['key']:r['value'] for r in data['metrics']}

def test_empty_and_inactive_finance_is_explicit(client,sales,db):
    before=db.scalar(select(func.count(fin.Journal.id)))
    r=client.get(URL+'/report',headers=sales['owner'])
    assert r.status_code==200,r.text
    data=r.json(); values=metrics(data)
    assert not data['finance_active']
    assert values['revenue'] is None and values['stock_value'] is None
    assert values['orders']==0 and values['otif'] is None
    assert 'no-store' in r.headers['cache-control']
    assert db.scalar(select(func.count(fin.Journal.id)))==before

def test_company_and_permission_boundaries(client,sales,db):
    from app.masters.service import seed_company
    seed_company(db,sales["accounts"]["other"].company_id);db.commit()
    assert client.get(URL+'/report',headers=sales['field']).status_code==403
    assert client.get(URL+'/report').status_code==401
    create(client,sales)
    other=client.get(URL+'/report',headers=sales['other'])
    assert other.status_code==200,other.text
    assert metrics(other.json())['orders']==0
    assert client.get(URL+'/evidence/not_real',headers=sales['owner']).status_code==404

def test_period_validation(client,sales):
    day=date.fromisoformat(sales['today'])
    for start,end in [(day,day-timedelta(days=1)),(day,day+timedelta(days=1)),(day-timedelta(days=400),day)]:
        assert client.get(URL+'/report',headers=sales['owner'],params={'starts_on':str(start),'ends_on':str(end)}).status_code==422
    assert client.get(URL+'/evidence/orders?page=0',headers=sales['owner']).status_code==422

def test_confirmed_order_demand_excludes_drafts_and_cancellations(client,sales):
    create(client,sales)
    order=create(client,sales)
    order=action(client,sales,order,'confirm')
    result=client.get(URL+'/report',headers=sales['owner']).json()
    assert metrics(result)['orders']==1
    evidence=client.get(URL+'/evidence/orders',headers=sales['owner']).json()
    assert evidence['total']==1 and evidence['items'][0]['label']==order['code']
    assert evidence['items'][0]['customer']==sales['customer'].name
    assert evidence['items'][0]['lines'][0]['product_code']==sales['product'].code
    line=evidence['items'][0]['lines'][0]
    assert D(line['total_amount'])==D(line['net_amount'])+D(line['tax_amount'])
    assert D(evidence['contribution_total'])==D(order['snapshot']['total_amount'])
    action(client,sales,order,'cancel',actor='owner',note='Customer withdrew this order.')
    assert metrics(client.get(URL+'/report',headers=sales['owner']).json())['orders']==0

def test_actual_journal_values_dates_and_sales_drill_reconcile(client,sales,db):
    # Balanced immutable source facts; intentionally different from current product costs.
    day=date.fromisoformat(sales['today']);cid=sales['company'];owner=sales['accounts']['owner']
    db.add(fin.Control(company_id=cid,currency='INR',started_at=utcnow(),created_by=owner.id,reference='Verified opening control'))
    territory=master.Territory(company_id=cid,code='TOWER-NORTH',name='North Bengaluru')
    db.add(territory);db.flush();sales['customer'].territory_id=territory.id
    order=create(client,sales)
    for kind,net,offset in [('customer_invoice',D('900'),0),('credit_note',D('90'),0),('customer_invoice',D('500'),-40)]:
        doc=fin.Document(company_id=cid,code='TOWER-'+uuid.uuid4().hex[:10],kind=kind,status='posted',posted_on=day+timedelta(days=offset),currency='INR',customer_id=sales['customer'].id,created_by=owner.id,amount=net,net=net,tax=0,data={'order_id':order['id'],'lines':[{'product_id':str(sales['product'].id),'net':str(net)}]})
        db.add(doc);db.flush()
        from app.admin.models import FinancialYear
        fy=db.scalar(select(FinancialYear).where(FinancialYear.company_id==cid))
        if not fy:
            fy=FinancialYear(company_id=cid,name='Control Tower test year',start_date=day-timedelta(days=365),end_date=day+timedelta(days=1));db.add(fy);db.flush()
        j=fin.Journal(financial_year_id=fy.id,company_id=cid,source_key=str(doc.id),document_id=doc.id,posted_on=doc.posted_on,currency='INR',total=net,reference=doc.code,actor_id=owner.id,data={})
        db.add(j);db.flush()
        sign=1 if kind=='customer_invoice' else -1
        db.add_all([fin.Entry(company_id=cid,journal_id=j.id,account_code='AR',customer_id=sales['customer'].id,debit=max(sign*net,0),credit=max(-sign*net,0)),fin.Entry(company_id=cid,journal_id=j.id,account_code='SALES',debit=max(-sign*net,0),credit=max(sign*net,0))])
    db.commit()
    query={'starts_on':str(day),'ends_on':str(day)}
    r=client.get(URL+'/report',headers=sales['owner'],params=query)
    assert r.status_code==200,r.text
    data=r.json();values=metrics(data)
    assert D(values['revenue'])==810 and D(values['sales_revenue'])==810
    assert D(values['ar'])==1310  # Opening-to-date balance, distinct from period flow.
    total=client.get(URL+'/evidence/revenue',headers=sales['owner'],params=query).json()
    assert D(total['contribution_total'])==810
    drill=client.get(URL+'/evidence/sales_revenue',headers=sales['owner'],params={**query,'territory_id':str(territory.id)}).json()
    assert D(drill['contribution_total'])==810 and drill['total']==2
    assert drill['customers'][0]['label']==sales['customer'].name
    assert client.get(URL+'/evidence/sales_revenue',headers=sales['owner'],params={**query,'customer_id':str(uuid.uuid4())}).json()['total']==0
    assert client.get(URL+'/evidence/ar',headers=sales['owner'],params={'territory_id':str(territory.id)}).status_code==422


def test_stock_aging_ignores_internal_putaway_and_availability_is_canonical(client,sales,db):
    from wms_support import setup,post
    loc=setup(client,sales,db,20)
    sales['product'].reorder_level=25;db.commit()
    data=client.get(URL+'/report',headers=sales['owner']).json()
    assert metrics(data)['aging_layers']==1  # Receiving, QC and putaway do not become three receipts.
    age=client.get(URL+'/evidence/aging_layers',headers=sales['owner']).json()
    assert D(age['items'][0]['value'])==20
    shortage=client.get(URL+'/evidence/shortages',headers=sales['owner']).json()
    assert shortage['total']==2
    assert sorted(D(r['available']) for r in shortage['items'])==[0,20]
    storage=db.get(master.Bin,uuid.UUID(loc['storage']));storage.is_active=False;db.commit()
    shortage=client.get(URL+'/evidence/shortages',headers=sales['owner']).json()
    assert all(D(r['available'])==0 for r in shortage['items'])


def test_delivered_invoice_cogs_case_and_sla_sources(client,sales,db,finance):
    from test_finance import invoice
    from test_customer_service import complaint
    invoice_doc,order=invoice(client,sales,db)
    complaint(client,sales,order)
    data=client.get(URL+'/report',headers=sales['owner'])
    assert data.status_code==200,data.text
    values=metrics(data.json())
    assert D(values['revenue'])==100
    assert D(values['margin'])==40
    assert D(values['margin_percent'])==40
    assert values['complaints']==1 and D(values['complaint_rate'])==100
    assert values['sla_resolution'] is None
    case=client.get(URL+'/evidence/complaints',headers=sales['owner']).json()['items'][0]
    assert case['status']=='damage'
    assert 'email' not in case and 'description' not in case
    assert D(client.get(URL+'/evidence/margin',headers=sales['owner']).json()['contribution_total'])==40


def test_zero_price_goods_can_still_be_a_late_po(client,sales,db):
    from wms_support import setup
    from app.procurement.models import Document,Line
    loc=setup(client,sales,db,0)
    po=Document(company_id=sales['company'],code='TOWER-FREE-SAMPLES',kind='po',status='approved',currency='INR',supplier_id=uuid.UUID(loc['supplier_id']),warehouse_id=uuid.UUID(loc['warehouse_id']),created_by=sales['accounts']['owner'].id,total_amount=0,due_on=date.fromisoformat(sales['today'])-timedelta(days=1))
    db.add(po);db.flush()
    db.add(Line(company_id=sales['company'],document_id=po.id,product_id=sales['product'].id,uom_id=sales['uom'].id,base_uom_id=sales['uom'].id,quantity=5,base_quantity=5,factor=1,unit_price=0,net_amount=0,tax_amount=0))
    db.commit()
    response=client.get(URL+'/report',headers=sales['owner']);assert response.status_code==200,response.text
    values=metrics(response.json())
    assert values['open_po']==1 and values['late_po']==1
    assert D(values['open_po_value'])==0
    assert values['savings'] is None
