import uuid
from datetime import date
from fastapi import APIRouter,Depends,Query,Request,Response
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.session import get_db
from app.sales import common as c
from . import service as s
from .catalog import REPORTS
from .exports import csv_bytes,xlsx_bytes,MIME_XLSX,MAX_EXCEL_ROWS

router=APIRouter(prefix='/api/v1/reports',tags=['Reporting and analytics'])
read=require_permission('reports.view')

class Filters(BaseModel):
    starts_on:date|None=None
    ends_on:date|None=None
    territory_id:uuid.UUID|None=None
    role_id:uuid.UUID|None=None
    customer_id:uuid.UUID|None=None
    supplier_id:uuid.UUID|None=None
    product_id:uuid.UUID|None=None

def parameters(request,extra=()):
    allowed=set(Filters.model_fields)|set(extra)
    if any(key not in allowed for key in request.query_params):fail(422,'report_parameter','This report request contains an unsupported parameter.')
    if any(len(request.query_params.getlist(key))>1 for key in request.query_params):fail(422,'report_parameter','Provide each filter once.')

def dataset(db,user,key,query):
    definition=s.definition(user,key)
    context=s.Context(db,user,definition,query.starts_on,query.ends_on)
    filters={name:getattr(query,name+'_id') for name in s.FILTERS}
    # Validate filter applicability before touching the source, even for empty datasets.
    s.filtered(context,[],filters)
    rows=s.filtered(context,context.load(),filters)
    rows.sort(key=lambda row:(str(row.get('date') or ''),row['reference'],row['id']))
    return context,rows,filters

@router.get('/catalog')
def catalog(user=Depends(read)):
    return {'reports':[dict(key=r.key,title=r.title,module=r.module,filters=list(r.filters),groups=list(r.groups),basis=r.basis,columns=[vars(col) for col in r.columns]) for r in REPORTS if s.access(user,r)],'max_rows':None,'max_excel_rows':MAX_EXCEL_ROWS,'formats':['csv','xlsx'],'pdf':'planned','scheduled_reports':'planned'}

@router.get('/run/{key}')
def run(key:str,request:Request,response:Response,query:Filters=Depends(),page:int=Query(default=1,ge=1),page_size:int=Query(default=25,ge=1,le=100),group_by:str=Query(default='',max_length=30),user=Depends(read),db:Session=Depends(get_db)):
    parameters(request,('page','page_size','group_by'))
    context,rows,filters=dataset(db,user,key,query)
    response.headers['Cache-Control']='private, no-store'
    return s.present(context,rows,filters,page,page_size,group_by)

def lookup_rows(context,kind):
    if kind=='role':
        people=context.people.values()
        if context.definition.module=='sales' and not c.all_access(context.user):people=[context.user]
        if context.definition.module=='crm' and not any(c.permitted(context.user,p) for p in ('crm.manage','crm.all.view')):people=[context.user]
        found={r.id:r for person in people for r in person.roles if r.company_id in (None,context.user.company_id)}
        return [{'id':str(r.id),'name':r.name,'code':r.code,'is_active':True} for r in found.values()]
    values=getattr(context,{'customer':'customers','supplier':'suppliers','product':'products','territory':'territories'}[kind]).values()
    restricted=(context.definition.module=='sales' and not c.all_access(context.user)) or (context.definition.module=='crm' and not any(c.permitted(context.user,p) for p in ('crm.manage','crm.all.view')))
    if restricted:
        if kind=='customer':
            historical=set()
            if context.definition.module=='sales':
                from app.sales.models import SalesOrder,Quotation
                for model in (SalesOrder,Quotation):historical.update(row.customer_id for row in context.db.scalars(c.query(model,context.user)))
            else:
                from app.crm import models as crm_models
                from app.crm.service import query_for
                for model in (crm_models.Prospect,crm_models.Visit,crm_models.Opportunity):historical.update(row.customer_id for row in context.db.scalars(query_for(context.db,model,context.user)))
            values=[r for r in values if r.sales_executive_id==context.user.id or r.id in historical]
        if kind=='territory':
            from app.crm.models import Prospect
            from app.crm.service import query_for
            areas={r.territory_id for r in context.customers.values() if r.sales_executive_id==context.user.id}
            areas.update(r.territory_id for r in context.db.scalars(query_for(context.db,Prospect,context.user)))
            values=[r for r in values if r.id in areas]
    return [{'id':str(r.id),'name':r.name,'code':r.code,'is_active':True} for r in values]

@router.get('/lookups/{key}/{kind}')
def lookup(key:str,kind:str,q:str=Query(default='',max_length=100),include:uuid.UUID|None=None,page:int=Query(default=1,ge=1),user=Depends(read),db:Session=Depends(get_db)):
    definition=s.definition(user,key)
    if kind not in definition.filters:fail(422,'report_filter','Choose a supported lookup for this report.')
    context=s.Context(db,user,definition)
    rows=lookup_rows(context,kind)
    rows=[r for r in rows if r['id']==str(include)] if include else [r for r in rows if q.casefold() in (r['code']+' '+r['name']).casefold()]
    rows.sort(key=lambda row:(row['name'],row['id']))
    return rows[(page-1)*50:page*50]

@router.get('/export/{key}/{format}')
def export(key:str,format:str,request:Request,query:Filters=Depends(),user=Depends(read),db:Session=Depends(get_db)):
    parameters(request)
    if format not in ('csv','xlsx'):fail(404,'report_format','Choose CSV or Excel. PDF output is planned for a later step.')
    context,rows,filters=dataset(db,user,key,query)
    metadata=s.present(context,rows,filters)
    metadata['filter_labels']={name:next((r['name'] for r in lookup_rows(context,name) if r['id']==str(value)),str(value)) for name,value in filters.items() if value is not None}
    data=csv_bytes(context.definition,rows) if format=='csv' else xlsx_bytes(context.definition,rows,metadata)
    filename=f'nexahoreca-{key}-{context.start}-{context.end}.{format}'
    return Response(data,media_type='text/csv; charset=utf-8' if format=='csv' else MIME_XLSX,headers={'Content-Disposition':f'attachment; filename="{filename}"','Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','X-Report-Rows':str(len(rows))})
