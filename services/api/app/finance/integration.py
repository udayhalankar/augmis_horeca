"""Operational sources post once by immutable source key; no parallel order/payment database."""
import uuid
from datetime import date
from decimal import Decimal as D
from zoneinfo import ZoneInfo
from sqlalchemy import select,func,cast,String,literal,or_
from sqlalchemy.orm import aliased
from app.admin.models import CompanySettings
from app.db.models import utcnow
from app.core.security import fail
from app.masters import models as master
from app.sales import common as c,models as sales
from app.wms import models as stock
from app.procurement import models as procurement,common as p
from app.logistics import models as logistics
from . import models as m,posting as f,service as v


def source_doc(db,user,key):return db.scalar(select(m.Document).where(m.Document.company_id==user.company_id,m.Document.source_key==key))
def local_day(db,user,instant):return instant.astimezone(ZoneInfo(db.get(CompanySettings,user.company_id).timezone)).date()
def state_from(gstin,address=None):
    value=(gstin or '')[:2]
    return value if len(value)==2 and value.isdigit() else str((address or {}).get('state_code') or '')

def unit_cost(db,user,order_code,product_id):
    row=db.scalar(select(m.Journal).where(m.Journal.company_id==user.company_id,m.Journal.data['operation_kind'].astext=='dispatch',m.Journal.data['order_reference'].astext==order_code,m.Journal.data['product_id'].astext==str(product_id)).order_by(m.Journal.created_at))
    return D(row.data['unit_cost']) if row else D(f.control(db,user).legacy_coverage.get('__standard_costs__',{}).get(str(product_id),f.own(db,master.Product,product_id,user).standard_cost))


def stock_post(db,user,entry,product=None,operation=None):
    control=f.control(db,user,False)
    if not control or entry.created_at<control.started_at:return
    quantity=entry.quantity_in-entry.quantity_out
    if not quantity:return
    key='stock:'+str(entry.id)
    if db.scalar(select(m.Journal.id).where(m.Journal.company_id==user.company_id,m.Journal.source_key==key)):return
    product=product or f.own(db,master.Product,entry.product_id,user);operation=operation or f.own(db,stock.Operation,entry.operation_id,user)
    cost=product.standard_cost;counter='GRNI'
    if operation.kind=='dispatch':counter='TRANSIT'
    elif operation.kind=='delivery-return':
        delivery=db.scalar(select(logistics.Delivery).where(logistics.Delivery.company_id==user.company_id,logistics.Delivery.code==operation.reference))
        if delivery:cost=unit_cost(db,user,delivery.data['order_code'],product.id)
        counter='TRANSIT'
    elif operation.kind in ('adjustment','cycle-count'):counter='VARIANCE'
    elif operation.kind.startswith('customer-return-'):
        cost=D(operation.data['unit_cost'])
        counter={'customer-return-receive':'COGS','customer-return-restock':'COGS',
                 'customer-return-scrap':'VARIANCE','customer-return-supplier':'SUPPLIER_RETURN'}.get(operation.kind,'VARIANCE')
        if operation.kind=='customer-return-receive' and operation.data.get('return_counter')=='VARIANCE':counter='VARIANCE'
    value=f.money(db,user,quantity*cost)
    f.journal(db,user,key,local_day(db,user,entry.created_at),[f.leg('STOCK',value),f.leg(counter,-value)],operation.reference or operation.code,
        data={'inventory_entry_id':entry.id,'operation_id':operation.id,'operation_kind':operation.kind,'product_id':product.id,'base_quantity':quantity,'unit_cost':cost,'order_reference':operation.reference,'purchase_order_id':operation.data.get('purchase_order_id')})


def invoice_lines(db,user,order,given,key):
    originals=list(db.scalars(select(sales.OrderLine).where(sales.OrderLine.company_id==user.company_id,sales.OrderLine.order_id==order.id).order_by(sales.OrderLine.line_number)))
    lines=[]
    previous=list(db.scalars(select(m.Document).where(m.Document.company_id==user.company_id,m.Document.kind=='customer_invoice',m.Document.data['order_id'].astext==str(order.id))))
    for original in originals:
        quantity=D(given.get(str(original.id),0))
        if not quantity:continue
        product=f.own(db,master.Product,original.product_id,user);ratio=quantity/original.base_quantity
        prior=[]
        for doc in previous:
            prior.extend(line for line in doc.data['lines'] if line['key']==str(original.id))
        qty_before=sum((D(line['base_quantity']) for line in prior),f.ZERO)
        last=qty_before+quantity==original.base_quantity
        net=f.money(db,user,D(original.snapshot['net_amount'])*ratio);tax=f.money(db,user,D(original.snapshot['tax_amount'])*ratio)
        if last:
            net=D(original.snapshot['net_amount'])-sum((D(line['net']) for line in prior),f.ZERO)
            tax=D(original.snapshot['tax_amount'])-sum((D(line['tax']) for line in prior),f.ZERO)
        lines.append({'key':str(original.id),'product_id':str(product.id),'code':original.snapshot['product_code'],'description':original.snapshot['product_name'],'hsn_sac':product.hsn_sac,
            'quantity':str(original.quantity*ratio),'base_quantity':str(quantity),'uom':f.own(db,master.Uom,original.uom_id,user).code,'net':str(net),'tax':str(tax),'tax_rate':str(original.snapshot['tax_rate'])})
    first=not previous
    if first and D(order.snapshot['delivery']['total']):
        source=order.snapshot['delivery'];lines.append({'key':'delivery-charge','description':'Delivery charge','hsn_sac':'9968','quantity':'1','base_quantity':'1','uom':'SERVICE','net':source['charge'],'tax':source['tax_amount'],'tax_rate':source['tax_rate']})
    return lines


