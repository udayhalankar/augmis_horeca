from app.sales.fulfilment import advance
from app.approvals.service import bridge as approval_bridge
"""Company-serialized inventory commands. No other service writes stock balances."""
import uuid
from decimal import Decimal as D
from sqlalchemy import func, select, or_
from app.core.security import fail
from app.db.models import User, utcnow
from app.masters import models as master
from app.masters.service import allocate_number, check_version, company_record
from app.procurement.models import Requirement
from app.sales import common as c, credit, models as sales
from . import models as m

ZERO = D(0)


def owned(db, model, ident, user):
    return company_record(db, model, ident, user.company_id)


def product(db, ident, user, active=True):
    row = owned(db, master.Product, ident, user)
    if row.item_type!='stock_goods':fail(409,'non_stock_inventory','Services and non-stock goods use acceptance, not physical inventory.')
    uom = owned(db, master.Uom, row.uom_id, user)
    if active and (not row.is_active or not uom.is_active or not row.in_catalogue or row.catalogue_status!='approved'): fail(409, 'inactive_product', 'Use an active product and base UOM.')
    return row


def precision(db, row, quantity):
    places = db.get(master.Uom, row.uom_id).decimal_places
    if quantity != quantity.quantize(D(1).scaleb(-places)):
        fail(422, 'stock_quantity_precision', f'Use at most {places} decimal places in the product base UOM.')


def location(db, ident, user, area=None, active=True):
    row = owned(db, master.Bin, ident, user)
    warehouse = owned(db, master.Warehouse, row.warehouse_id, user)
    ancestors = [row, warehouse]
    if row.zone_id:
        zone = owned(db, master.Zone, row.zone_id, user); ancestors.append(zone)
        if zone.warehouse_id != warehouse.id: fail(409, 'bin_hierarchy_changed', 'Correct this bin hierarchy before use.')
    if row.rack_id:
        rack = owned(db, master.Rack, row.rack_id, user); ancestors.append(rack)
        if rack.zone_id != row.zone_id: fail(409, 'bin_hierarchy_changed', 'Correct this bin hierarchy before use.')
    if active and any(not item.is_active for item in ancestors): fail(409, 'inactive_location', 'Use an active bin, rack, zone and warehouse.')
    if area and row.area_type not in area: fail(422, 'bin_area', 'Select a bin with area type: '+', '.join(area)+'.')
    return row


def eligible(db, bin_id, company_id):
    # Used for derived availability only; writes additionally validate hierarchy.
    row = db.get(master.Bin, bin_id)
    if not row or row.company_id != company_id or row.area_type != 'storage' or not row.is_active or (row.storage or {}).get('blocked'): return False
    warehouse = db.get(master.Warehouse, row.warehouse_id)
    if not warehouse or warehouse.company_id != company_id or not warehouse.is_active: return False
    if row.zone_id:
        zone = db.get(master.Zone, row.zone_id)
        if not zone or not zone.is_active or zone.company_id != company_id or zone.warehouse_id != warehouse.id: return False
    if row.rack_id:
        rack = db.get(master.Rack, row.rack_id)
        if not rack or not rack.is_active or rack.company_id != company_id or rack.zone_id != row.zone_id: return False
    return True


def balance(db, p, b, bucket, user):
    row = db.scalar(select(m.Balance).where(m.Balance.company_id == user.company_id, m.Balance.product_id == p.id,
        m.Balance.bin_id == b.id, m.Balance.bucket == bucket))
    if not row:
        row = m.Balance(company_id=user.company_id, product_id=p.id, bin_id=b.id, warehouse_id=b.warehouse_id,
            uom_id=p.uom_id, bucket=bucket, quantity=ZERO, reserved=ZERO, version=1)
        db.add(row); db.flush()
    if row.uom_id != p.uom_id or row.warehouse_id != b.warehouse_id: fail(409, 'stock_master_changed', 'Stock history conflicts with the current master. Restore its original UOM/location.')
    return row


def operation(db, user, kind, data, status='posted', reference='', business_key=None):
    if business_key and db.scalar(select(m.Operation.id).where(m.Operation.company_id == user.company_id, m.Operation.business_key == business_key)):
        fail(409, 'duplicate_receipt', 'This supplier delivery has already been received. Open its existing GRN.')
    row = m.Operation(company_id=user.company_id, code=allocate_number(db, user.company_id, 'GRN' if kind == 'receiving' else 'WMS'),
        kind=kind, status=status, created_by=user.id, reference=reference, note=data.note,
        data=data.model_dump(mode='json', exclude={'command_id', 'version', 'note'}), business_key=business_key)
    db.add(row); db.flush(); return row


