import uuid
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.models import User
from app.db.session import get_db
from app.masters import models as master
from app.procurement.models import Requirement
from app.sales import common as c, models as sales
from . import models as m, schemas as s, service as w

router = APIRouter(prefix='/api/v1/wms', tags=['Inventory & warehouse operations'])
read = require_permission('wms.view')
COMMANDS = {
    'receiving':('Receive / GRN',s.Receive,'wms.receive',w.receive),
    'qc':('QC / resolve hold',s.QC,'wms.qc',w.qc),
    'putaway':('Putaway accepted stock',s.Move,'wms.move',lambda db,data,user:w.move(db,data,user,'putaway')),
    'bin-transfer':('Bin transfer',s.Move,'wms.move',lambda db,data,user:w.move(db,data,user,'bin-transfer')),
    'stock-transfer':('Dispatch warehouse transfer',s.Move,'wms.transfer',lambda db,data,user:w.move(db,data,user,'stock-transfer')),
    'disposition':('Hold / damaged stock',s.Disposition,'wms.qc',w.disposition),
    'adjustment':('Request stock adjustment / opening stock',s.Adjustment,'wms.adjust',w.request_adjustment),
    'cycle-count':('Start cycle count',s.CountStart,'wms.count',lambda db,data,user:w.request_adjustment(db,data,user,True)),
}


def shape(schema):
    result = schema.model_json_schema()
    for hidden in ('command_id','version'): result['properties'].pop(hidden,None)
    result['required'] = [key for key in result.get('required',[]) if key not in ('command_id','version')]
    return result


@router.get('/catalog')
def catalog(user: User = Depends(read)):
    entries = [(key,title,schema,permission,'new') for key,(title,schema,permission,_) in COMMANDS.items()]
    entries += [('reserve','Reserve available stock',s.Reserve,'wms.reserve','orders'),('release','Release / return all stock',s.Version,'wms.reserve','orders'),
        ('pick','Confirm selected picks',s.Pick,'wms.pick','orders'),('pack','Complete packing',s.Pack,'wms.pack','orders'),
        ('dispatch','Dispatch packed order',s.Dispatch,'wms.dispatch','orders'),('receive-transfer','Receive warehouse transfer',s.Version,'wms.transfer','operations'),
        ('submit-count','Submit physical count',s.CountSubmit,'wms.count','operations'),('review','Review stock variance',s.Decision,'wms.adjust.approve','operations')]
    return [{'key':key,'title':title,'group':'wms','schema':shape(schema),'scope':scope,'can_manage':c.permitted(user,permission)}
        for key,title,schema,permission,scope in entries]


@router.get('/lookups/{resource}')
def lookups(resource: str, q: str = Query(default='',max_length=100), page: int = Query(default=1,ge=1), include: uuid.UUID | None = None,
            user: User = Depends(read), db: Session = Depends(get_db)):
    if resource in ('purchase-orders','asns','po-lines','receipt-lines'):
        from app.procurement.wms_lookups import lookup
        return lookup(db,resource,user,q,page,include)
    model = {'products':master.Product,'suppliers':master.Supplier,'warehouses':master.Warehouse,'bins':master.Bin}.get(resource)
    if not model: fail(404,'lookup_not_found','Unknown warehouse lookup.')
    stmt = select(model).where(model.company_id == user.company_id)
    if include: stmt = stmt.where(model.id == include)
    else: stmt = stmt.where(model.is_active,or_(model.name.icontains(q,autoescape=True),model.code.icontains(q,autoescape=True)))
    rows = list(db.scalars(stmt.order_by(model.name,model.id).offset((page-1)*50).limit(50)))
    return [{'id':row.id,'name':row.name,'code':row.code+(' · '+w.owned(db,master.Warehouse,row.warehouse_id,user).name+' / '+row.area_type if resource == 'bins' else ''),
        'is_active':row.is_active} for row in rows]


@router.get('/balances/paged')
def balances_paged(q: str = Query(default='', max_length=100), product_id: uuid.UUID | None = None, warehouse_id: uuid.UUID | None = None,
                   page: int = Query(default=1, ge=1, le=10000), page_size: int = Query(default=20, ge=5, le=100), user: User = Depends(read), db: Session = Depends(get_db)):
    return w.balance_pages(db,user,q,warehouse_id,product_id,page,page_size)


@router.get('/balances')
def balances(product_id: uuid.UUID | None = None, warehouse_id: uuid.UUID | None = None, user: User = Depends(read), db: Session = Depends(get_db)):
    return w.balances_output(db,user,product_id,warehouse_id)


@router.get('/ledger')
def ledger(product_id: uuid.UUID | None = None, warehouse_id: uuid.UUID | None = None, operation_id: uuid.UUID | None = None,
           page: int = Query(default=1,ge=1), page_size: int = Query(default=25,ge=1,le=100), user: User = Depends(read), db: Session = Depends(get_db)):
    stmt = select(m.Ledger).where(m.Ledger.company_id == user.company_id)
    for key,value in [('product_id',product_id),('warehouse_id',warehouse_id),('operation_id',operation_id)]:
        if value: stmt = stmt.where(getattr(m.Ledger,key) == value)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    items = []
    for row in db.scalars(stmt.order_by(m.Ledger.entry_number.desc()).offset((page-1)*page_size).limit(page_size)):
        items.append({**{key:getattr(row,key) for key in ('id','entry_number','operation_id','document_reference','actor_id','product_id','warehouse_id','bin_id','uom_id','bucket','quantity_in','quantity_out','reserved_delta','balance_after','reserved_after','created_at')},
            'product_code':w.owned(db,master.Product,row.product_id,user).code,'bin_code':w.owned(db,master.Bin,row.bin_id,user).code,
            'actor_name':w.owned(db,User,row.actor_id,user).full_name,'uom_code':w.owned(db,master.Uom,row.uom_id,user).code,
            'warehouse_name':w.owned(db,master.Warehouse,row.warehouse_id,user).name})
    return c.encode({'items':items,'total':total,'page':page,'page_size':page_size})