def sales_invoice(db,user,order,given,key,when,reference,pod_id=None):
    if source_doc(db,user,key):return
    lines=invoice_lines(db,user,order,given,key)
    if not lines:return
    net=sum((D(line['net']) for line in lines),f.ZERO);tax=sum((D(line['tax']) for line in lines),f.ZERO)
    settings=db.get(CompanySettings,user.company_id);place=state_from(order.snapshot['customer']['gstin'],order.snapshot['delivery']['address'])
    legacy=D(f.control(db,user).legacy_coverage.get(str(order.id),0))
    row=f.new(db,user,'legacy_review' if legacy else 'customer_invoice',local_day(db,user,when),customer_id=order.customer_id,net=net,tax=tax,amount=net+tax,
        due_on=local_day(db,user,when)+__import__('datetime').timedelta(days=order.snapshot['terms']['days']),source_key=key,source_kind='pod' if pod_id else 'sales_order',source_id=pod_id or order.id,reference=reference,
        data=c.encode({'order_id':order.id,'order_code':order.code,'pod_id':pod_id,'company':{'name':settings.legal_name or user.company.name,'gstin':settings.gstin,'address':settings.address,'state_code':settings.state_code},
            'customer':order.snapshot['customer'],'delivery':order.snapshot['delivery'],'payment_terms':order.snapshot['terms'],'place_of_supply':place,'tax_split':f.tax_split(db,user,tax,place),'lines':lines,
            'issue': 'This order was already covered by a pre-Finance verified balance; review its historical invoice before billing again.' if legacy else ''}))
    if legacy:row.status='needs_review'
    elif tax and (not place or not settings.gst_enabled or any(not line.get('hsn_sac') for line in lines)):row.status='pending_tax';row.data={**row.data,'issue':'Verify place of supply, HSN/SAC and issuer tax setup before issuing this invoice.'}
    else:v.post(db,row,user)
    f.event(db,user,'invoice.generated',row,{'source':key,'status':row.status})