def post(db, user, op, p, b, bucket, quantity=ZERO, reserved=ZERO):
    quantity, reserved = D(quantity), D(reserved)
    if not quantity and not reserved: return
    precision(db, p, abs(quantity)); precision(db, p, abs(reserved))
    if quantity>0 and bucket!='transit':
        from app.operations.storage import guard
        guard(db,user,op,p,b,quantity)
    row = balance(db, p, b, bucket, user)
    after, allocated = row.quantity+quantity, row.reserved+reserved
    if after < 0 or allocated < 0 or allocated > after or (bucket != 'available' and allocated):
        fail(409, 'insufficient_stock', 'There is insufficient unreserved stock in this bin/state. Refresh stock and retry.')
    if abs(after) > D('999999999999999999999999'): fail(422, 'stock_limit', 'Stock exceeds the supported balance limit.')
    row.quantity = after; row.reserved = allocated; row.version += 1
    ledger = m.Ledger(company_id=user.company_id, operation_id=op.id, document_reference=op.reference or op.code,
        actor_id=user.id, product_id=p.id, warehouse_id=b.warehouse_id, bin_id=b.id, uom_id=p.uom_id, bucket=bucket,
        quantity_in=max(quantity,ZERO), quantity_out=max(-quantity,ZERO), reserved_delta=reserved,
        balance_after=after, reserved_after=allocated)
    db.add(ledger)
    db.flush()
    from app.finance.integration import stock_post
    stock_post(db,user,ledger,p,op)


def shift(db, user, op, p, source, source_bucket, target, target_bucket, qty):
    if source.id == target.id and source_bucket == target_bucket: fail(422, 'same_stock_location', 'Choose a different bin or stock state.')
    post(db,user,op,p,source,source_bucket,-qty)
    post(db,user,op,p,target,target_bucket,qty)


def output(row):
    return c.encode({key:getattr(row,key) for key in ('id','code','kind','status','version','created_by','reviewed_by','reference','note','data','created_at','updated_at')})


def stock_rows(db, company, product_id=None, warehouse_id=None, product_ids=None):
    stmt = select(m.Balance).where(m.Balance.company_id == company)
    if product_id: stmt = stmt.where(m.Balance.product_id == product_id)
    if product_ids is not None: stmt = stmt.where(m.Balance.product_id.in_(list(product_ids)))
    if warehouse_id: stmt = stmt.where(m.Balance.warehouse_id == warehouse_id)
    return list(db.scalars(stmt.order_by(m.Balance.created_at,m.Balance.id)))


def available(db, company, product_id, warehouse_id=None):
    p = db.get(master.Product,product_id)
    if not p or p.company_id != company or not p.is_active or not db.get(master.Uom,p.uom_id).is_active: return ZERO
    return sum((row.quantity-row.reserved for row in stock_rows(db,company,product_id,warehouse_id)
        if row.bucket == 'available' and eligible(db,row.bin_id,company)), ZERO)


def catalogue_availability(db, p):
    rows = stock_rows(db,p.company_id,p.id)
    if not rows: return {'status':'unverified','label':'Availability to be confirmed','available_quantity':None}
    qty = available(db,p.company_id,p.id)/p.sales_conversion_factor
    places = db.get(master.Uom,p.sales_uom_id).decimal_places
    from decimal import ROUND_DOWN
    qty = qty.quantize(D(1).scaleb(-places),rounding=ROUND_DOWN)
    return {'status':'in_stock' if qty > 0 else 'out_of_stock','label':'In stock' if qty > 0 else 'Currently unavailable','available_quantity':str(qty)}


def receive(db,data,user):
    from app.procurement import receiving
    procurement_plan = receiving.receiving_plan(db,data,user)
    supplier = owned(db,master.Supplier,data.supplier_id,user)
    if not supplier.is_active or supplier.status != 'approved': fail(409,'supplier_not_approved','Receive only from an active approved supplier.')
    b = location(db,data.bin_id,user,{'receiving'})
    if len({line.product_id for line in data.lines}) != len(data.lines): fail(422,'duplicate_receipt_line','Combine each product into one receipt line.')
    key = c.digest({'supplier':supplier.id,'po':data.supplier_po_reference.casefold(),'delivery':data.delivery_reference.casefold()})
    op = operation(db,user,'receiving',data,reference=data.delivery_reference,business_key=key)
    lines = []
    for line in data.lines:
        p = product(db,line.product_id,user)
        for qty in (line.expected_quantity,line.received_quantity,line.damaged_quantity): precision(db,p,qty)
        post(db,user,op,p,b,'receiving',line.received_quantity-line.damaged_quantity)
        post(db,user,op,p,b,'damage',line.damaged_quantity)
        lines.append({**line.model_dump(mode='json'),'product_code':p.code,'shortage_quantity':str(line.expected_quantity-line.received_quantity),'uom_id':str(p.uom_id)})
    op.data = {**op.data,'lines':lines,'po_provenance':'external_supplier_reference','warehouse_id':str(b.warehouse_id)}
    receiving.received(db,procurement_plan,op,user)
    refresh_requirements(db,user,b.warehouse_id); return output(op)


