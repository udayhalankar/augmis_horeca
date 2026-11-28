"""Storefront promises project canonical usable stock; they never post stock."""
import uuid
from decimal import Decimal as D,ROUND_DOWN
from sqlalchemy import select
from app.core.security import fail
from app.db.models import utcnow
from app.masters import models as master
from app.sales import common as c,models as sales
from app.wms import models as stock,service as w
from .models import Store

def settings(db,company):
    row=db.get(Store,company)
    return {'out_of_stock':'show_unavailable','warehouse_ids':[],'disclose_quantity':False,'fulfilment_policy':'wait_complete',**(row.fulfilment if row else {})}

def sites(db,company):
    cfg=settings(db,company);allowed=set(cfg['warehouse_ids'])
    rows=list(db.scalars(select(master.Warehouse).where(master.Warehouse.company_id==company,master.Warehouse.is_active).order_by(master.Warehouse.code,master.Warehouse.id)))
    return [r for r in rows if not allowed or str(r.id) in allowed]

class Supply:
    """One request-local stock/commitment snapshot, with no secondary ledger."""
    def __init__(self,db,company):
        self.hierarchy={model:list(db.scalars(select(model).where(model.company_id==company))) for model in (master.Warehouse,master.Zone,master.Rack,master.Bin)}
        self.config=settings(db,company)
        self.sites=[r for r in self.hierarchy[master.Warehouse] if r.is_active and (not self.config['warehouse_ids'] or str(r.id) in self.config['warehouse_ids'])]
        self.sites.sort(key=lambda r:(r.code,r.id))
        self.uoms={r.id:r for r in db.scalars(select(master.Uom).where(master.Uom.company_id==company))}
        eligible={r.id for r in self.hierarchy[master.Bin] if w.eligible(db,r.id,company)}
        self.physical={};self.claims={};self.known=set()
        for row in db.scalars(select(stock.Balance).where(stock.Balance.company_id==company)):
            self.known.add(row.product_id)
            if row.bucket=='available' and row.bin_id in eligible:
                key=(row.product_id,row.warehouse_id);self.physical[key]=self.physical.get(key,D(0))+row.quantity-row.reserved
        held={}
        for row in db.scalars(select(stock.Reservation).where(stock.Reservation.company_id==company,stock.Reservation.status.in_(['reserved','picked','dispatched']))):held[row.order_line_id]=held.get(row.order_line_id,D(0))+row.quantity
        for line,order in db.execute(select(sales.OrderLine,sales.SalesOrder).join(sales.SalesOrder,sales.SalesOrder.id==sales.OrderLine.order_id).where(sales.OrderLine.company_id==company,sales.SalesOrder.status.in_(['confirmed','credit_approved']))):
            cfg=order.fulfilment or {};locations=cfg.get('warehouse_ids',[])
            if cfg.get('policy')!='wait_complete':continue
            for warehouse in self.hierarchy[master.Warehouse]:
                if locations and str(warehouse.id) not in locations:continue
                key=(line.product_id,warehouse.id);self.claims[key]=self.claims.get(key,D(0))+max(D(0),line.base_quantity-held.get(line.id,D(0)))
    def free(self,product_id,warehouse_id):
        key=(product_id,warehouse_id)
        return max(D(0),self.physical.get(key,D(0))-self.claims.get(key,D(0)))

def free_to_promise(db,product,warehouse_id,supply=None):
    return (supply or Supply(db,product.company_id)).free(product.id,warehouse_id)