def sync(db,user):
    control=f.control(db,user,False)
    if not control:return
    # Stock hooks capture cost at the physical posting. This scan repairs any missed hook by source ID.
    for entry in db.scalars(select(stock.Ledger).where(stock.Ledger.company_id==user.company_id,stock.Ledger.created_at>=control.started_at,stock.Ledger.quantity_in!=stock.Ledger.quantity_out,missing(m.Journal,user,'stock:',stock.Ledger.id)).order_by(stock.Ledger.entry_number)):
        stock_post(db,user,entry)
    for attempt in db.scalars(select(logistics.Attempt).where(logistics.Attempt.company_id==user.company_id,logistics.Attempt.created_at>=control.started_at,or_(missing(m.Document,user,'pod:',logistics.Attempt.id),missing(m.Journal,user,'pod-cost:',logistics.Attempt.id))).order_by(logistics.Attempt.created_at,logistics.Attempt.id)):
        given={line['order_line_id']:D(line['quantity']) for line in attempt.lines}
        if not any(given.values()):continue
        delivery=f.own(db,logistics.Delivery,attempt.delivery_id,user);order=f.own(db,sales.SalesOrder,delivery.order_id,user)
        sales_invoice(db,user,order,given,'pod:'+str(attempt.id),attempt.created_at,delivery.code,attempt.id)
        value=f.ZERO
        for line in delivery.data['lines']:value+=f.money(db,user,given.get(line['order_line_id'],f.ZERO)*unit_cost(db,user,order.code,uuid.UUID(line['product_id'])))
        f.journal(db,user,'pod-cost:'+str(attempt.id),local_day(db,user,attempt.created_at),[f.leg('COGS',value),f.leg('TRANSIT',-value)],delivery.code,data={'pod_id':attempt.id,'order_id':order.id})
    for order in db.scalars(select(sales.SalesOrder).where(sales.SalesOrder.company_id==user.company_id,sales.SalesOrder.status.in_(['delivered','closed']),sales.SalesOrder.delivered_at>=control.started_at,or_(missing(m.Document,user,'sales-delivery:',sales.SalesOrder.id),missing(m.Journal,user,'sales-cost:',sales.SalesOrder.id)))):
        if db.scalar(select(logistics.Delivery.id).where(logistics.Delivery.order_id==order.id)):continue
        if not db.scalar(select(stock.Operation.id).where(stock.Operation.company_id==user.company_id,stock.Operation.kind=='dispatch',stock.Operation.reference==order.code)):continue
        given={str(line.id):line.base_quantity for line in db.scalars(select(sales.OrderLine).where(sales.OrderLine.order_id==order.id))}
        sales_invoice(db,user,order,given,'sales-delivery:'+str(order.id),order.delivered_at,order.code)
        value=sum((f.money(db,user,qty*unit_cost(db,user,order.code,f.own(db,sales.OrderLine,uuid.UUID(ident),user).product_id)) for ident,qty in given.items()),f.ZERO)
        f.journal(db,user,'sales-cost:'+str(order.id),local_day(db,user,order.delivered_at),[f.leg('COGS',value),f.leg('TRANSIT',-value)],order.code,data={'order_id':order.id})
    for source in db.scalars(select(procurement.Document).where(procurement.Document.company_id==user.company_id,procurement.Document.kind=='invoice',procurement.Document.status.in_(['approved','part_paid','paid']),missing(m.Document,user,'ap:',procurement.Document.id))):
        key='ap:'+str(source.id)
        if source_doc(db,user,key):continue
        when=__import__('datetime').datetime.fromisoformat(source.data.get('approved_at') or source.updated_at.isoformat())
        if when<control.started_at:continue
        rows=list(db.scalars(select(procurement.Line).where(procurement.Line.document_id==source.id)))
        net=sum((r.net_amount for r in rows),f.ZERO)+D(source.data.get('freight',0))+D(source.data.get('other_charges',0));tax=source.total_amount-net
        supplier=f.own(db,master.Supplier,source.supplier_id,user);place=db.get(CompanySettings,user.company_id).state_code
        standard=sum((f.money(db,user,r.base_quantity*receipt_cost(db,user,source.parent_id,r.product_id)) for r in rows if r.data.get('item_type','stock_goods')=='stock_goods'),f.ZERO)
        nonstock=sum((r.net_amount for r in rows if r.data.get('item_type') in ('service','non_stock_goods')),f.ZERO)
        row=f.new(db,user,'supplier_invoice',local_day(db,user,when),supplier_id=source.supplier_id,source_key=key,source_kind='procurement_invoice',source_id=source.id,
            amount=source.total_amount,net=net,tax=tax,due_on=source.due_on,reference=source.reference,data=c.encode({'supplier_invoice_date':source.data['invoice_date'],'supplier_invoice_number':source.reference,'procurement_code':source.code,'purchase_order_id':source.parent_id,'three_way_match':source.data.get('match_result'),
            'place_of_supply':place,'tax_split':f.tax_split(db,user,tax,place,state_from(supplier.gstin,supplier.address)),'standard_cost':standard,'nonstock_net':nonstock,'charges':D(source.data.get('freight',0))+D(source.data.get('other_charges',0)),
            'supplier':{'code':supplier.code,'name':supplier.name,'gstin':supplier.gstin,'address':supplier.address},'lines':[{'key':str(r.id),'product_id':str(r.product_id) if r.product_id else None,'description':r.data.get('product_name',r.data.get('description','Non-catalogue purchase')),'item_type':r.data.get('item_type','stock_goods'),'hsn_sac':r.data.get('hsn_sac',''),'quantity':str(r.quantity),'net':str(r.net_amount),'tax':str(r.tax_amount),'tax_rate':str(r.tax_rate)} for r in rows]}))
        v.post(db,row,user)
    for source in db.scalars(select(procurement.Document).where(procurement.Document.company_id==user.company_id,procurement.Document.kind=='payment',procurement.Document.status=='posted',procurement.Document.updated_at>=control.started_at,missing(m.Document,user,'payment:',procurement.Document.id))):
        key='payment:'+str(source.id)
        if source_doc(db,user,key):continue
        invoice=source_doc(db,user,'ap:'+str(source.parent_id))
        if not invoice:fail(409,'payable_source_missing','The canonical supplier invoice must be recognized before its payment.')
        funding=db.scalar(select(m.PaymentFunding).where(m.PaymentFunding.company_id==user.company_id,m.PaymentFunding.payment_id==source.id))
        row=f.new(db,user,'payment',max(source.due_on,local_day(db,user,control.started_at)),supplier_id=source.supplier_id,parent_id=invoice.id,bank_account_id=funding.bank_account_id if funding else None,
            amount=source.total_amount,net=source.total_amount,source_key=key,source_kind='procurement_payment',source_id=source.id,reference=source.reference,data={'canonical_payment_code':source.code,'bank_execution_requested':False})
        v.post(db,row,user)
    for source in db.scalars(select(logistics.Collection).where(logistics.Collection.company_id==user.company_id,logistics.Collection.status=='verified',logistics.Collection.created_at>=control.started_at,missing(m.Document,user,'cod:',logistics.Collection.id))):
        if source.created_at<control.started_at or source_doc(db,user,'cod:'+str(source.id)):continue
        delivery=f.own(db,logistics.Delivery,source.delivery_id,user);order=f.own(db,sales.SalesOrder,delivery.order_id,user)
        row=f.new(db,user,'receipt',local_day(db,user,source.created_at),customer_id=order.customer_id,amount=source.amount,net=source.amount,source_key='cod:'+str(source.id),source_kind='cod_collection',source_id=source.id,reference=source.reference,
            data={'delivery_id':str(delivery.id),'verified_by':str(source.reviewed_by),'cash_location':'Driver / settlement clearing; assign actual bank/cash account after deposit'})
        v.post(db,row,user)
        invoices=list(db.scalars(select(m.Document).where(m.Document.company_id==user.company_id,m.Document.source_key=='pod:'+str(source.attempt_id),m.Document.kind=='customer_invoice',m.Document.status=='posted')))
        for invoice in invoices:
            amount=min(f.available(db,row),f.outstanding(db,invoice))
            if amount:f.allocate(db,user,row,invoice,amount,source.reference,'cod-allocation:'+str(source.id))
    for source in db.scalars(select(logistics.Freight).where(logistics.Freight.company_id==user.company_id,logistics.Freight.status=='approved',logistics.Freight.created_at>=control.started_at,missing(m.Document,user,'freight:',logistics.Freight.id))):
        key='freight:'+str(source.id)
        if source_doc(db,user,key):continue
        row=f.new(db,user,'freight_expense',transporter_id=source.transporter_id,amount=source.amount+source.tax,net=source.amount,tax=source.tax,reference=source.invoice_number,source_key=key,source_kind='logistics_freight',source_id=source.id,
            data={'run_id':str(source.run_id),'reference':source.reference,'settlement_required':True})
        v.post(db,row,user)
    allocate_cod(db,user)


