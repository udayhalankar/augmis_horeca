"""At-least-once dispatch with transactional consumer receipts and bounded retries."""
import uuid
import logging
logger=logging.getLogger(__name__)
from datetime import timedelta
from types import SimpleNamespace
from fastapi import HTTPException
from sqlalchemy import select
from app.db.models import User,Company,utcnow
from app.core.security import fail,password_hasher
from app.core.audit_context import identify
from app.sales import common as c
from . import models as m

SUBSCRIPTIONS={
 'sales_order.confirmed':'inventory.reserve_order',
 'inventory.shortage':'procurement.net_requirement',
 'inventory.shortage_resolved':'procurement.net_requirement',
 'po.approved':'supplier.purchase_order_notice',
 'grn.accepted':'inventory.accept_grn',
 'grn.inspected':'inventory.accept_grn',
 'pick.completed':'warehouse.packing_ready',
 'packing.completed':'logistics.create_delivery',
 'delivery.completed':'finance.delivery_receivable',
 'delivery.partial':'finance.delivery_receivable',
 'receipt.posted':'finance.customer_exposure',
 'order.delivered':'sales.repeat_forecast',
 'rma.accepted':'service.accepted_return',
}
class Blocked(Exception):
    def __init__(self,code,message):self.code,self.message=code,message


def emit(db,user,event_type,aggregate_type,aggregate_id,payload,source_key,inline=False):
    if event_type not in SUBSCRIPTIONS:raise ValueError('Unregistered business event')
    context=db.info.get('audit_context',{})
    body=c.encode(payload);fingerprint=c.digest({'type':event_type,'aggregate_type':aggregate_type,'aggregate':str(aggregate_id),'schema_version':1,'payload':body})
    row=db.scalar(select(m.Event).where(m.Event.company_id==user.company_id,m.Event.source_key==source_key))
    if row:
        if row.fingerprint!=fingerprint:fail(409,'event_source_conflict','This business event source already has different content.')
    else:
        row=m.Event(company_id=user.company_id,event_type=event_type,aggregate_type=aggregate_type,aggregate_id=aggregate_id,
            payload=body,source_key=source_key,fingerprint=fingerprint,actor_id=user.id,request_id=context.get('request_id','business-service'),causation_id=db.info.get('business_event_id'))
        db.add(row);db.flush()
        db.add(m.Delivery(company_id=user.company_id,event_id=row.id,consumer=SUBSCRIPTIONS[event_type]));db.flush()
    delivery=db.scalar(select(m.Delivery).where(m.Delivery.event_id==row.id,m.Delivery.consumer==SUBSCRIPTIONS[event_type]))
    if inline and delivery.status!='processed':
        # Mandatory physical effects fail/roll back with their source command.
        # They are never committed as an unposted stock operation.
        execute(db,row,delivery,user,strict=True)
    return row


def principal(db,company_id):
    email='events-worker+'+str(company_id)+'@system.invalid'
    person=db.scalar(select(User).where(User.company_id==company_id,User.email==email))
    if not person:
        person=User(company_id=company_id,email=email,full_name='Business event worker',password_hash=password_hasher.hash(uuid.uuid4().hex+uuid.uuid4().hex),is_active=False,roles=[])
        db.add(person);db.flush()
    permissions={'sales.all.view','sales.view','sales.write','sales.fulfilment','wms.view','wms.manage','logistics.view','logistics.all.view','finance.view','service.view','service.warehouse','work.view'}
    role=SimpleNamespace(code='business_event_worker',company_id=company_id,permissions=[SimpleNamespace(code=p) for p in permissions])
    return SimpleNamespace(id=person.id,company_id=company_id,company=db.get(Company,company_id),roles=[role],is_active=True,full_name=person.full_name)


def execute(db,event,delivery,user,strict=False):
    if delivery.status=='processed':return delivery.result
    from .handlers import handle
    previous=db.info.get('business_event_id');db.info['business_event_id']=event.id
    now=utcnow();delivery.attempts+=1;delivery.version+=1
    try:
        with db.begin_nested():
            result=handle(db,event,user)
            db.flush()
        delivery.status='processed';delivery.result=c.encode(result or {});delivery.processed_at=now;delivery.last_code='';delivery.last_message=''
    except Exception as error:
        if strict:raise
        if isinstance(error,Blocked):code,message=error.code,error.message;delivery.status='blocked'
        elif isinstance(error,HTTPException):
            detail=error.detail if isinstance(error.detail,dict) else {};code=detail.get('code','business_precondition');message=detail.get('message','Review the source transaction before retrying.')
            delivery.status='blocked' if error.status_code in (403,409,422) else 'retry'
        else:
            logger.warning('Business consumer failed: event=%s consumer=%s error_type=%s',event.id,delivery.consumer,type(error).__name__)
            code='consumer_failed';message='The handoff failed. Review the source and retry; technical errors are not exposed.';delivery.status='retry'
        if delivery.attempts>=8:delivery.status='dead_letter'
        delivery.last_code=code;delivery.last_message=message[:500]
        delivery.next_attempt=now+timedelta(seconds=min(3600,30*2**min(delivery.attempts,7)))
    finally:
        if previous is None:db.info.pop('business_event_id',None)
        else:db.info['business_event_id']=previous
    if not strict:
        from app.work.service import integration_task,resolve_integration_task
        key='business-handoff:'+str(delivery.id)
        if delivery.status=='processed':resolve_integration_task(db,user,key)
        else:integration_task(db,user,key,'Business handoff: '+event.event_type,delivery.last_message)
    db.add(m.Attempt(company_id=event.company_id,delivery_id=delivery.id,status=delivery.status,actor_id=user.id,code=delivery.last_code,message=delivery.last_message))
    db.flush()
    return delivery.result


def dispatch_company(db,company_id,limit=20):
    c.lock(db,SimpleNamespace(company_id=company_id))
    from app.migration.service import opening_in_progress
    if opening_in_progress(db,company_id):return 0
    deliveries=list(db.scalars(select(m.Delivery).where(m.Delivery.company_id==company_id,m.Delivery.status.in_(['pending','retry','blocked']),m.Delivery.next_attempt<=utcnow()).order_by(m.Delivery.created_at,m.Delivery.id).limit(limit).with_for_update(skip_locked=True)))
    if not deliveries:return 0
    actor=principal(db,company_id);identify(db,actor)
    for delivery in deliveries:
        event=db.get(m.Event,delivery.event_id)
        if not event or event.company_id!=company_id:raise RuntimeError('Event tenant mismatch')
        execute(db,event,delivery,actor)
    db.commit();return len(deliveries)


def sweep():
    from app.db.session import SessionLocal
    with SessionLocal() as db:companies=list(db.scalars(select(Company.id).where(Company.is_active)))
    total=0
    for company in companies:
        try:
            with SessionLocal() as db:total+=dispatch_company(db,company)
        except Exception as error:
            logger.warning('Business-event company dispatch failed: company=%s error_type=%s',company,type(error).__name__)
    return total


def retry(db,delivery,user,request_id):
    if delivery.status not in ('blocked','retry','dead_letter'):fail(409,'event_retry_state','Only a blocked or failed handoff can be retried.')
    delivery.status='pending';delivery.next_attempt=utcnow();delivery.last_code='';delivery.last_message='';delivery.attempts=0;delivery.version+=1
    db.add(m.Attempt(company_id=user.company_id,delivery_id=delivery.id,status='retry_requested',actor_id=user.id,message='Manual retry requested.'))
    from app.masters.service import audit
    audit(db,user,request_id,'business_event.retry_requested','business_event_deliveries',delivery.id)
