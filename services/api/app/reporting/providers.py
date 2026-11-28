"""Read-only adapters; business calculation services remain canonical."""
import uuid
from types import SimpleNamespace
from collections import defaultdict
from decimal import Decimal as D
from datetime import timedelta
from sqlalchemy import select
from app.db.models import utcnow
from app.sales import models as sales,common as c
from app.crm import models as crm,service as crm_service
from app.wms import models as stock,service as wms
from app.procurement import models as procurement
from app.logistics import models as logistics,service as transport
from app.finance import models as finance,reports as accounting,posting as posting
from app.customer_service import models as care
from app.masters import models as master
from .facts import invoiced_sales

ZERO=D(0)

def sales_lines(ctx,quotation=False):
    model=sales.Quotation if quotation else sales.SalesOrder
    docs={r.id:r for r in ctx.db.scalars(c.query(model,ctx.user))}
    result=[]
    if quotation:
        revisions=ctx.own(sales.QuotationRevision,*ctx.period(sales.QuotationRevision.created_at))
        snapshots=[(r,docs[r.quotation_id],r.created_at,r.revision_number) for r in revisions if r.quotation_id in docs]
        for revision,doc,when,number in snapshots:
            for line in ctx.own(sales.QuotationLine,sales.QuotationLine.revision_id==revision.id):
                result.append(order_line(ctx,doc,line,when,number))
    else:
        docs={ident:doc for ident,doc in docs.items() if ctx.during(doc.created_at)}
        for line in ctx.own(sales.OrderLine,sales.OrderLine.order_id.in_(docs)):
            doc=docs[line.order_id];result.append(order_line(ctx,doc,line,doc.created_at))
    return result

def order_line(ctx,doc,line,when,revision=None):
    values=line.snapshot
    row=ctx.row(line,doc.code,when,doc.status,actor=doc.executive_id,customer=doc.customer_id,product=line.product_id,path='/sales',
        quantity=line.quantity,uom=ctx.uoms.get(line.uom_id,''),net=D(values['net_amount']),tax=D(values['tax_amount']),total=D(values['net_amount'])+D(values['tax_amount']),currency=values.get('currency',ctx.settings.currency))
    if revision is not None:row['revision']=revision
    return row

def invoiced(ctx):
    posting.control(ctx.db,ctx.user)
    result=[]
    for fact in invoiced_sales(ctx.db,ctx.user,ctx.start,ctx.end):
        if not c.all_access(ctx.user) and fact['executive_id']!=str(ctx.user.id):continue
        row=ctx.row(SimpleNamespace(id=fact['id']),fact['label'],fact['posted_on'],fact['status'],actor=fact['executive_id'],customer=fact['customer_id'],product=fact['product_id'],path='/finance' if c.permitted(ctx.user,'finance.view') else '/sales',net=fact['value'],currency=fact['currency'],order_code=fact['order_code'],uom=fact['uom'])
        row.update(product=fact['product'],territory=fact['territory'],executive=fact['executive']);result.append(row)
    return result

def crm_rows(ctx,kind):
    model={'prospects':crm.Prospect,'visits':crm.Visit,'pipeline':crm.Opportunity}[kind]
    timestamp=crm.Visit.started_at if kind=='visits' else model.created_at
    query=crm_service.query_for(ctx.db,model,ctx.user).where(*ctx.period(timestamp))
    prospects={r.id:r for r in ctx.db.scalars(crm_service.query_for(ctx.db,crm.Prospect,ctx.user))}
    result=[]
    for row in ctx.db.scalars(query):
        prospect=prospects.get(getattr(row,'prospect_id',None))
        values={}
        if kind=='prospects':values=dict(classification=row.classification,potential=row.monthly_potential,currency=ctx.settings.currency)
        elif kind=='pipeline':values=dict(expected=row.expected_value,probability=row.probability,weighted=row.expected_value*D(row.probability)/100,currency=ctx.settings.currency,expected_close=row.expected_close_date,prospect=prospect.name if prospect else '')
        else:values=dict(ended_at=row.ended_at,minutes=round(D(str((row.ended_at-row.started_at).total_seconds()))/60,2) if row.ended_at else None,distance=row.distance_metres,next_action=row.next_action,prospect=prospect.name if prospect else '')
        result.append(ctx.row(row,getattr(row,'name',None) or getattr(row,'title',None) or (prospect.name if prospect else 'Customer visit'),getattr(row,'started_at',row.created_at),getattr(row,'stage',None) or getattr(row,'status',None) or row.outcome,actor=row.executive_id,customer=row.customer_id,territory=getattr(row,'territory_id',None) or (prospect.territory_id if prospect else None),path='/crm',**values))
    return result