def receipt_cost(db,user,po_id,product_id):
    journals=list(db.scalars(select(m.Journal).where(m.Journal.company_id==user.company_id,m.Journal.data['operation_kind'].astext=='receiving',m.Journal.data['purchase_order_id'].astext==str(po_id),m.Journal.data['product_id'].astext==str(product_id))))
    quantity=sum((D(j.data['base_quantity']) for j in journals),f.ZERO)
    return sum((D(j.data['base_quantity'])*D(j.data['unit_cost']) for j in journals),f.ZERO)/quantity if quantity else D(f.control(db,user).legacy_coverage.get('__standard_costs__',{}).get(str(product_id),f.own(db,master.Product,product_id,user).standard_cost))


def allocate_cod(db,user):
    receipt=aliased(m.Document);invoice=aliased(m.Document)
    applied=select(func.coalesce(func.sum(m.Allocation.amount),0)).where(m.Allocation.credit_id==receipt.id,m.Allocation.company_id==user.company_id).correlate(receipt).scalar_subquery()
    settled=select(func.coalesce(func.sum(m.Allocation.amount),0)).where(m.Allocation.debit_id==invoice.id,m.Allocation.company_id==user.company_id).correlate(invoice).scalar_subquery()
    stmt=select(logistics.Collection,receipt,invoice).join(receipt,receipt.source_key==literal('cod:')+cast(logistics.Collection.id,String)).join(invoice,invoice.source_key==literal('pod:')+cast(logistics.Collection.attempt_id,String)).where(logistics.Collection.company_id==user.company_id,logistics.Collection.status=='verified',receipt.company_id==user.company_id,invoice.company_id==user.company_id,receipt.status=='posted',invoice.status=='posted',receipt.amount>applied,invoice.amount>settled)
    for source,credit,debit in db.execute(stmt):
        amount=min(f.available(db,credit),f.outstanding(db,debit))
        if amount:f.allocate(db,user,credit,debit,amount,source.reference,'cod-late:'+str(source.id)+':'+str(credit.version))


def missing(model,user,prefix,source_id):
    return ~select(model.id).where(model.company_id==user.company_id,model.source_key==literal(prefix)+cast(source_id,String)).exists()
