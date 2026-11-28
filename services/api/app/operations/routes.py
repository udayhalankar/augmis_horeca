import uuid
from datetime import date,datetime
from decimal import Decimal
from fastapi import APIRouter,Depends,Query,Request,Response
from pydantic import Field,AwareDatetime,model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.db.session import get_db
from app.db.models import utcnow
from app.core.security import fail
from app.masters import models as master
from app.masters.schemas import Input
from app.masters.service import check_version
from app.sales import common as c
from app.procurement import common as procurement,models as buy
from app.wms import service as w
from . import progress,dashboards,daily,storage
from .models import CapacityReservation,Policy
router=APIRouter(prefix='/api/v1/operations',tags=['Process progress and operational control'])
read=require_permission('operations.view')
class Filters(Input):
    starts_on:date|None=None
    ends_on:date|None=None
    territory_id:uuid.UUID|None=None
    executive_id:uuid.UUID|None=None
    customer_id:uuid.UUID|None=None
    supplier_id:uuid.UUID|None=None
    product_id:uuid.UUID|None=None
    warehouse_id:uuid.UUID|None=None
    role_id:uuid.UUID|None=None
    @model_validator(mode='after')
    def period(self):
        if self.starts_on and self.ends_on and self.starts_on>self.ends_on:raise ValueError('Start date must be on or before the end date.')
        return self

def filtered(rows,query,db=None,user=None):
    from zoneinfo import ZoneInfo
    from app.admin.models import CompanySettings
    zone=ZoneInfo(db.get(CompanySettings,user.company_id).timezone) if db is not None else ZoneInfo('UTC')
    result=[]
    for row in rows:
        if query.starts_on and row['created_at'].astimezone(zone).date()<query.starts_on:continue
        if query.ends_on and row['created_at'].astimezone(zone).date()>query.ends_on:continue
        if any(getattr(query,k) and str(row.get('owner_id' if k=='executive_id' else k,''))!=str(getattr(query,k)) for k in ('territory_id','executive_id','customer_id','supplier_id','warehouse_id')):continue
        result.append(row)
    return result

@router.get('/catalog')
def catalog(user=Depends(read)):
    return {'dashboards':dashboards.catalog(user),'progress':[k for k in ('sales','purchasing') if progress.allowed(user,k)],'storage':c.permitted(user,'wms.view'),'daily':any(c.permitted(user,p) for p in ('wms.view','logistics.all.view')),'can_export':c.permitted(user,'operations.export')}

@router.get('/dashboard/{view}')
def dashboard(view:str,query:Filters=Depends(),user=Depends(read),db:Session=Depends(get_db)):
    return c.encode(dashboards.Dashboard(db,user,view,query).build().output())

@router.get('/dashboard/{view}/evidence/{key}')
def evidence(view:str,key:str,query:Filters=Depends(),page:int=Query(default=1,ge=1),user=Depends(read),db:Session=Depends(get_db)):
    report=dashboards.Dashboard(db,user,view,query).build()
    if key not in report.evidence:fail(404,'metric_missing','This metric is unavailable in the selected scope.')
    rows=report.evidence[key]
    # Private filter helper fields are not part of the presentation/export contract.
    clean=[{k:v for k,v in row.items() if not k.startswith('_')} for row in rows]
    return c.encode({'items':clean[(page-1)*25:page*25],'total':len(clean),'page':page,'page_size':25})