def qc(db,data,user):
    if not data.note: fail(422,'inspection_note_required','Record the QC inspection or hold-release outcome.')
    p = product(db,data.product_id,user,active=False); b = location(db,data.bin_id,user)
    op = operation(db,user,'qc',data)
    from app.procurement.receiving import inspect
    inspect(db,data,op,user)
    from app.business_events.service import emit
    emit(db,user,'grn.accepted' if data.accepted_quantity else 'grn.inspected','inventory_operation',op.id,{'operation_id':op.id,'data':data.model_dump(mode='json'),'reference':op.code},'qc:'+str(op.id),inline=True)
    refresh_requirements(db,user,b.warehouse_id); return output(op)


def move(db,data,user,kind):
    p = product(db,data.product_id,user); source = location(db,data.source_bin_id,user)
    target = location(db,data.target_bin_id,user,{'storage'})
    if source.id == target.id and kind != 'putaway': fail(422,'same_bin','Choose a different destination bin.')
    cross = source.warehouse_id != target.warehouse_id
    if (kind == 'stock-transfer') != cross: fail(422,'transfer_scope','Use a warehouse transfer across warehouses and bin transfer/putaway within a warehouse.')
    if kind != 'putaway' and source.area_type != 'storage': fail(422,'source_storage_required','Only sellable storage stock can be transferred.')
    op = operation(db,user,kind,data,status='in_transit' if cross else 'posted')
    if kind == 'putaway':
        from app.procurement.receiving import putaway
        putaway(db,data,op,user)
    elif data.receipt_line_id: fail(422,'receipt_reference_scope','Receipt provenance applies only to putaway, not stock/bin transfers.')
    shift(db,user,op,p,source,'accepted' if kind == 'putaway' else 'available',source if cross else target,'transit' if cross else 'available',data.quantity)
    refresh_requirements(db,user,source.warehouse_id); refresh_requirements(db,user,target.warehouse_id)
    return output(op)


def receive_transfer(db,op,data,user):
    check_version(op,data.version)
    if op.kind != 'stock-transfer' or op.status != 'in_transit': fail(409,'transfer_state','Only an in-transit warehouse transfer can be received.')
    p = product(db,uuid.UUID(op.data['product_id']),user,active=False)
    source = location(db,uuid.UUID(op.data['source_bin_id']),user,active=False)
    target = location(db,uuid.UUID(op.data['target_bin_id']),user,{'storage'})
    shift(db,user,op,p,source,'transit',target,'available',D(op.data['quantity']))
    op.status = 'received'; op.version += 1; op.reviewed_by = user.id
    op.data = {**op.data,'received_at':utcnow().isoformat(),'receipt_note':data.note}
    refresh_requirements(db,user,target.warehouse_id); return output(op)


def disposition(db,data,user):
    if not data.note: fail(422,'disposition_reason','Record why the stock is held or damaged.')
    p = product(db,data.product_id,user,active=False); b = location(db,data.bin_id,user)
    op = operation(db,user,'disposition',data)
    from app.procurement.receiving import disposition as procurement_disposition
    procurement_disposition(db,data,op,user)
    shift(db,user,op,p,b,data.source_bucket,b,data.target_bucket,data.quantity)
    refresh_requirements(db,user,b.warehouse_id); return output(op)


def request_adjustment(db,data,user,count=False):
    if not data.note: fail(422,'stock_reason_required','Record the reason and supporting count/opening-stock evidence.')
    p = product(db,data.product_id,user,active=False); b = location(db,data.bin_id,user,{'storage'} if data.bucket == 'available' else None)
    row = balance(db,p,b,data.bucket,user)
    if not count and not data.quantity_change: fail(422,'zero_adjustment','Enter a nonzero quantity change.')
    if not count: precision(db,p,abs(data.quantity_change))
    op = operation(db,user,'cycle-count' if count else 'adjustment',data,status='counting' if count else 'pending_approval')
    op.data = {**op.data,'balance_version':row.version,'expected_quantity':str(row.quantity),'reserved_quantity':str(row.reserved)}
    return output(op)