def stock_rows(ctx,balances=False):
    bins={r.id:r for r in ctx.own(master.Bin)};warehouses={r.id:r for r in ctx.own(master.Warehouse)}
    query=(stock.Ledger.created_at<ctx.upper,) if balances else ctx.period(stock.Ledger.created_at)
    ledger=ctx.own(stock.Ledger,*query)
    if balances:
        groups={}
        for row in ledger:
            key=(row.product_id,row.bin_id,row.bucket)
            if key not in groups:groups[key]=[row,ZERO,ZERO]
            groups[key][1]+=row.quantity_in-row.quantity_out;groups[key][2]+=row.reserved_delta
        result=[]
        for row,quantity,reserved in groups.values():
            if not quantity and not reserved:continue
            location=bins[row.bin_id];warehouse=warehouses[row.warehouse_id]
            free=quantity-reserved if row.bucket=='available' and wms.eligible(ctx.db,row.bin_id,ctx.user.company_id) else ZERO
            product=ctx.products[row.product_id]
            if not product.is_active or not ctx.db.get(master.Uom,product.uom_id).is_active:free=ZERO
            result.append(ctx.row(row,location.code,ctx.end,row.bucket,product=row.product_id,path='/wms',_warehouse=str(row.warehouse_id),warehouse=warehouse.code+' · '+warehouse.name,bin=location.code+' · '+location.name,uom=ctx.uoms[row.uom_id],quantity=quantity,reserved=reserved,available=free))
        return result
    return [ctx.row(row,row.document_reference,row.created_at,row.bucket,actor=row.actor_id,product=row.product_id,path='/wms',_warehouse=str(row.warehouse_id),warehouse=warehouses[row.warehouse_id].code+' · '+warehouses[row.warehouse_id].name,bin=bins[row.bin_id].code+' · '+bins[row.bin_id].name,uom=ctx.uoms[row.uom_id],quantity_in=row.quantity_in,quantity_out=row.quantity_out,reserved_change=row.reserved_delta) for row in ledger]

def purchasing(ctx,receipts=False):
    docs={r.id:r for r in ctx.own(procurement.Document,procurement.Document.kind=='po')}
    lines={r.id:r for r in ctx.own(procurement.Line,procurement.Line.document_id.in_(docs))}
    received=ctx.own(procurement.ReceiptLine,procurement.ReceiptLine.po_line_id.in_(lines))
    if receipts:
        operations={r.id:r for r in ctx.own(stock.Operation,*ctx.period(stock.Operation.created_at))}
        result=[]
        for row in received:
            op=operations.get(row.grn_id)
            if not op:continue
            line=lines[row.po_line_id];po=docs[line.document_id]
            result.append(ctx.row(row,op.code,op.created_at,op.status,actor=op.created_by,supplier=po.supplier_id,product=row.product_id,path='/procurement',_warehouse=str(po.warehouse_id or ''),purchase_order=po.code,uom=ctx.uoms[line.base_uom_id],received=row.received,accepted=row.accepted,rejected=row.rejected+row.damaged,hold=row.hold))
        return result
    accepted=defaultdict(lambda:ZERO)
    for row in received:accepted[row.po_line_id]+=row.accepted
    for row in ctx.own(procurement.NonStockAcceptance,procurement.NonStockAcceptance.po_line_id.in_(lines)):accepted[row.po_line_id]+=row.quantity
    return [ctx.row(line,docs[line.document_id].code,docs[line.document_id].created_at,docs[line.document_id].status,actor=docs[line.document_id].created_by,supplier=docs[line.document_id].supplier_id,product=line.product_id,path='/procurement',_warehouse=str(docs[line.document_id].warehouse_id or ''),due_on=docs[line.document_id].due_on,uom=ctx.uoms[line.base_uom_id],quantity=line.base_quantity,accepted=accepted[line.id],remaining=max(ZERO,line.base_quantity-accepted[line.id]),net=line.net_amount,tax=line.tax_amount,total=line.net_amount+line.tax_amount,currency=docs[line.document_id].currency) for line in lines.values() if ctx.during(docs[line.document_id].created_at)]