@router.get('/progress/{kind}')
def orders(kind:str,query:Filters=Depends(),q:str=Query(default='',max_length=150),page:int=Query(default=1,ge=1),user=Depends(read),db:Session=Depends(get_db)):
    if kind not in ('sales','purchasing'):fail(404,'progress_kind','Choose sales or purchasing.')
    snap=progress.Snapshot(db,user,kind);sources=snap.sales_orders() if kind=='sales' else snap.purchasing_orders()
    if kind=='purchasing' and (query.customer_id or query.territory_id):fail(422,'unsupported_filter','Purchasing progress has no customer/territory attribution. Use linked demand for those details.')
    if kind=='sales' and query.supplier_id:fail(422,'unsupported_filter','Sales progress has no supplier attribution.')
    if query.product_id:
        model=__import__('app.sales.models',fromlist=['OrderLine']).OrderLine if kind=='sales' else buy.Line
        matches={r.order_id if kind=='sales' else r.document_id for r in snap.own(model) if r.product_id==query.product_id}
        sources=[r for r in sources if r.id in matches]
    if query.role_id:
        people={r.id for r in snap.own(__import__('app.db.models',fromlist=['User']).User) if any(role.id==query.role_id for role in r.roles)}
        sources=[r for r in sources if (r.executive_id if kind=='sales' else r.created_by) in people]
    if kind=='sales' and query.warehouse_id:
        from app.wms.models import Reservation
        locations={b.id for b in snap.own(master.Bin) if b.warehouse_id==query.warehouse_id}
        matches={r.order_id for r in snap.own(Reservation) if r.bin_id in locations and r.status!='released'}
        sources=[r for r in sources if r.id in matches]
    applied=query.model_copy(update={'warehouse_id':None}) if kind=='sales' else query
    rows=filtered([snap.summary(row) for row in sources],applied,db,user)
    rows=[r for r in rows if q.casefold() in (r['reference']+' '+r.get('customer',r.get('supplier',''))+' '+r['stage']).casefold()]
    rows.sort(key=lambda r:r['created_at'],reverse=True)
    return c.encode({'items':rows[(page-1)*25:page*25],'total':len(rows),'page':page,'page_size':25,'as_of':utcnow()})

@router.get('/progress/{kind}/{ident}')
def detail(kind:str,ident:uuid.UUID,user=Depends(read),db:Session=Depends(get_db)):
    if kind not in ('sales','purchasing'):fail(404,'progress_kind','Choose sales or purchasing.')
    return c.encode(progress.Snapshot(db,user,kind).detail(ident))

@router.get('/daily')
def workload(day:date|None=None,warehouse_id:uuid.UUID|None=None,user=Depends(read),db:Session=Depends(get_db)):
    return c.encode(daily.build(db,user,day,warehouse_id))

@router.get('/storage')
def locations(warehouse_id:uuid.UUID|None=None,user=Depends(require_permission('wms.view')),db:Session=Depends(get_db)):
    if warehouse_id:w.owned(db,master.Warehouse,warehouse_id,user)
    return c.encode({'items':storage.location_rows(db,user,warehouse_id),'as_of':utcnow(),'basis':'Physical contents plus reserved inbound capacity. Unknown measures remain unknown.'})

@router.get('/storage/{ident}')
def location(ident:uuid.UUID,user=Depends(require_permission('wms.view')),db:Session=Depends(get_db)):
    return c.encode(storage.detail(db,user,ident))

class ReserveCapacity(Input):
    command_id:uuid.UUID
    bin_id:uuid.UUID
    product_id:uuid.UUID
    quantity:Decimal=Field(gt=0,le=999999999999,decimal_places=6)
    source_kind:str=Field(pattern='^(purchase_order|stock_transfer)$')
    source_id:uuid.UUID
    expires_at:AwareDatetime
    note:str=Field(min_length=5,max_length=2000)

