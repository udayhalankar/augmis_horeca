import uuid
from datetime import timedelta
from decimal import Decimal as D
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import Role,User
from app.masters import models as master
from app.procurement import common as p,models as m,purchasing as buying,schemas as s,sourcing
from app.sales import common as c
from app.wms import schemas as ws,service as w
from test_sales import committed_sales_company

@pytest.fixture
def committed_purchase(engine,committed_sales_company):
    ids=committed_sales_company;assert engine.url.database.endswith('_test')
    with Session(engine,expire_on_commit=False) as db:
        actor=db.get(User,ids['actor']);role=db.scalar(select(Role).where(Role.company_id.is_(None),Role.code=='owner'))
        reviewer=User(company_id=ids['company'],email=str(uuid.uuid4())+'@purchase-race.example.com',full_name='Independent test reviewer',password_hash='unused-test-only',roles=[role])
        warehouse=master.Warehouse(company_id=ids['company'],code='PUR-WH',name='Procurement concurrency warehouse')
        supplier=master.Supplier(company_id=ids['company'],code='PUR-SUP',name='Procurement concurrency supplier',legal_name='Supplier',status='approved')
        db.add_all([reviewer,warehouse,supplier]);db.flush()
        bin=master.Bin(company_id=ids['company'],code='RECV',name='Receiving',warehouse_id=warehouse.id,area_type='receiving');db.add(bin);db.commit()
        term=db.scalar(select(master.PaymentTerm).where(master.PaymentTerm.company_id==ids['company'],master.PaymentTerm.code=='NET7'))
        day=p.day(db,actor);due=day+timedelta(days=10);delivery=day+timedelta(days=5)
        def run(key,data,execute,person=actor):return c.command(db,person,'concurrency-test','srm.'+key,data,lambda:execute(db,data,person))
        def act(item,key,execute,person=actor,**fields):
            data=s.Decision(command_id=uuid.uuid4(),version=item['version'],decision='approve',note='Independent evidence review') if key=='review' else s.Version(command_id=uuid.uuid4(),version=item['version'],note='Supporting source evidence')
            return c.command(db,person,'concurrency-test',f"srm.{item['id']}.{key}",data,lambda:execute(db,p.doc(db,uuid.UUID(item['id']),person),data,person))
        req=run('requirements',s.ManualRequirement(command_id=uuid.uuid4(),note='Verified independent project catalogue demand',product_id=ids['product'],warehouse_id=warehouse.id,quantity=12,needed_on=due),sourcing.requirement)
        pr=run('requisitions',s.Requisition(command_id=uuid.uuid4(),needed_on=due,lines=[{'requirement_id':req['id'],'quantity':12}]),sourcing.requisition)
        pr=act(pr,'submit',sourcing.submit);pr=act(pr,'review',buying.review,reviewer)
        rfq=run('rfqs',s.RFQ(command_id=uuid.uuid4(),requisition_id=pr['id'],closes_on=day,supplier_ids=[supplier.id]),sourcing.rfq);rfq=act(rfq,'distribute',sourcing.distribute)
        quote=run('quotations',s.Quote(command_id=uuid.uuid4(),rfq_id=rfq['id'],supplier_id=supplier.id,supplier_reference='Actual offer reference',valid_until=due,delivery_on=delivery,lead_time_days=5,payment_term_id=term.id,freight=12,
            lines=[{'rfq_line_id':rfq['lines'][0]['id'],'unit_price':60,'tax_rate':18}]),sourcing.quote)
        award=run('awards',s.Award(command_id=uuid.uuid4(),quotation_id=quote['id'],note='Compliant offer'),sourcing.award);award=act(award,'review',buying.review,reviewer)
        po=run('purchase-orders',s.PurchaseOrder(command_id=uuid.uuid4(),award_id=award['id']),buying.purchase_order);po=act(po,'submit',sourcing.submit);po=act(po,'review',buying.review,reviewer)
        data=s.Acknowledge(command_id=uuid.uuid4(),version=po['version'],decision='accept',promised_delivery_on=delivery,note='Supplier written confirmation verified')
        po=c.command(db,actor,'test','srm.ack',data,lambda:buying.acknowledge(db,p.doc(db,uuid.UUID(po['id']),actor),data,actor))
        data=ws.Receive(command_id=uuid.uuid4(),purchase_order_id=po['id'],supplier_id=supplier.id,supplier_po_reference=po['code'],delivery_reference='TEST-DN',bin_id=bin.id,
            lines=[{'product_id':ids['product'],'purchase_order_line_id':po['lines'][0]['id'],'expected_quantity':12,'received_quantity':12}])
        c.command(db,actor,'test','wms.receiving',data,lambda:w.receive(db,data,actor))
        receipt=db.scalar(select(m.ReceiptLine).where(m.ReceiptLine.company_id==ids['company']))
        data=ws.QC(command_id=uuid.uuid4(),receipt_line_id=receipt.id,product_id=ids['product'],bin_id=bin.id,accepted_quantity=12,note='Actual inspection accepted')
        c.command(db,actor,'test','wms.qc',data,lambda:w.qc(db,data,actor))
        bills=[]
        for number in range(2):
            data=s.Invoice(command_id=uuid.uuid4(),purchase_order_id=po['id'],supplier_invoice_number='RACE-'+str(number),invoice_date=day,declared_total='861.60',freight=12,
                lines=[{'po_line_id':po['lines'][0]['id'],'quantity':12,'unit_price':60,'tax_rate':18}])
            bills.append(run('invoices',data,buying.invoice))
        return {**ids,'reviewer':reviewer.id,'bills':bills,'day':day}

def test_concurrent_three_way_matches_cannot_claim_the_same_accepted_grn_twice(engine,committed_purchase):
    ids=committed_purchase
    def run(item):
        with Session(engine,expire_on_commit=False) as db:
            actor=db.get(User,ids['actor']);data=s.Version(command_id=uuid.uuid4(),version=item['version'])
            return c.command(db,actor,'test','srm.match.'+item['id'],data,lambda:buying.match(db,p.doc(db,uuid.UUID(item['id']),actor),data,actor))
    with ThreadPoolExecutor(max_workers=2) as pool:result=list(pool.map(run,ids['bills']))
    assert sorted(row['status'] for row in result)==['held','matched']

def test_concurrent_payment_records_cannot_overcommit_supplier_invoice(engine,committed_purchase):
    ids=committed_purchase;item=ids['bills'][0]
    with Session(engine,expire_on_commit=False) as db:
        actor=db.get(User,ids['actor']);reviewer=db.get(User,ids['reviewer'])
        for key,execute,person in [('match',buying.match,actor),('submit-invoice',buying.submit_invoice,actor),('review',buying.review,reviewer)]:
            data=s.Decision(command_id=uuid.uuid4(),version=item['version'],decision='approve',note='Independent invoice review') if key=='review' else s.Version(command_id=uuid.uuid4(),version=item['version'])
            item=c.command(db,person,'test','srm.'+key+item['id'],data,lambda:execute(db,p.doc(db,uuid.UUID(item['id']),person),data,person))
    def run(number):
        with Session(engine,expire_on_commit=False) as db:
            actor=db.get(User,ids['actor']);data=s.Payment(command_id=uuid.uuid4(),invoice_id=item['id'],amount=600,paid_on=ids['day'],evidence_reference='ACTUAL-BANK-'+str(number),note='Verified settlement evidence')
            try:return c.command(db,actor,'test','srm.payment',data,lambda:buying.payment(db,data,actor))['status']
            except HTTPException as error:return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:result=list(pool.map(run,range(2)))
    assert set(result)=={'pending_approval',409}
