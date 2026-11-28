"""Storage capacity is measured independently of stock availability."""
from decimal import Decimal as D
from sqlalchemy import select
from app.core.security import fail
from app.db.models import utcnow
from app.masters import models as master
from app.sales import common as c
from app.wms import models as stock,service as w
from .models import CapacityReservation
ZERO=D(0)

def reservations(db,user,bin_id):
    return list(db.scalars(select(CapacityReservation).where(CapacityReservation.company_id==user.company_id,CapacityReservation.bin_id==bin_id,CapacityReservation.status=='reserved',CapacityReservation.expires_at>utcnow())))

def storage_snapshot(db,user):
    models=(master.Warehouse,master.Zone,master.Rack,master.Bin,master.Product,stock.Balance,CapacityReservation)
    return {model:{r.id:r for r in db.scalars(select(model).where(model.company_id==user.company_id))} for model in models}

def occupancy(db,user,location,extra_product=None,extra_quantity=ZERO,consume=ZERO,snapshot=None):
    config=location.storage or {};basis=config.get('capacity_basis','unknown');capacity=D(str(config['capacity'])) if config.get('capacity') is not None else None
    rows=[r for r in snapshot[stock.Balance].values() if r.bin_id==location.id and r.bucket!='transit' and r.quantity>0] if snapshot is not None else list(db.scalars(select(stock.Balance).where(stock.Balance.company_id==user.company_id,stock.Balance.bin_id==location.id,stock.Balance.bucket!='transit',stock.Balance.quantity>0)))
    pending_rows=[r for r in snapshot[CapacityReservation].values() if r.bin_id==location.id and r.status=='reserved' and r.expires_at>utcnow()] if snapshot is not None else reservations(db,user,location.id)
    products=snapshot[master.Product] if snapshot is not None else {p.id:p for p in db.scalars(select(master.Product).where(master.Product.company_id==user.company_id,master.Product.id.in_([r.product_id for r in rows]+([extra_product.id] if extra_product else [])+[r.product_id for r in pending_rows])))}
    physical={};pending={}
    for row in rows:physical[row.product_id]=physical.get(row.product_id,ZERO)+row.quantity
    for row in pending_rows:pending[row.product_id]=pending.get(row.product_id,ZERO)+row.quantity-row.consumed
    if extra_product:
        physical[extra_product.id]=physical.get(extra_product.id,ZERO)+extra_quantity
        pending[extra_product.id]=max(ZERO,pending.get(extra_product.id,ZERO)-consume)
    known=basis!='unknown' and capacity is not None
    def measure(quantities):
        nonlocal known
        value=ZERO
        for ident,quantity in quantities.items():
            factor=(products[ident].storage_profile or {}).get(basis)
            if quantity and (factor is None or D(str(factor))<=0):known=False
            elif factor is not None:value+=quantity*D(str(factor))
        return value
    used=measure(physical);reserved=measure(pending)
    usable=location.is_active and not config.get('blocked') and location.area_type not in ('hold','damage','returns')
    if location.zone_id:
        zone=snapshot[master.Zone][location.zone_id] if snapshot is not None else db.get(master.Zone,location.zone_id);usable=usable and zone.is_active
    if location.rack_id:usable=usable and (snapshot[master.Rack][location.rack_id] if snapshot is not None else db.get(master.Rack,location.rack_id)).is_active
    usable=usable and (snapshot[master.Warehouse][location.warehouse_id] if snapshot is not None else db.get(master.Warehouse,location.warehouse_id)).is_active
    status='blocked' if not usable else 'capacity_unknown' if not known else 'full' if used+reserved>=capacity else 'vacant' if not any(physical.values()) and not any(pending.values()) else 'partially_occupied'
    return {'status':status,'usable':bool(usable),'basis':basis,'capacity':capacity,'used':used if known else None,'reserved_inbound':reserved if known else None,'remaining':max(ZERO,capacity-used-reserved) if known else None,'overflow':max(ZERO,used+reserved-capacity) if known else None,'products':set(k for k,v in physical.items() if v>0)|set(k for k,v in pending.items() if v>0),'physical_quantities':physical,'inbound_quantities':pending,'known':known}

def guard(db,user,op,product,location,quantity):
    if quantity<=0:return
    initial=location.storage or {}
    if initial.get('capacity_basis','unknown')=='unknown' and initial.get('mixed_sku',True) and not initial.get('segregation') and not initial.get('blocked'):return
    # Existing company-level WMS serialization is retained; the bin lock also
    # serializes capacity reservations with incoming stock commands.
    db.scalar(select(master.Bin).where(master.Bin.id==location.id,master.Bin.company_id==user.company_id).with_for_update())
    config=location.storage or {};matching=[];consume=ZERO
    source=str(op.data.get('purchase_order_id') or (op.id if getattr(op,'kind','')=='stock-transfer' else ''))
    for row in reservations(db,user,location.id):
        if row.product_id==product.id and str(row.source_id)==source and row.source_kind in ('purchase_order','stock_transfer'):
            taken=min(quantity-consume,row.quantity-row.consumed)
            if taken>0:matching.append((row,taken));consume+=taken
    state=occupancy(db,user,location,product,quantity,consume)
    if config.get('blocked'):fail(409,'storage_blocked','This storage location is blocked. Select an authorized alternative.')
    if not config.get('mixed_sku',True) and len(state['products'])>1:fail(409,'storage_mixed_sku','This location allows one SKU, including reserved inbound capacity.')
    if config.get('segregation') and (product.storage_profile or {}).get('segregation')!=config['segregation']:fail(409,'storage_segregation','The product does not match this location segregation rule.')
    if config.get('capacity_basis','unknown')!='unknown':
        if not state['known']:fail(409,'storage_measure_missing','Configure the product packing measure for this location capacity basis.')
        if state['overflow']>0:fail(409,'storage_capacity_exceeded','Capacity including inbound reservations would be exceeded. Review the configured overflow location.')
    for row,taken in matching:
        row.consumed+=taken;row.version+=1
        if row.consumed==row.quantity:row.status='consumed'