def submit_count(db,op,data,user):
    check_version(op,data.version)
    if op.kind != 'cycle-count' or op.status != 'counting': fail(409,'count_state','This count has already been submitted.')
    if user.id != op.created_by: fail(403,'count_owner','Only the assigned counter can submit this count.')
    p = product(db,uuid.UUID(op.data['product_id']),user,active=False); precision(db,p,data.counted_quantity)
    b = location(db,uuid.UUID(op.data['bin_id']),user); row = balance(db,p,b,op.data['bucket'],user)
    if row.version != op.data['balance_version']: fail(409,'count_stock_changed','Stock changed while counting. Start a fresh count before submission.')
    delta = data.counted_quantity-D(op.data['expected_quantity'])
    op.data = {**op.data,'counted_quantity':str(data.counted_quantity),'quantity_change':str(delta),'counter_note':data.note}
    op.status = 'pending_approval' if delta else 'matched'; op.version += 1
    return output(op)


@approval_bridge('stock')
def review(db,op,data,user):
    check_version(op,data.version)
    if op.kind not in ('adjustment','cycle-count') or op.status != 'pending_approval': fail(409,'adjustment_state','Only pending stock variances can be reviewed.')
    if op.created_by == user.id: fail(403,'self_approval','A different authorized person must review a stock adjustment.')
    if not data.note: fail(422,'review_reason','Record the approval or rejection reason.')
    if data.decision == 'approve':
        p = product(db,uuid.UUID(op.data['product_id']),user,active=False)
        b = location(db,uuid.UUID(op.data['bin_id']),user,{'storage'} if op.data['bucket'] == 'available' else None)
        row = balance(db,p,b,op.data['bucket'],user)
        if row.version != op.data['balance_version']: fail(409,'adjustment_stock_changed','Stock changed after this request/count. Reject it and create a fresh request.')
        from app.procurement.receiving import adjustment as procurement_adjustment
        procurement_adjustment(db,op,user,D(op.data['quantity_change']))
        post(db,user,op,p,b,op.data['bucket'],D(op.data['quantity_change']))
        refresh_requirements(db,user,b.warehouse_id,p.id)
    op.status = 'posted' if data.decision == 'approve' else 'rejected'; op.reviewed_by = user.id; op.version += 1
    op.data = {**op.data,'review_note':data.note,'reviewed_at':utcnow().isoformat()}
    return output(op)


def order(db,ident,user): return owned(db,sales.SalesOrder,ident,user)


def order_output(db,item,user):
    lines = list(db.scalars(select(sales.OrderLine).where(sales.OrderLine.order_id == item.id,sales.OrderLine.company_id == user.company_id).order_by(sales.OrderLine.line_number)))
    reservations = list(db.scalars(select(m.Reservation).where(m.Reservation.company_id == user.company_id,m.Reservation.order_id == item.id).order_by(m.Reservation.created_at,m.Reservation.id)))
    packing = db.scalar(select(m.Operation).where(m.Operation.company_id == user.company_id,m.Operation.kind == 'packing',m.Operation.status == 'posted',m.Operation.reference == item.code).order_by(m.Operation.created_at.desc()).limit(1))
    return c.encode({'id':item.id,'code':item.code,'status':item.status,'version':item.version,
        'customer_name':item.snapshot['customer']['name'],'delivery':{key:value for key,value in item.snapshot['delivery'].items() if key in ('method','address','requested_date')},
        'lines':[{'id':line.id,'product_id':line.product_id,'product_code':owned(db,master.Product,line.product_id,user).code,
            'product_name':owned(db,master.Product,line.product_id,user).name,'uom_id':line.base_uom_id,'base_quantity':line.base_quantity,
            'reserved_quantity':sum((r.quantity for r in reservations if r.order_line_id == line.id and r.status in ('reserved','picked')),ZERO),
            'shortage_quantity':max(ZERO,line.base_quantity-sum((r.quantity for r in reservations if r.order_line_id == line.id and r.status in ('reserved','picked','dispatched')),ZERO))} for line in lines],
        'reservations':[{'id':r.id,'order_line_id':r.order_line_id,'product_id':r.product_id,'bin_id':r.bin_id,
            'bin_code':owned(db,master.Bin,r.bin_id,user).code,'quantity':r.quantity,'status':r.status,'picker_id':r.picker_id,
            'picker_name':owned(db,User,r.picker_id,user).full_name if r.picker_id else None,
            'staging_bin_id':r.staging_bin_id,'staging_bin_code':owned(db,master.Bin,r.staging_bin_id,user).code if r.staging_bin_id else None,'picked_at':r.picked_at} for r in reservations],
        'packing':output(packing) if packing else None})