@router.post('/capacity-reservations')
def reserve_capacity(data:ReserveCapacity,request:Request,user=Depends(require_permission('wms.move')),db:Session=Depends(get_db)):
    def execute():
        bin=w.location(db,data.bin_id,user);product=w.product(db,data.product_id,user);w.precision(db,product,data.quantity)
        if data.expires_at<=utcnow():fail(422,'capacity_expired','Choose a future capacity expiry.')
        state=storage.occupancy(db,user,bin,product,data.quantity)
        if not state['usable'] or not state['known']:fail(409,'capacity_unknown','Reserve only usable locations with a configured capacity and product measure.')
        from types import SimpleNamespace
        storage.guard(db,user,SimpleNamespace(data={}),product,bin,data.quantity)
        if data.source_kind=='purchase_order':
            po=procurement.doc(db,data.source_id,user,'po')
            if po.warehouse_id!=bin.warehouse_id or po.status not in ('approved','acknowledged','in_transit','part_received'):fail(409,'capacity_source','Use an approved open PO for this warehouse.')
            lines=[r for r in procurement.rows(db,po) if r.product_id==product.id]
            ordered=sum((r.base_quantity for r in lines),Decimal(0));received=sum((r.received for r in db.scalars(select(buy.ReceiptLine).where(buy.ReceiptLine.company_id==user.company_id,buy.ReceiptLine.po_line_id.in_([r.id for r in lines])))),Decimal(0))
        else:
            from app.wms.models import Operation
            op=w.owned(db,Operation,data.source_id,user)
            if op.kind!='stock-transfer' or op.status!='in_transit' or op.data['product_id']!=str(product.id) or op.data['target_bin_id']!=str(bin.id):fail(409,'capacity_source','Select this product inbound transfer and its recorded destination.')
            ordered=Decimal(op.data['quantity']);received=Decimal(0)
        claimed=sum((r.quantity-r.consumed for r in db.scalars(select(CapacityReservation).where(CapacityReservation.company_id==user.company_id,CapacityReservation.source_kind==data.source_kind,CapacityReservation.source_id==data.source_id,CapacityReservation.product_id==product.id,CapacityReservation.status=='reserved',CapacityReservation.expires_at>utcnow()))),Decimal(0))
        if data.quantity>ordered-received-claimed:fail(409,'capacity_source_exceeded','Inbound reservations exceed the unreceived source quantity.')
        row=CapacityReservation(company_id=user.company_id,created_by=user.id,**data.model_dump(exclude={'command_id'}));db.add(row);db.flush();return {'id':row.id,'version':row.version,'status':row.status}
    return c.command(db,user,request.state.request_id,'storage.reserve_capacity',data,execute)

class ReleaseCapacity(Input):
    command_id:uuid.UUID
    version:int=Field(ge=1)
    note:str=Field(min_length=5,max_length=2000)
@router.post('/capacity-reservations/{ident}/release')
def release_capacity(ident:uuid.UUID,data:ReleaseCapacity,request:Request,user=Depends(require_permission('wms.move')),db:Session=Depends(get_db)):
    def execute():
        row=w.owned(db,CapacityReservation,ident,user);check_version(row,data.version)
        if row.status!='reserved':fail(409,'capacity_state','This reservation is no longer active.')
        row.status='released';row.version+=1;row.note+='\nReleased: '+data.note;db.flush();return {'id':row.id,'version':row.version,'status':row.status}
    return c.command(db,user,request.state.request_id,'storage.release_capacity',data,execute)


class StageSla(Input):
    process:str=Field(pattern='^(sales|purchasing)$')
    stage:str=Field(pattern='^[a-z_]{2,40}$')
    hours:int=Field(ge=1,le=8760)
class OperationsPolicy(Input):
    command_id:uuid.UUID
    version:int=Field(ge=0)
    stale_after_minutes:int=Field(default=5,ge=1,le=1440)
    stage_slas:list[StageSla]=Field(default_factory=list,max_length=50)
    note:str=Field(min_length=5,max_length=2000)
@router.get('/policy')
def get_policy(user=Depends(read),db:Session=Depends(get_db)):
    row=db.get(Policy,user.company_id)
    return {'version':row.version if row else 0,**(row.data if row else {'stale_after_minutes':5,'stage_slas':[]})}
@router.put('/policy')
def save_policy(data:OperationsPolicy,request:Request,user=Depends(require_permission('platform.settings.manage')),db:Session=Depends(get_db)):
    def execute():
        row=db.get(Policy,user.company_id)
        if (row.version if row else 0)!=data.version:fail(409,'edit_conflict','Reload operational settings before saving.')
        states={'sales':{'draft','confirmed','credit_approved','allocated','picking','packed','dispatched','delivered','closed','cancelled'},'purchasing':{'draft','pending_approval','approved','acknowledged','supplier_rejected','in_transit','part_received','received','cancelled','rejected'}}
        if any(r.stage not in states[r.process] for r in data.stage_slas):fail(422,'invalid_sla_stage','Choose a current authoritative SO/PO stage.')
        if len({(r.process,r.stage) for r in data.stage_slas})!=len(data.stage_slas):fail(422,'duplicate_stage_sla','Configure each process stage once.')
        if row is None:row=Policy(company_id=user.company_id,version=0);db.add(row)
        row.data=data.model_dump(mode='json',exclude={'command_id','version','note'});row.version+=1;db.flush()
        return {'version':row.version,**row.data}
    return c.command(db,user,request.state.request_id,'operations.policy',data,execute)
