import uuid
from typing import Literal
from fastapi import APIRouter,Depends,Query,Request
from pydantic import BaseModel,ConfigDict,Field
from sqlalchemy import select,func
from app.api.dependencies import require_permission
from app.core.security import fail
from app.core.config import get_settings
from app.db.session import get_db
from app.documents.sources import external
from app.masters.service import company_record,check_version,audit
from app.masters.models import Warehouse
from app.services.access import permission_codes
from app.sales import common as c
from . import models as m,service as v
router=APIRouter(prefix='/api/v1/events',tags=['Business events'])
def access(user):
    if external(user):fail(403,'internal_events_only','Business-event operations are for internal authorized staff.')
    return user
class PolicyInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    warehouse_id:uuid.UUID|None=None
    reserve_on_confirmation:bool=True
    delivery_on_packing:bool=True
    version:int=Field(ge=1)
class RetryInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=1)

def policy_info(row):return c.encode({'warehouse_id':row.warehouse_id if row else None,'reserve_on_confirmation':row.reserve_on_confirmation if row else True,'delivery_on_packing':row.delivery_on_packing if row else True,'version':row.version if row else 1})
@router.get('/catalog')
def catalog(user=Depends(require_permission('events.view')),db=Depends(get_db)):
    access(user);return {'events':v.SUBSCRIPTIONS,'can_manage':'events.manage' in permission_codes(user),'scheduler_enabled':get_settings().business_events_scheduler_enabled,'policy':policy_info(db.get(m.Policy,user.company_id))}
@router.put('/policy')
def policy(data:PolicyInput,request:Request,user=Depends(require_permission('events.manage')),db=Depends(get_db)):
    access(user);c.lock(db,user);row=db.get(m.Policy,user.company_id)
    if row:check_version(row,data.version)
    elif data.version!=1:fail(409,'edit_conflict','Reload the automation policy.')
    if data.warehouse_id:
        warehouse=company_record(db,Warehouse,data.warehouse_id,user.company_id)
        if not warehouse.is_active:fail(422,'inactive_warehouse','Select an active warehouse.')
    before=policy_info(row)
    if not row:row=m.Policy(company_id=user.company_id,version=1);db.add(row)
    row.warehouse_id=data.warehouse_id;row.reserve_on_confirmation=data.reserve_on_confirmation;row.delivery_on_packing=data.delivery_on_packing;row.version+=1
    audit(db,user,request.state.request_id,'business_events.policy_updated','business_event_policies',user.company_id,before,policy_info(row));db.commit();return policy_info(row)
@router.get('/dashboard')
def dashboard(user=Depends(require_permission('events.view')),db=Depends(get_db)):
    access(user);counts=dict(db.execute(select(m.Delivery.status,func.count()).where(m.Delivery.company_id==user.company_id).group_by(m.Delivery.status)).all())
    latest=db.scalar(select(func.max(m.Attempt.created_at)).where(m.Attempt.company_id==user.company_id))
    return c.encode({'counts':counts,'latest_attempt_at':latest})

def output(db,delivery,event,detail=False):
    result=c.encode({'id':delivery.id,'event_id':event.id,'event_type':event.event_type,'consumer':delivery.consumer,'reference':event.payload.get('reference',''),'aggregate_type':event.aggregate_type,'status':delivery.status,'attempts':delivery.attempts,'version':delivery.version,'created_at':event.created_at,'next_attempt':delivery.next_attempt,'processed_at':delivery.processed_at,'last_code':delivery.last_code,'last_message':delivery.last_message})
    if detail:
        result.update(c.encode({'payload':event.payload,'result':delivery.result,'aggregate_id':event.aggregate_id,'request_id':event.request_id,'source_key':event.source_key,'causation_id':event.causation_id,'actor_id':event.actor_id,'history':[{'status':r.status,'code':r.code,'message':r.message,'at':r.created_at} for r in db.scalars(select(m.Attempt).where(m.Attempt.company_id==event.company_id,m.Attempt.delivery_id==delivery.id).order_by(m.Attempt.created_at,m.Attempt.id))]}))
    if detail and event.event_type=='po.approved':
        from app.work.models import SupplierNotice
        notice=db.scalar(select(SupplierNotice).where(SupplierNotice.company_id==event.company_id,SupplierNotice.purchase_order_id==event.aggregate_id,SupplierNotice.event_key=='po-approved:'+str(event.aggregate_id)+':'+str(event.id)))
        if notice:result['result']={**result['result'],'supplier_email':{'status':notice.status,'attempts':notice.attempts,'last_error':notice.last_error,'submitted_at':c.encode(notice.submitted_at)}}
    return result
@router.get('/items')
def items(status:Literal['','pending','processing','blocked','retry','processed','dead_letter']='',event_type:str=Query(default='',max_length=80),page:int=Query(default=1,ge=1),user=Depends(require_permission('events.view')),db=Depends(get_db)):
    access(user);query=select(m.Delivery,m.Event).join(m.Event,m.Event.id==m.Delivery.event_id).where(m.Delivery.company_id==user.company_id,m.Event.company_id==user.company_id)
    if status:query=query.where(m.Delivery.status==status)
    if event_type:query=query.where(m.Event.event_type==event_type)
    total=db.scalar(select(func.count()).select_from(query.subquery()))
    return {'items':[output(db,d,e) for d,e in db.execute(query.order_by(m.Event.created_at.desc(),m.Delivery.id).offset((page-1)*25).limit(25))],'total':total,'page':page,'page_size':25}
@router.get('/items/{ident}')
def detail(ident:uuid.UUID,user=Depends(require_permission('events.view')),db=Depends(get_db)):
    access(user);row=company_record(db,m.Delivery,ident,user.company_id);event=company_record(db,m.Event,row.event_id,user.company_id);return output(db,row,event,True)
@router.post('/items/{ident}/retry')
def retry(ident:uuid.UUID,data:RetryInput,request:Request,user=Depends(require_permission('events.manage')),db=Depends(get_db)):
    access(user);c.lock(db,user);row=company_record(db,m.Delivery,ident,user.company_id,lock=True);check_version(row,data.version)
    v.retry(db,row,user,request.state.request_id);db.commit();return {'queued':True}