def reserve(db,item,data,user):
    check_version(item,data.version)
    if item.status != 'credit_approved': fail(409,'reservation_state','Reserve a credit-approved order. Release existing reservations before changing its warehouse.')
    credit.gate(db,item,user)
    wh = owned(db,master.Warehouse,data.warehouse_id,user)
    if not wh.is_active: fail(409,'inactive_warehouse','Choose an active warehouse.')
    active = list(db.scalars(select(m.Reservation).where(m.Reservation.company_id == user.company_id,m.Reservation.order_id == item.id,m.Reservation.status.in_(['reserved','picked']))))
    if any(owned(db,master.Bin,r.bin_id,user).warehouse_id != wh.id for r in active): fail(409,'reservation_warehouse','Release existing reservations before changing warehouse.')
    if (item.fulfilment or {}).get('policy')=='wait_complete':
        sites=item.fulfilment.get('warehouse_ids',[])
        if sites and str(wh.id) not in sites:fail(409,'store_warehouse','Reserve this storefront order only from an eligible fulfilment warehouse.')
        for line in db.scalars(select(sales.OrderLine).where(sales.OrderLine.order_id==item.id,sales.OrderLine.company_id==user.company_id)):
            held=sum((r.quantity for r in active if r.order_line_id==line.id),ZERO)
            if available(db,user.company_id,line.product_id,wh.id)+held<line.base_quantity:fail(409,'backorder_wait_complete','This order waits for complete usable stock; review uncovered demand and inbound supply.')
    op = operation(db,user,'reservation',data,reference=item.code)
    op.data = {**op.data,'order_id':str(item.id)}
    shortage = False
    for line in db.scalars(select(sales.OrderLine).where(sales.OrderLine.company_id == user.company_id,sales.OrderLine.order_id == item.id).order_by(sales.OrderLine.line_number)):
        p = product(db,line.product_id,user)
        if p.uom_id != line.base_uom_id: fail(409,'order_uom_changed','Order base UOM no longer matches its product.')
        precision(db,p,line.base_quantity)
        need = line.base_quantity-sum((r.quantity for r in active if r.order_line_id == line.id),ZERO)
        for row in stock_rows(db,user.company_id,p.id,wh.id):
            if need <= 0: break
            if row.bucket != 'available' or not eligible(db,row.bin_id,user.company_id): continue
            qty = min(need,row.quantity-row.reserved)
            if qty <= 0: continue
            b = location(db,row.bin_id,user,{'storage'})
            post(db,user,op,p,b,'available',reserved=qty)
            r = m.Reservation(company_id=user.company_id,order_id=item.id,order_line_id=line.id,product_id=p.id,bin_id=b.id,quantity=qty)
            db.add(r); active.append(r); need -= qty
        shortage |= need > 0
    db.flush()
    advance(item,user,'partial_reservation' if shortage else 'reservation')
    c.event(db,user,'order.allocated' if not shortage else 'order.stock_shortage',order=item,reference=op.code,
        details={'inventory_posted':True,'warehouse_id':str(wh.id),'partial_reservation':shortage})
    refresh_requirements(db,user,wh.id)
    if (item.fulfilment or {}).get('policy')=='wait_complete':
        from app.commerce.waiting import notify_change
        from app.work.service import resolve_integration_task
        notify_change(db,item,'allocated');resolve_integration_task(db,user,'backorder:'+str(item.id))
    return order_output(db,item,user)


def release(db,item,data,user):
    check_version(item,data.version)
    if item.status not in ('credit_approved','allocated','picking','packed'): fail(409,'release_state','Only undispatched WMS reservations can be released.')
    if not data.note: fail(422,'release_reason','Record the reason and physically return picked goods to their source bins.')
    release_order(db,item,data,user)
    advance(item,user,'release')
    return order_output(db,item,user)


