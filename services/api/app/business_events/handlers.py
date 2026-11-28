"""Allowlisted consumers call owning-module services, never write foreign tables."""
import uuid
from sqlalchemy import select
from app.masters.service import company_record
from app.sales import common as c
from . import models as m
from .service import Blocked

def own(db,model,ident,user):return company_record(db,model,uuid.UUID(str(ident)),user.company_id)

def handle(db,event,user):
    kind=event.event_type;data=event.payload
    if event.schema_version!=1:raise Blocked('event_schema','This event schema requires an upgraded consumer.')
    if kind in ('inventory.shortage','inventory.shortage_resolved'):
        from app.procurement.requirements import reconcile_stock
        return reconcile_stock(db,user,uuid.UUID(data['warehouse_id']),uuid.UUID(data['product_id']),data['quantity'])
    if kind in ('grn.accepted','grn.inspected'):
        from app.wms.service import apply_quality_acceptance
        return apply_quality_acceptance(db,event,user)
    if kind=='sales_order.confirmed':
        from app.sales import models as sales,documents,schemas as ss
        from app.masters.models import Warehouse
        from app.wms import service as w,schemas as ws,models as wm
        order=own(db,sales.SalesOrder,event.aggregate_id,user)
        if order.status in ('cancelled','closed','delivered','dispatched','packed','picking','allocated'):return {'state':'already_progressed','order_id':str(order.id)}
        policy=db.get(m.Policy,user.company_id)
        if policy and not policy.reserve_on_confirmation:return {'state':'automatic_reservation_disabled'}
        if order.status=='confirmed':
            if order.credit_status=='hold':raise Blocked('credit_hold','Clear the order credit hold through Sales/Finance before inventory can reserve it.')
            documents.release_credit(db,order,ss.VersionCommand(command_id=event.id,version=order.version,note='Business-event credit recheck'),user)
        if order.status!='credit_approved':raise Blocked('credit_approval_required','Release the order credit check before reservation.')
        warehouses=list(db.scalars(select(Warehouse).where(Warehouse.company_id==user.company_id,Warehouse.is_active)))
        warehouse=next((r for r in warehouses if policy and r.id==policy.warehouse_id),None) if policy and policy.warehouse_id else warehouses[0] if len(warehouses)==1 else None
        storefront_sites=(order.fulfilment or {}).get('warehouse_ids',[])
        if len(storefront_sites)==1:warehouse=next((r for r in warehouses if str(r.id)==storefront_sites[0]),None)
        if not warehouse:raise Blocked('warehouse_required','Configure the default reservation warehouse, or complete the reservation manually.')
        active=list(db.scalars(select(wm.Reservation).where(wm.Reservation.company_id==user.company_id,wm.Reservation.order_id==order.id,wm.Reservation.status.in_(['reserved','picked']))))
        if active:return {'state':'manual_or_partial_reservation_preserved','order_id':str(order.id)}
        result=w.reserve(db,order,ws.Reserve(command_id=event.id,version=order.version,warehouse_id=warehouse.id,note='Automatic reservation from confirmed Sales Order'),user)
        return {'order_id':str(order.id),'order_reference':order.code,'status':result['status'],'warehouse_id':str(warehouse.id),'warehouse':warehouse.name}
    if kind=='po.approved':
        from app.procurement.models import Document
        from app.work.service import supplier_purchase_order_notice
        po=own(db,Document,event.aggregate_id,user)
        if po.kind!='po' or po.status in ('draft','pending_approval','cancelled','rejected','supplier_rejected'):return {'state':'purchase_order_no_longer_approved'}
        return supplier_purchase_order_notice(db,user,po,event.id)
    if kind=='pick.completed':
        from app.wms.service import fully_picked
        from app.sales.models import SalesOrder
        order=own(db,SalesOrder,data['order_id'],user);fully_picked(db,order,user)
        return {'order_id':str(order.id),'packing_enabled':True}
    if kind=='packing.completed':
        from app.sales.models import SalesOrder
        from app.logistics import models as lm,schemas as ls,service as logistics
        policy=db.get(m.Policy,user.company_id)
        if policy and not policy.delivery_on_packing:return {'state':'automatic_delivery_disabled'}
        order=own(db,SalesOrder,event.aggregate_id,user)
        existing=db.scalar(select(lm.Delivery).where(lm.Delivery.company_id==user.company_id,lm.Delivery.order_id==order.id))
        if existing:return {'state':'existing_delivery_preserved','delivery_id':str(existing.id),'delivery_reference':existing.code,'status':existing.status}
        if order.snapshot['delivery']['method']!='delivery':return {'state':'customer_pickup_no_delivery_required'}
        if order.status!='packed':return {'state':'order_no_longer_packed'}
        requested=order.snapshot['delivery'].get('requested_date');today=c.today(db,user)
        from datetime import date
        planned=max(today,date.fromisoformat(requested)) if requested else today
        result=logistics.create_delivery(db,ls.CreateDelivery(command_id=event.id,order_id=order.id,planned_date=planned,note='Created from completed packing; assign a run and verify collection terms.'),user,require_collection_review=True)
        return {'delivery_id':result['id'],'delivery_reference':result['code'],'status':result['status'],'collection_terms_review_required':True}
    if kind in ('delivery.completed','delivery.partial'):
        from app.finance import integration,posting,models as fm
        control=posting.control(db,user,False)
        if not control:raise Blocked('finance_activation_required','Activate and reconcile Finance before generating an AR event for delivered goods.')
        from app.logistics.models import Attempt
        attempt=own(db,Attempt,data['pod_id'],user)
        if attempt.delivery_id!=event.aggregate_id:raise Blocked('pod_source_mismatch','The POD does not belong to this delivery.')
        if attempt.created_at<control.started_at:return {'state':'historical_delivery_requires_opening_reconciliation'}
        integration.sync(db,user)
        invoice=db.scalar(select(fm.Document).where(fm.Document.company_id==user.company_id,fm.Document.source_key=='pod:'+str(attempt.id)))
        if not invoice:raise Blocked('ar_source_pending','The POD has no invoiceable quantity or its source needs Finance review.')
        return {'invoice_id':str(invoice.id),'invoice_reference':invoice.code,'amount':str(invoice.amount),'status':invoice.status,'source_key':invoice.source_key}
    if kind=='receipt.posted':
        from app.finance.models import Document
        from app.finance.reports import customer_position
        row=own(db,Document,event.aggregate_id,user)
        if row.kind!='receipt' or row.status!='posted':raise Blocked('posted_receipt_required','A posted canonical customer receipt is required.')
        return c.encode({'receipt_id':row.id,'receipt_reference':row.code,'customer_id':row.customer_id,'position':customer_position(db,user,row.customer_id),'basis':'Canonical Finance ledger; no parallel balance transaction.'})
    if kind=='order.delivered':
        from app.sales.models import SalesOrder
        from app.sales.repeat import on_delivery
        return on_delivery(db,own(db,SalesOrder,event.aggregate_id,user),user)
    if kind=='rma.accepted':
        from app.customer_service.service import accepted_return_handoff
        return accepted_return_handoff(db,event,user)
    raise Blocked('consumer_missing','This event has no registered consumer.')