@router.get('/operations')
def operations(kind: str = Query(default='',max_length=30), status: str = Query(default='',max_length=30),
               page: int = Query(default=1,ge=1), user: User = Depends(read), db: Session = Depends(get_db)):
    stmt = select(m.Operation).where(m.Operation.company_id == user.company_id)
    if kind: stmt = stmt.where(m.Operation.kind == kind)
    if status: stmt = stmt.where(m.Operation.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    return {'items':[w.output(row) for row in db.scalars(stmt.order_by(m.Operation.created_at.desc(),m.Operation.id).offset((page-1)*25).limit(25))],
        'total':total,'page':page,'page_size':25}


@router.get('/operations/{ident}')
def operation(ident: uuid.UUID,user: User = Depends(read), db: Session = Depends(get_db)):
    return w.output(w.owned(db,m.Operation,ident,user))


@router.get('/orders')
def orders(q: str = Query(default='',max_length=100), page: int = Query(default=1,ge=1), user: User = Depends(read), db: Session = Depends(get_db)):
    stmt = select(sales.SalesOrder).where(sales.SalesOrder.company_id == user.company_id,
        sales.SalesOrder.status.in_(['credit_approved','allocated','picking','packed','dispatched','delivered']))
    if q: stmt = stmt.where(sales.SalesOrder.code.icontains(q,autoescape=True))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    return {'items':[{'id':row.id,'code':row.code,'status':row.status,'version':row.version,'customer_name':row.snapshot['customer']['name']}
        for row in db.scalars(stmt.order_by(sales.SalesOrder.created_at.desc(),sales.SalesOrder.id).offset((page-1)*25).limit(25))],'total':total,'page':page,'page_size':25}


@router.get('/orders/{ident}')
def order(ident: uuid.UUID,user: User = Depends(read), db: Session = Depends(get_db)):
    return w.order_output(db,w.order(db,ident,user),user)


@router.get('/requirements')
def requirements(page: int = Query(default=1,ge=1), user: User = Depends(read), db: Session = Depends(get_db)):
    stmt = select(Requirement).where(Requirement.company_id == user.company_id,Requirement.status == 'open')
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    return c.encode({'items':[{'id':row.id,'product_id':row.product_id,'product_code':w.owned(db,master.Product,row.product_id,user).code,
        'warehouse_id':row.warehouse_id,'warehouse_name':w.owned(db,master.Warehouse,row.warehouse_id,user).name,'uom_id':row.uom_id,
        'quantity':row.quantity,'reason':row.reason,'status':row.status,'version':row.version}
        for row in db.scalars(stmt.order_by(Requirement.created_at,Requirement.id).offset((page-1)*25).limit(25))], 'total':total,'page':page,'page_size':25})


@router.post('/requirements/refresh')
def refresh(data: s.Command, request: Request,user: User = Depends(require_permission('wms.reserve')), db: Session = Depends(get_db)):
    def execute():
        for wh in db.scalars(select(master.Warehouse).where(master.Warehouse.company_id == user.company_id)):
            w.refresh_requirements(db,user,wh.id)
        return {'status':'refreshed'}
    return c.command(db,user,request.state.request_id,'wms.requirements.refresh',data,execute)


def add_command(key,schema,permission,execute,scope=None):
    if scope:
        def endpoint(ident: uuid.UUID, data, request: Request, user: User = Depends(require_permission(permission)), db: Session = Depends(get_db)):
            return c.command(db,user,request.state.request_id,f'wms.{scope}.{ident}.{key}',data,
                lambda:execute(db,w.order(db,ident,user) if scope == 'orders' else w.owned(db,m.Operation,ident,user),data,user))
        path = '/'+scope+'/{ident}/'+key
    else:
        def endpoint(data, request: Request, user: User = Depends(require_permission(permission)), db: Session = Depends(get_db)):
            return c.command(db,user,request.state.request_id,'wms.'+key,data,lambda:execute(db,data,user))
        path = '/'+key
    endpoint.__annotations__['data'] = schema
    endpoint.__name__ = 'wms_'+(scope+'_' if scope else '')+key.replace('-','_')
    router.add_api_route(path,endpoint,methods=['POST'])


for key,(_,schema,permission,execute) in COMMANDS.items(): add_command(key,schema,permission,execute)
for key,schema,permission,execute in [('reserve',s.Reserve,'wms.reserve',w.reserve),('release',s.Version,'wms.reserve',w.release),
    ('pick',s.Pick,'wms.pick',w.pick),('pack',s.Pack,'wms.pack',w.pack),('dispatch',s.Dispatch,'wms.dispatch',w.dispatch)]:
    add_command(key,schema,permission,execute,'orders')
for key,schema,permission,execute in [('receive-transfer',s.Version,'wms.transfer',w.receive_transfer),
    ('submit-count',s.CountSubmit,'wms.count',w.submit_count),('review',s.Decision,'wms.adjust.approve',w.review)]:
    add_command(key,schema,permission,execute,'operations')