def release_order(db,item,data,user):
    from app.logistics.models import Delivery
    if db.scalar(select(Delivery.id).where(Delivery.order_id==item.id,Delivery.company_id==user.company_id,Delivery.status!='cancelled')):
        fail(409,'delivery_plan_active','Cancel the unstarted Logistics delivery plan before releasing this order stock.')
    rows = list(db.scalars(select(m.Reservation).where(m.Reservation.company_id == user.company_id,m.Reservation.order_id == item.id,m.Reservation.status.in_(['reserved','picked']))))
    attempts = list(db.scalars(select(m.Operation).where(m.Operation.company_id == user.company_id,m.Operation.kind == 'reservation',m.Operation.reference == item.code,m.Operation.status != 'released')))
    if not rows and not attempts: return
    if not c.permitted(user,'wms.reserve') or (any(r.status == 'picked' for r in rows) and not c.permitted(user,'wms.pick')):
        fail(403,'stock_release_permission','A warehouse operator must release reserved/picked stock before cancellation.')
    op = operation(db,user,'release',data,reference=item.code); warehouses = {uuid.UUID(a.data['warehouse_id']) for a in attempts}
    for r in rows:
        p = product(db,r.product_id,user,active=False); b = location(db,r.bin_id,user,{'storage'})
        if r.status == 'reserved': post(db,user,op,p,b,'available',reserved=-r.quantity)
        else: shift(db,user,op,p,location(db,r.staging_bin_id,user),'picked',b,'available',r.quantity)
        r.status = 'released'; warehouses.add(b.warehouse_id)
    db.flush()
    # End the old shortage signal as well as actual reservations.
    for attempt in attempts:
        attempt.status = 'released'; attempt.version += 1
    for packing in db.scalars(select(m.Operation).where(m.Operation.company_id == user.company_id,m.Operation.kind == 'packing',m.Operation.reference == item.code,m.Operation.status == 'posted')):
        packing.status = 'released'; packing.version += 1
    for wh in warehouses: refresh_requirements(db,user,wh)
    c.event(db,user,'order.stock_released',order=item,reference=op.code,note=data.note,details={'inventory_posted':True})


def pick(db,item,data,user):
    check_version(item,data.version)
    if item.status not in ('allocated','picking'): fail(409,'pick_state','Fully allocate the order before picking.')
    ids = set(data.reservation_ids)
    rows = list(db.scalars(select(m.Reservation).where(m.Reservation.company_id == user.company_id,m.Reservation.order_id == item.id,m.Reservation.id.in_(ids))))
    if len(ids) != len(data.reservation_ids) or len(rows) != len(ids) or any(r.status != 'reserved' for r in rows): fail(409,'pick_lines','Select unique, unpicked reservation lines belonging to this order.')
    op = operation(db,user,'picking',data,reference=item.code)
    staging = location(db,data.staging_bin_id,user,{'dispatch'})
    for r in rows:
        p = product(db,r.product_id,user,active=False); b = location(db,r.bin_id,user,{'storage'})
        if staging.warehouse_id != b.warehouse_id: fail(422,'staging_warehouse','Use a dispatch staging bin in the reservation warehouse.')
        post(db,user,op,p,b,'available',-r.quantity,reserved=-r.quantity)
        post(db,user,op,p,staging,'picked',r.quantity)
        r.status = 'picked'; r.picker_id = user.id; r.staging_bin_id = staging.id; r.picked_at = utcnow()
    advance(item,user,'pick')
    c.event(db,user,'order.picking',order=item,reference=op.code,details={'inventory_posted':True,'reservation_ids':[str(r.id) for r in rows]})
    db.flush(); return order_output(db,item,user)


def fully_picked(db,item,user):
    rows = list(db.scalars(select(m.Reservation).where(m.Reservation.company_id == user.company_id,m.Reservation.order_id == item.id,m.Reservation.status != 'released')))
    lines = list(db.scalars(select(sales.OrderLine).where(sales.OrderLine.company_id == user.company_id,sales.OrderLine.order_id == item.id)))
    if not rows or any(r.status != 'picked' for r in rows) or any(sum((r.quantity for r in rows if r.order_line_id == l.id),ZERO) != l.base_quantity for l in lines):
        fail(409,'picking_incomplete','Pick every reserved line in full before packing or dispatch.')
    return rows


def pack(db,item,data,user):
    check_version(item,data.version)
    if item.status != 'picking': fail(409,'packing_state','Pack a fully picked order.')
    fully_picked(db,item,user)
    op = operation(db,user,'packing',data,reference=item.code)
    advance(item,user,'pack')
    c.event(db,user,'order.packed',order=item,reference=op.code,details={'inventory_posted':True,'cartons':data.cartons,'weight_kg':str(data.weight_kg)})
    db.flush(); return order_output(db,item,user)


def dispatch(db,item,data,user):
    check_version(item,data.version)
    if item.status != 'packed': fail(409,'dispatch_state','Dispatch a packed order.')
    credit.gate(db,item,user)
    rows = fully_picked(db,item,user); op = operation(db,user,'dispatch',data,reference=item.code)
    warehouses = set()
    for r in rows:
        p = product(db,r.product_id,user); b = location(db,r.staging_bin_id,user,{'dispatch'})
        post(db,user,op,p,b,'picked',-r.quantity); r.status = 'dispatched'; warehouses.add(b.warehouse_id)
    advance(item,user,'dispatch')
    c.event(db,user,'order.dispatched',order=item,reference=data.dispatch_reference,details={'inventory_posted':True,'inventory_operation_id':str(op.id)})
    for wh in warehouses: refresh_requirements(db,user,wh)
    db.flush(); return order_output(db,item,user)