@router.get('/dashboard/{view}/evidence/{key}/export')
def export_evidence(view:str,key:str,query:Filters=Depends(),user=Depends(require_permission('operations.export')),db:Session=Depends(get_db)):
    import csv,io,json
    report=dashboards.Dashboard(db,user,view,query).build()
    if key not in report.evidence:fail(404,'metric_missing','This metric is unavailable.')
    rows=[{k:v for k,v in r.items() if not k.startswith('_')} for r in report.evidence[key]]
    columns=list(dict.fromkeys(k for row in rows for k in row))
    buffer=io.StringIO();writer=csv.writer(buffer);writer.writerow([c.replace('_',' ').title() for c in columns])
    def cell(value):
        if isinstance(value,(dict,list)):value=json.dumps(c.encode(value),ensure_ascii=False)
        result='' if value is None else str(value)
        return "'"+result if result.startswith(('=','+','-','@','\t','\r')) else result
    for row in rows:writer.writerow([cell(row.get(column)) for column in columns])
    return Response(content='\ufeff'+buffer.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="nexahoreca-operations-evidence.csv"','Cache-Control':'no-store'})


@router.get('/lookups/inbound-transfers')
def inbound_transfers(q:str=Query(default='',max_length=100),include:uuid.UUID|None=None,user=Depends(require_permission('wms.view')),db:Session=Depends(get_db)):
    from app.wms.models import Operation
    statement=select(Operation).where(Operation.company_id==user.company_id,Operation.kind=='stock-transfer')
    statement=statement.where(Operation.id==include) if include else statement.where(Operation.status=='in_transit',Operation.code.icontains(q,autoescape=True))
    return [{'id':r.id,'code':r.code,'name':r.reference or 'Inbound warehouse transfer','is_active':r.status=='in_transit'} for r in db.scalars(statement.limit(50))]


@router.get('/lookups/{resource}')
def filter_lookup(resource:str,q:str=Query(default='',max_length=100),include:uuid.UUID|None=None,page:int=Query(default=1,ge=1),user=Depends(read),db:Session=Depends(get_db)):
    from app.db.models import User
    from app.documents.sources import external
    if external(user):fail(403,'internal_access','Operational filters are internal.')
    models={'customers':master.Customer,'suppliers':master.Supplier,'products':master.Product,'warehouses':master.Warehouse,'territories':master.Territory,'users':User}
    model=models.get(resource)
    if model is None:fail(404,'lookup_missing','Unknown operational filter.')
    wide=any(c.permitted(user,p) for p in ['owner.view','sales.all.view',*['operations.'+area+'.leadership' for area in ('sales','supply_chain','procurement','warehouse','logistics','finance')]])
    statement=select(model).where(model.company_id==user.company_id)
    if not wide:
        if model==User:statement=statement.where(User.id==user.id)
        elif model==master.Customer:statement=statement.where(model.sales_executive_id==user.id)
        elif model==master.Territory:
            from app.crm.models import TerritoryAllocation
            statement=statement.where(model.id.in_(select(TerritoryAllocation.territory_id).where(TerritoryAllocation.company_id==user.company_id,TerritoryAllocation.executive_id==user.id,TerritoryAllocation.is_active)))
    if include:statement=statement.where(model.id==include)
    else:
        from sqlalchemy import or_
        statement=statement.where(model.is_active,or_((model.full_name if model==User else model.name).icontains(q,autoescape=True),(model.email if model==User else model.code).icontains(q,autoescape=True)))
    rows=db.scalars(statement.order_by(model.full_name if model==User else model.name).offset((page-1)*50).limit(50))
    return [{'id':r.id,'code':r.email if model==User else r.code,'name':r.full_name if model==User else r.name,'is_active':r.is_active} for r in rows]