def availability(db,product,public=False,warehouse_id=None,supply=None):
    supply=supply or Supply(db,product.company_id)
    cfg=supply.config;override=product.commerce_policy or {}
    policy=override.get('out_of_stock','inherit')
    if policy=='inherit':policy=cfg['out_of_stock']
    eligible=[warehouse_id] if warehouse_id else [r.id for r in supply.sites]
    # Wait-complete promises are fulfilled by one site, never an invented sum of
    # partial stock in different warehouses. Whole-basket planning checks one site.
    qty=max((free_to_promise(db,product,ident,supply) for ident in eligible),default=D(0))
    places=supply.uoms[product.sales_uom_id].decimal_places
    qty=(qty/product.sales_conversion_factor).quantize(D(1).scaleb(-places),rounding=ROUND_DOWN)
    known=product.id in supply.known
    return {'status':'in_stock' if qty>0 else 'out_of_stock' if known else 'unverified','label':'In stock' if qty>0 else 'Available to backorder' if policy=='allow_backorder' else 'Currently unavailable',
        'available_quantity':str(qty) if not public or cfg['disclose_quantity'] else None,'policy':policy,'can_order':qty>0 or policy=='allow_backorder','estimated_lead_days':override.get('backorder_lead_days'),'lead_time_basis':'Estimate only; dispatch date is unconfirmed.','fulfilment_policy':'wait_complete','availability_basis':'Usable unreserved stock less confirmed waiting storefront commitments at a single eligible site.'}

def plan(db,company,lines):
    from .service import published
    supply=Supply(db,company)
    products=[(line,published(db,company,uuid.UUID(str(line['product_id'])))) for line in lines]
    warehouses=supply.sites
    complete=next((wh for wh in warehouses if all(free_to_promise(db,p,wh.id,supply)>=D(str(line['quantity']))*p.sales_conversion_factor for line,p in products)),None)
    selected=complete or (warehouses[0] if warehouses else None)
    rows=[]
    for line,product in products:
        state=availability(db,product,warehouse_id=selected.id if selected else None,supply=supply)
        requested=D(str(line['quantity']));available=D(state['available_quantity']);short=max(D(0),requested-available)
        if short and state['policy']!='allow_backorder':fail(409,'store_stock_unavailable','An item is unavailable for the complete order at an eligible warehouse. Update the cart or contact your account team.')
        rows.append({'product_id':str(product.id),'product':product.name,'uom':db.get(master.Uom,product.sales_uom_id).code,'requested':str(requested),'unavailable_quantity':str(short),'policy':state['policy'],'estimated_lead_days':state['estimated_lead_days'],'expected_dispatch_date':None})
    return {'lines':rows,'requires_acknowledgement':any(D(r['unavailable_quantity'])>0 for r in rows),'policy':'wait_complete','warehouse_ids':[str(selected.id)] if selected else [],
        'notice':'The whole order waits until stock and credit are released at one eligible warehouse. Lead times are estimates; an unknown date is not a delivery promise. Credit exposure covers the full order. No online payment is taken here.'}

def progress(db,order):
    lines=list(db.scalars(select(sales.OrderLine).where(sales.OrderLine.company_id==order.company_id,sales.OrderLine.order_id==order.id)))
    reservations=list(db.scalars(select(stock.Reservation).where(stock.Reservation.company_id==order.company_id,stock.Reservation.order_id==order.id,stock.Reservation.status!='released')))
    return {**(order.fulfilment or {}),'as_of':utcnow().isoformat(),'lines':[{'product':db.get(master.Product,line.product_id).name,'uom':db.get(master.Uom,line.base_uom_id).code,'ordered':str(line.base_quantity),'allocated':str(sum((r.quantity for r in reservations if r.order_line_id==line.id),D(0))),'waiting':str(max(D(0),line.base_quantity-sum((r.quantity for r in reservations if r.order_line_id==line.id),D(0)))),'expected_dispatch_date':(order.fulfilment or {}).get('expected_dispatch_date'),'estimated_lead_days':next((r.get('estimated_lead_days') for r in (order.fulfilment or {}).get('lines',[]) if r['product_id']==str(line.product_id)),None)} for line in lines]}

def waiting_orders(db,user,warehouse_id):
    for row in db.scalars(select(sales.SalesOrder).where(sales.SalesOrder.company_id==user.company_id,sales.SalesOrder.status=='credit_approved').order_by(sales.SalesOrder.confirmed_at,sales.SalesOrder.id)):
        cfg=row.fulfilment or {}
        if cfg.get('policy')!='wait_complete':continue
        sites=cfg.get('warehouse_ids',[])
        if sites and str(warehouse_id) not in sites:continue
        lines=list(db.scalars(select(sales.OrderLine).where(sales.OrderLine.order_id==row.id)))
        if all(w.available(db,user.company_id,line.product_id,warehouse_id)>=line.base_quantity for line in lines):yield row
