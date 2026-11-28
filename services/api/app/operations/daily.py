"""Business-date workload and physical movement are separate projections."""
from datetime import datetime,time,timedelta
from decimal import Decimal as D
from zoneinfo import ZoneInfo
from sqlalchemy import select
from app.admin.models import CompanySettings
from app.db.models import utcnow
from app.core.security import fail
from app.sales import common as c,models as sales
from app.masters import models as master
from app.wms import models as stock
from app.procurement import models as buy
from app.logistics import models as logistics
from app.documents.sources import external

def build(db,user,day=None,warehouse_id=None):
    if external(user) or not any(c.permitted(user,p) for p in ('wms.view','logistics.all.view')):fail(403,'workload_permission','Warehouse or internal logistics access is required.')
    cache={}
    def own(model):
        if model not in cache:cache[model]=list(db.scalars(select(model).where(model.company_id==user.company_id)))
        return cache[model]
    warehouses={r.id:r for r in own(master.Warehouse)}
    if warehouse_id and warehouse_id not in warehouses:fail(404,'warehouse_missing','Select a warehouse in your company.')
    settings=db.get(CompanySettings,user.company_id);config=(warehouses[warehouse_id].operating_window or {}) if warehouse_id else {};tz=ZoneInfo(config.get('timezone') or (settings.timezone if settings else 'Asia/Kolkata'))
    now=utcnow().astimezone(tz);cutoff=time.fromisoformat(config.get('cutoff','00:00'));day=day or (now.date()-timedelta(days=1) if now.time()<cutoff else now.date())
    start=datetime.combine(day,time.fromisoformat(config.get('shift_start','00:00')),tz);end=datetime.combine(day,time.fromisoformat(config.get('shift_end','00:00')),tz)
    if end<=start:end+=timedelta(days=1)
    bins={r.id:r for r in own(master.Bin)};products={r.id:r for r in own(master.Product)};uoms={r.id:r.code for r in own(master.Uom)}
    def local(dt):return dt.astimezone(tz).date()
    def site(ident):return not warehouse_id or str(ident)==str(warehouse_id)
    def timing(due):return 'unscheduled' if not due else 'overdue' if due<day else 'today' if due==day else 'upcoming'
    incoming=[];outgoing=[];actual=[]
    suppliers={r.id:r.name for r in own(master.Supplier)};drivers={r.id:r.name for r in own(master.Driver)};vehicles={r.id:r.registration_number for r in own(master.Vehicle)};people={r.id:r.full_name for r in own(__import__('app.db.models',fromlist=['User']).User)}
    docs=own(buy.Document);docmap={r.id:r for r in docs};lines=own(buy.Line);receipts=own(buy.ReceiptLine)
    for po in [r for r in docs if r.kind=='po' and r.status not in ('draft','pending_approval','cancelled','rejected','supplier_rejected','received') and site(r.warehouse_id)]:
        for line in [r for r in lines if r.document_id==po.id and r.data.get('item_type','stock_goods')=='stock_goods']:
            got=[r for r in receipts if r.po_line_id==line.id];received=sum((r.received for r in got),D(0));remaining=max(D(0),line.base_quantity-received)
            if not remaining and not any(r.hold or r.accepted>r.putaway for r in got):continue
            asns=[a for a in lines if a.source_line_id==line.id and docmap[a.document_id].kind=='asn' and docmap[a.document_id].status not in ('cancelled','rejected')]
            due=min((docmap[a.document_id].due_on for a in asns if docmap[a.document_id].due_on),default=po.due_on)
            incoming.append({'id':str(line.id),'reference':po.code,'source':'purchase_order','warehouse_id':po.warehouse_id,'product':line.data.get('product_name',''),'product_id':line.product_id,'uom':uoms[line.base_uom_id],'expected':line.base_quantity,'received':received,'remaining':remaining,'accepted':sum((r.accepted for r in got),D(0)),'rejected_damage':sum((r.rejected+r.damaged for r in got),D(0)),'hold':sum((r.hold for r in got),D(0)),'putaway':sum((r.putaway for r in got),D(0)),'due_on':due,'timing':timing(due),'status':po.status,'supplier':suppliers.get(po.supplier_id,''),'carrier':list({docmap[a.document_id].data.get('carrier','Not recorded') for a in asns}),'rescheduled':bool(due and po.due_on and due!=po.due_on),'asn':[docmap[a.document_id].code for a in asns],'exception':'Missing ASN' if not asns else '', 'owner_id':po.created_by,'owner':people.get(po.created_by,'Unassigned'),'path':'/operations?view=purchasing&record='+str(po.id)})
    operations=own(stock.Operation)
    for op in [r for r in operations if r.kind=='stock-transfer']:
        target=bins.get(__import__('uuid').UUID(op.data['target_bin_id']));source=bins.get(__import__('uuid').UUID(op.data['source_bin_id']));product=products[__import__('uuid').UUID(op.data['product_id'])]
        common={'id':str(op.id),'reference':op.code,'source':'warehouse_transfer','product':product.name,'product_id':product.id,'uom':uoms[product.uom_id],'expected':D(op.data['quantity']),'status':op.status,'path':'/wms?operation='+str(op.id),'owner_id':op.created_by}
        if op.status=='in_transit' and target and site(target.warehouse_id):incoming.append({**common,'warehouse_id':target.warehouse_id,'due_on':None,'timing':'unscheduled','remaining':D(op.data['quantity']),'exception':'Transfer arrival date not recorded'})
        if source and site(source.warehouse_id) and local(op.created_at)==day:outgoing.append({**common,'warehouse_id':source.warehouse_id,'due_on':day,'timing':'today','actual_departure':op.created_at})
    reservations=own(stock.Reservation);deliveries=own(logistics.Delivery);runs={r.id:r for r in own(logistics.Run)}
    for order in [r for r in own(sales.SalesOrder) if r.status in ('credit_approved','allocated','picking','packed','dispatched')]:
        delivery=next((r for r in deliveries if r.order_id==order.id),None);run=runs.get(delivery.run_id) if delivery else None
        for line in [r for r in own(sales.OrderLine) if r.order_id==order.id]:
            locations={bins[r.bin_id].warehouse_id for r in reservations if r.order_line_id==line.id}
            if not locations:locations={__import__('uuid').UUID(delivery.data['warehouse_id'])} if delivery else set()
            if warehouse_id and warehouse_id not in locations:continue
            due=delivery.planned_date if delivery else None
            outgoing.append({'id':str(line.id),'reference':order.code,'source':'customer_order','product':products[line.product_id].name,'product_id':line.product_id,'uom':uoms[line.base_uom_id],'expected':sum((r.quantity for r in reservations if r.order_line_id==line.id and r.status!='released' and bins[r.bin_id].warehouse_id==warehouse_id),D(0)) if warehouse_id else line.base_quantity,'ordered':line.base_quantity,'attribution':'Selected warehouse active allocation' if warehouse_id else 'Whole order line; warehouse attribution shown separately','due_on':due,'timing':timing(due),'status':order.status,'delivery_status':delivery.status if delivery else 'not_planned','run':run.code if run else '', 'driver_id':run.driver_id if run else None,'driver':drivers.get(run.driver_id,'Unassigned') if run else 'Unassigned','vehicle_id':run.vehicle_id if run else None,'vehicle':vehicles.get(run.vehicle_id,'Unassigned') if run else 'Unassigned','rescheduled':bool(delivery and delivery.planned_date!=delivery.promised_date),'remaining_dispatch':max(D(0),line.base_quantity-sum((r.quantity for r in reservations if r.order_line_id==line.id and r.status=='dispatched'),D(0))),'warehouse_ids':list(locations),'staging_bins':list({str(r.staging_bin_id) for r in reservations if r.order_line_id==line.id and r.staging_bin_id}),'owner_id':order.executive_id,'exception':'Unscheduled dispatch' if not due else '', 'path':'/sales'})
    opmap={r.id:r for r in operations}
    for row in own(stock.Ledger):
        if not site(row.warehouse_id) or not start<=row.created_at.astimezone(tz)<end:continue
        op=opmap[row.operation_id]
        if op.kind not in ('receiving','dispatch','stock-transfer'):continue
        # Only boundary movements, not receiving→QC or storage→dispatch staging.
        direction='incoming' if op.kind=='receiving' and row.quantity_in or op.kind=='stock-transfer' and row.bucket=='available' and row.quantity_in else 'outgoing' if op.kind=='dispatch' and row.quantity_out or op.kind=='stock-transfer' and row.bucket=='available' and row.quantity_out else None
        if direction:actual.append({'id':str(row.id),'reference':row.document_reference,'source':op.kind,'direction':direction,'warehouse_id':row.warehouse_id,'bin':bins[row.bin_id].code,'product':products[row.product_id].name,'uom':uoms[row.uom_id],'quantity':row.quantity_in or row.quantity_out,'at':row.created_at,'owner_id':row.actor_id,'path':'/wms'})
    return {'day':day,'timezone':str(tz),'window_start':start,'window_end':end,'as_of':utcnow(),'incoming':incoming,'outgoing':outgoing,'actual':actual,'basis':'Expected workload includes overdue, unscheduled and upcoming rows with explicit timing. Actuals are warehouse-boundary ledger movements in the selected shift, distinct from POD/customer sales.'}