def delivery_rows(ctx):
    runs={r.id:r for r in ctx.own(logistics.Run)};drivers={r.id:r for r in ctx.own(master.Driver)}
    orders={r.id:r for r in ctx.own(sales.SalesOrder)}
    result=[]
    for row in ctx.own(logistics.Delivery,logistics.Delivery.promised_date>=ctx.start,logistics.Delivery.promised_date<=ctx.end):
        order=orders[row.order_id];run=runs.get(row.run_id);driver=drivers.get(run.driver_id) if run else None
        for index,line in enumerate(transport.quantities(ctx.db,row)):
            quantity=D(line['quantity']);given=D(line['delivered'])
            product=ctx.products[uuid.UUID(line['product_id'])]
            record=ctx.row(row,row.code,row.promised_date,row.status,actor=row.created_by,customer=order.customer_id,product=product.id,path='/logistics',_warehouse=str(run.warehouse_id if run else row.data.get('warehouse_id','')),run=run.code if run else 'Unassigned',driver=driver.name if driver else 'Unassigned',uom=ctx.uoms[product.uom_id],promised=row.promised_date,quantity=quantity,delivered=given,returned=D(line['returned']),fill_percent=round(given*100/quantity,2) if quantity else None,on_time_in_full=row.status=='delivered' and row.completed_at is not None and ctx.local(row.completed_at)<=row.promised_date)
            record['id']+=':'+str(index);result.append(record)
    return result

def freight(ctx):
    runs={r.id:r for r in ctx.own(logistics.Run,logistics.Run.run_date>=ctx.start,logistics.Run.run_date<=ctx.end)}
    transporters={r.id:r.name for r in ctx.own(master.Transporter)}
    return [ctx.row(row,row.invoice_number,runs[row.run_id].run_date,row.status,actor=row.created_by,path='/logistics',run=runs[row.run_id].code,transporter=transporters.get(row.transporter_id,'Unassigned'),net=row.amount,tax=row.tax,total=row.amount+row.tax,currency=ctx.settings.currency) for row in ctx.own(logistics.Freight,logistics.Freight.run_id.in_(runs))]

def journal(ctx):
    posting.control(ctx.db,ctx.user)
    journals={r.id:r for r in ctx.own(finance.Journal,finance.Journal.posted_on>=ctx.start,finance.Journal.posted_on<=ctx.end)}
    documents={r.id:r for r in ctx.own(finance.Document)}
    result=[]
    for row in ctx.own(finance.Entry,finance.Entry.journal_id.in_(journals)):
        book=journals[row.journal_id];doc=documents.get(book.document_id)
        result.append(ctx.row(row,doc.code if doc else book.reference or book.source_key,book.posted_on,doc.kind if doc else 'journal',actor=book.actor_id,customer=row.customer_id,supplier=row.supplier_id,product=book.data.get('product_id'),path='/finance',account=row.account_code,currency=book.currency,debit=row.debit,credit=row.credit))
    return result

def aging(ctx,side):
    rows=accounting.aging(ctx.db,ctx.user,side,ctx.end)['items']
    result=[]
    for row in rows:
        doc=ctx.db.get(finance.Document,uuid.UUID(row['id']))
        party=ctx.customers.get(doc.customer_id)
        actor=party.sales_executive_id if party and side=='ar' else None
        result.append(ctx.row(doc,doc.code,doc.posted_on,row['bucket'],actor=actor,customer=doc.customer_id,supplier=doc.supplier_id,path='/finance',due_on=doc.due_on,days_overdue=row['days_overdue'],outstanding=D(row['outstanding']),currency=row['currency']))
    return result