def refresh_requirements(db,user,warehouse_id,product_id=None):
    """One net requirement per product/warehouse: shortages and reorder signals never add twice."""
    db.flush()
    wh = owned(db,master.Warehouse,warehouse_id,user)
    unmet = {}
    attempts = list(db.scalars(select(m.Operation).where(m.Operation.company_id == user.company_id,m.Operation.kind == 'reservation',m.Operation.status != 'released').order_by(m.Operation.created_at,m.Operation.id)))
    seen = set()
    for attempt in reversed(attempts):
        oid = attempt.data.get('order_id')
        if not oid or oid in seen: continue
        seen.add(oid)
        if attempt.data.get('warehouse_id') != str(wh.id): continue
        item = owned(db,sales.SalesOrder,uuid.UUID(oid),user)
        if item.status not in ('credit_approved','allocated','picking','packed'): continue
        for line in db.scalars(select(sales.OrderLine).where(sales.OrderLine.company_id == user.company_id,sales.OrderLine.order_id == item.id)):
            reserved = db.scalar(select(func.coalesce(func.sum(m.Reservation.quantity),0)).where(m.Reservation.company_id == user.company_id,
                m.Reservation.order_line_id == line.id,m.Reservation.status.in_(['reserved','picked'])))
            unmet[line.product_id] = unmet.get(line.product_id,ZERO)+max(ZERO,line.base_quantity-reserved)
    for order in db.scalars(select(sales.SalesOrder).where(sales.SalesOrder.company_id==user.company_id,sales.SalesOrder.status.in_(['confirmed','credit_approved']))):
        cfg=order.fulfilment or {};sites=cfg.get('warehouse_ids',[])
        if cfg.get('policy')!='wait_complete' or str(order.id) in seen:continue
        active_sites=list(db.scalars(select(master.Warehouse.id).where(master.Warehouse.company_id==user.company_id,master.Warehouse.is_active)))
        primary=sites[0] if sites else str(active_sites[0]) if len(active_sites)==1 else None
        if primary!=str(wh.id):continue
        for line in db.scalars(select(sales.OrderLine).where(sales.OrderLine.order_id==order.id)):
            unmet[line.product_id]=unmet.get(line.product_id,ZERO)+line.base_quantity
    tracked = select(Requirement.product_id).where(Requirement.company_id == user.company_id,Requirement.warehouse_id == warehouse_id,Requirement.reason == 'reorder_or_shortage')
    products = select(master.Product).where(master.Product.company_id == user.company_id)
    if product_id:products = products.where(master.Product.id == product_id)
    else:products = products.where(or_(master.Product.reorder_level > 0,master.Product.auto_replenish,master.Product.id.in_(select(master.ReplenishmentPolicy.product_id).where(master.ReplenishmentPolicy.company_id==user.company_id,master.ReplenishmentPolicy.warehouse_id==warehouse_id)),master.Product.id.in_(list(unmet)),master.Product.id.in_(tracked)))
    from app.procurement.replenishment import FIELDS,evaluate
    from app.procurement.models import ReplenishmentEvaluation
    overrides={row.product_id:row for row in db.scalars(select(master.ReplenishmentPolicy).where(master.ReplenishmentPolicy.company_id==user.company_id,master.ReplenishmentPolicy.warehouse_id==wh.id,master.ReplenishmentPolicy.is_active))}
    evaluated=set(db.scalars(select(ReplenishmentEvaluation.product_id).where(ReplenishmentEvaluation.company_id==user.company_id,ReplenishmentEvaluation.warehouse_id==wh.id,ReplenishmentEvaluation.state!='disabled')))
    for p in db.scalars(products):
        if p.item_type!='stock_goods':continue
        source=overrides.get(p.id) or p;policy={key:getattr(source,key) for key in FIELDS}
        enabled=policy['auto_replenish'] and (source is not p or wh.replenishment_enabled)
        if policy['auto_replenish'] and not enabled and p.id not in evaluated:continue
        free = available(db,user.company_id,p.id,wh.id)
        if (enabled or p.id in evaluated) and not db.info.get('replenishing'):
            evaluate(db,user,p,wh,free,unmet.get(p.id,ZERO))
            if policy['auto_replenish']:continue
        if policy['auto_replenish'] and not enabled:continue
        if p.item_type!='stock_goods':continue
        reorder = max(ZERO,max(p.reorder_level,p.safety_stock)-free) if free < p.reorder_level else ZERO
        need = max(reorder,max(ZERO,unmet.get(p.id,ZERO)-free)) if p.is_active and wh.is_active else ZERO
        # Procurement must order whole base units (or the base UOM precision).
        from decimal import ROUND_UP
        need = need.quantize(D(1).scaleb(-db.get(master.Uom,p.uom_id).decimal_places),rounding=ROUND_UP)
        from app.procurement.requirements import current
        from app.business_events.service import emit
        row=current(db,user,wh.id,p.id)
        if (row is None and need) or (row and (row.quantity!=need or (row.status=='open')!=bool(need))):
            emit(db,user,'inventory.shortage' if need else 'inventory.shortage_resolved','product',p.id,
                {'warehouse_id':wh.id,'product_id':p.id,'quantity':need,'reference':p.code},
                f'stock:{wh.id}:{p.id}:{row.version+1 if row else 1}',inline=True)
    db.flush()