def location_rows(db,user,warehouse_id=None):
    stmt=select(master.Bin).where(master.Bin.company_id==user.company_id)
    if warehouse_id:stmt=stmt.where(master.Bin.warehouse_id==warehouse_id)
    result=[];snapshot=storage_snapshot(db,user)
    for location in db.scalars(stmt.order_by(master.Bin.code)):
        state=occupancy(db,user,location,snapshot=snapshot);state.pop('products');state.pop('physical_quantities');state.pop('inbound_quantities');state.pop('known')
        result.append({'id':location.id,'code':location.code,'name':location.name,'warehouse_id':location.warehouse_id,'zone_id':location.zone_id,'rack_id':location.rack_id,'warehouse':snapshot[master.Warehouse][location.warehouse_id].name,'zone':snapshot[master.Zone][location.zone_id].name if location.zone_id else 'Unassigned','rack':snapshot[master.Rack][location.rack_id].name if location.rack_id else 'Unassigned','area_type':location.area_type,'layout':location.storage or {},**state})
    return result

def detail(db,user,ident):
    location=w.owned(db,master.Bin,ident,user)
    stocks=[r for r in w.balances_output(db,user,warehouse_id=location.warehouse_id) if any(str(b['bin_id'])==str(ident) for b in r['bins'])]
    for item in stocks:
        item['bins']=[b for b in item['bins'] if str(b['bin_id'])==str(ident)]
        sku=w.owned(db,master.Product,item['product_id'],user);item['variant']=sku.variant_description
        stock_eligible=sku.is_active and db.get(master.Uom,sku.uom_id).is_active
        rows=item['bins']
        for key in ('on_hand','reserved','available','hold_damage','receiving','picked','in_transit'):item[key]=ZERO
        for r in rows:
            qty=D(str(r['quantity']));reserved=D(str(r['reserved']));bucket=r['bucket']
            item['in_transit' if bucket=='transit' else 'on_hand']+=qty
            if bucket=='picked':item['reserved']+=qty;item['picked']+=qty
            if bucket=='available':
                item['reserved']+=reserved
                if stock_eligible and w.eligible(db,location.id,user.company_id):item['available']+=qty-reserved
            if bucket in ('hold','damage','rejected'):item['hold_damage']+=qty
            if bucket in ('receiving','accepted'):item['receiving']+=qty
    ledger=list(db.scalars(select(stock.Ledger).where(stock.Ledger.company_id==user.company_id,stock.Ledger.bin_id==ident).order_by(stock.Ledger.entry_number.desc()).limit(100)))
    hierarchy={key:(db.get(model,value).name if value else '') for key,model,value in [('warehouse',master.Warehouse,location.warehouse_id),('zone',master.Zone,location.zone_id),('rack',master.Rack,location.rack_id)]}
    from app.work import models as work,service as tasks
    open_tasks=[{'id':r.id,'title':r.title,'due_at':r.due_at,'status':r.status} for r in db.scalars(select(work.Task).where(work.Task.company_id==user.company_id,work.Task.status.in_(tasks.ACTIVE))) if tasks.visible(r,user,db) and (str(ident) in str(r.facts) if hasattr(r,'facts') else location.code in r.title)]
    from app.wms.routes import catalog as wms_catalog
    actions=[{'key':a['key'],'title':a['title'],'path':'/wms?action='+a['key']+'&bin='+str(ident)} for a in wms_catalog(user) if a['scope']=='new' and a['can_manage'] and a['key'] in ('putaway','bin-transfer','stock-transfer','cycle-count','adjustment')]
    return {'actions':actions,'location':next(r for r in location_rows(db,user,location.warehouse_id) if r['id']==ident),'hierarchy':hierarchy,'stock':stocks,'ledger':[{**{key:getattr(r,key) for key in ('id','created_at','document_reference','product_id','bucket','quantity_in','quantity_out','reserved_delta')},'product':w.owned(db,master.Product,r.product_id,user).name,'uom':w.owned(db,master.Uom,r.uom_id,user).code} for r in ledger],'ledger_limit':100,'tasks':open_tasks,'reservations':[{'id':r.id,'product':w.owned(db,master.Product,r.product_id,user).name,'product_id':r.product_id,'quantity':r.quantity,'consumed':r.consumed,'source_kind':r.source_kind,'source_id':r.source_id,'expires_at':r.expires_at,'version':r.version} for r in reservations(db,user,ident)],'lot_tracking':'Not implemented; no batch or expiry values are invented.'}