def gst(ctx):
    rows=[];cursor=ctx.start
    while cursor<=ctx.end:
        upper=min(cursor+timedelta(days=366),ctx.end)
        rows.extend(accounting.gst(ctx.db,ctx.user,cursor,upper)['items'])
        cursor=upper+timedelta(days=1)
    result=[]
    for row in rows:
        doc=ctx.db.get(finance.Document,uuid.UUID(row['id']))
        result.append(ctx.row(doc,doc.code,doc.posted_on,row['verification'],actor=doc.created_by,customer=doc.customer_id,supplier=doc.supplier_id,path='/finance',side=row['side'],gstin=row['gstin'],currency=doc.currency,**{key:D(row[key]) for key in ('net','tax','cgst','sgst','igst','unclassified')}))
    return result

def service_rows(ctx,returns=False):
    cases={r.id:r for r in ctx.own(care.Case)};orders={r.id:r for r in ctx.own(sales.SalesOrder)}
    if not returns:
        now=utcnow()
        result=[]
        for row in cases.values():
            if not ctx.during(row.created_at):continue
            ids=[line.get('product_id') for line in row.lines if line.get('product_id')]
            # Case lines normally snapshot the source order line ID; preserve that link.
            if not ids:
                order_lines={str(r.id):r.product_id for r in ctx.own(sales.OrderLine,sales.OrderLine.order_id==row.order_id)}
                ids=[order_lines[str(line.get('id') or line.get('order_line_id'))] for line in row.lines if str(line.get('id') or line.get('order_line_id')) in order_lines]
            result.append(ctx.row(row,row.code,row.created_at,row.status,actor=row.assigned_to or row.created_by,customer=row.customer_id,product_ids=ids,path='/service',order_code=orders[row.order_id].code,category=row.category,priority=row.priority,response_due=row.response_due,resolution_due=row.resolution_due,responded_at=row.responded_at,closed_at=row.closed_at,response_breached=(row.responded_at or now)>row.response_due,resolution_breached=(row.closed_at or now)>row.resolution_due))
        return result
    operations={r.id:r for r in ctx.own(stock.Operation)}
    result=[]
    for event in ctx.own(care.Event,care.Event.kind=='return_received',*ctx.period(care.Event.created_at)):
        case=cases[event.case_id];receipt=event.data['receipt'];op=operations[uuid.UUID(receipt['operation_id'])]
        # The stock ledger is authoritative for the actual returned product/base UOM.
        legs=ctx.own(stock.Ledger,stock.Ledger.operation_id==op.id,stock.Ledger.quantity_in>0)
        for leg in legs:
            result.append(ctx.row(leg,op.code,event.created_at,case.status,actor=event.actor_id,customer=case.customer_id,product=leg.product_id,path='/service',case_code=case.code,order_code=orders[case.order_id].code,uom=ctx.uoms[leg.uom_id],quantity=leg.quantity_in))
    return result

PROVIDERS={
 'sales-orders':sales_lines,'quotations':lambda ctx:sales_lines(ctx,True),'invoiced-sales':invoiced,
 **{key:lambda ctx,key=key:crm_rows(ctx,key) for key in ('prospects','visits','pipeline')},
 'stock-balances':lambda ctx:stock_rows(ctx,True),'stock-ledger':stock_rows,
 'purchase-orders':purchasing,'goods-receipts':lambda ctx:purchasing(ctx,True),
 'deliveries':delivery_rows,'freight':freight,'finance-journal':journal,
 'ar-aging':lambda ctx:aging(ctx,'ar'),'ap-aging':lambda ctx:aging(ctx,'ap'),'gst-register':gst,
 'service-cases':service_rows,'return-receipts':lambda ctx:service_rows(ctx,True),
}