def balances_output(db,user,product_id=None,warehouse_id=None,product_ids=None):
    groups = {}
    for row in stock_rows(db,user.company_id,product_id,warehouse_id,product_ids):
        p = owned(db,master.Product,row.product_id,user); b = owned(db,master.Bin,row.bin_id,user)
        wh = owned(db,master.Warehouse,row.warehouse_id,user)
        key = (row.product_id,row.warehouse_id)
        group = groups.setdefault(key,{'product_id':p.id,'product_code':p.code,'product_name':p.name,'warehouse_id':wh.id,'warehouse_name':wh.name,
            'uom_id':row.uom_id,'uom_code':owned(db,master.Uom,row.uom_id,user).code,'on_hand':ZERO,'reserved':ZERO,'available':ZERO,
            'hold_damage':ZERO,'receiving':ZERO,'picked':ZERO,'in_transit':ZERO,'bins':[]})
        if row.bucket == 'transit': group['in_transit'] += row.quantity
        else: group['on_hand'] += row.quantity
        if row.bucket in ('available','picked'): group['reserved'] += row.quantity if row.bucket == 'picked' else row.reserved
        if row.bucket == 'available' and p.is_active and owned(db,master.Uom,p.uom_id,user).is_active and eligible(db,row.bin_id,user.company_id): group['available'] += row.quantity-row.reserved
        if row.bucket in ('hold','damage','rejected'): group['hold_damage'] += row.quantity
        if row.bucket in ('receiving','accepted'): group['receiving'] += row.quantity
        if row.bucket == 'picked': group['picked'] += row.quantity
        group['bins'].append({'id':row.id,'bin_id':b.id,'bin_code':b.code,'bucket':row.bucket,'quantity':row.quantity,'reserved':row.reserved,'version':row.version})
    return c.encode(list(groups.values()))


def balance_pages(db,user,q='',warehouse_id=None,product_id=None,page=1,size=20):
    """Stock balances one page of products at a time, so the screen stays fast however large the catalogue grows.
    Products are chosen and counted in the database; only the page's stock rows are loaded."""
    from sqlalchemy import func, or_
    ids = select(m.Balance.product_id).where(m.Balance.company_id == user.company_id)
    if warehouse_id: ids = ids.where(m.Balance.warehouse_id == warehouse_id)
    if product_id: ids = ids.where(m.Balance.product_id == product_id)
    products = select(master.Product.id, master.Product.code).where(master.Product.company_id == user.company_id, master.Product.id.in_(ids.distinct()))
    if q.strip():
        term = f"%{q.strip()}%"
        products = products.where(or_(master.Product.code.ilike(term), master.Product.name.ilike(term)))
    total = db.scalar(select(func.count()).select_from(products.subquery()))
    chosen = [r.id for r in db.execute(products.order_by(master.Product.code, master.Product.id).offset((page-1)*size).limit(size))]
    rows = balances_output(db,user,None,warehouse_id,chosen) if chosen else []
    return {'items': rows, 'total': total, 'page': page, 'page_size': size}


def apply_quality_acceptance(db,event,user):
    data=event.payload['data'];op=owned(db,m.Operation,uuid.UUID(event.payload['operation_id']),user)
    if op.kind!='qc':fail(409,'qc_source_required','Acceptance must reference its QC operation.')
    p=product(db,uuid.UUID(data['product_id']),user,active=False);b=location(db,uuid.UUID(data['bin_id']),user)
    for bucket,key in [('accepted','accepted_quantity'),('rejected','rejected_quantity'),('hold','hold_quantity')]:
        qty=D(str(data[key]))
        if qty:shift(db,user,op,p,b,data['source_bucket'],b,bucket,qty)
    return {'operation_id':str(op.id),'operation_reference':op.code,'accepted':data['accepted_quantity'],'sellable_after_putaway':True}
