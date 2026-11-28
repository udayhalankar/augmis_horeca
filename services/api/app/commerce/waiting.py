"""Backorder communication and explicit FIFO allocation through canonical WMS."""
import uuid
from sqlalchemy import select
from app.db.models import User
from app.sales import common as c,models as sales
from app.work.service import notice,integration_task,resolve_integration_task
from app.wms import service as w,schemas as ws
from app.core.security import fail
from . import models as m,fulfilment as f

def notify_change(db,order,action):
    for link in db.scalars(select(m.CustomerAccess).where(m.CustomerAccess.company_id==order.company_id,m.CustomerAccess.customer_id==order.customer_id,m.CustomerAccess.is_active)):
        user=db.get(User,link.user_id)
        notice(db,order.company_id,user,f'commerce-order:{order.id}:{order.version}:{action}',order.code+' · '+action.replace('_',' '),
            'Your order fulfilment status changed. Open My Orders for current quantities and scheduling; an unconfirmed date is not a delivery promise.',
            '/shop',permission='commerce.customer',external=True)
    owner=db.get(User,order.executive_id)
    notice(db,order.company_id,owner,f'commerce-order:{order.id}:{order.version}:{action}',order.code+' · '+action.replace('_',' '),'Review the customer order and its stock/credit commitments.','/sales',permission='sales.view')

def queue(db,user,warehouse_id):
    items=[]
    for order in db.scalars(select(sales.SalesOrder).where(sales.SalesOrder.company_id==user.company_id,sales.SalesOrder.status.in_(['confirmed','credit_approved'])).order_by(sales.SalesOrder.confirmed_at,sales.SalesOrder.id)):
        cfg=order.fulfilment or {};sites=cfg.get('warehouse_ids',[])
        if cfg.get('policy')!='wait_complete' or sites and str(warehouse_id) not in sites:continue
        items.append({'id':str(order.id),'reference':order.code,'version':order.version,'status':order.status,'credit_status':order.credit_status,'can_schedule':c.permitted(user,'sales.write') and (c.all_access(user) or order.executive_id==user.id),'confirmed_at':order.confirmed_at,'fulfilment':f.progress(db,order)})
    return c.encode({'items':items,'priority':'FIFO by confirmation time, then stable order ID. Credit-held orders cannot allocate.'})

def allocate(db,user,warehouse_id,command_id):
    from fastapi import HTTPException
    results=[]
    for order in list(f.waiting_orders(db,user,warehouse_id)):
        try:
            with db.begin_nested():
                w.reserve(db,order,ws.Reserve(command_id=uuid.uuid5(command_id,str(order.id)),version=order.version,warehouse_id=warehouse_id,note='Controlled FIFO allocation to waiting storefront order'),user)
                notify_change(db,order,'allocated');resolve_integration_task(db,user,'backorder:'+str(order.id))
            results.append({'reference':order.code,'status':'allocated'})
        except HTTPException as error:
            results.append({'reference':order.code,'status':'blocked','reason':error.detail})
    return {'items':results,'priority':'FIFO among orders with complete usable stock and valid credit.'}
