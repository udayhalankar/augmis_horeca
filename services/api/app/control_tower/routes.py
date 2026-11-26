import uuid
from datetime import date
from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.db.session import get_db
from app.sales.common import today, encode
from app.core.security import fail
from .service import Report

router=APIRouter(prefix='/api/v1/control-tower',tags=['Executive control tower'],dependencies=[Depends(require_permission('owner.view'))])

def report(db,user,start,end):
    end=end or today(db,user)
    return Report(db,user,start or end.replace(day=1),end).build()

@router.get('/report')
def dashboard(response:Response,starts_on:date|None=None,ends_on:date|None=None,user=Depends(require_permission('owner.view')),db:Session=Depends(get_db)):
    response.headers['Cache-Control']='private, no-store'
    return report(db,user,starts_on,ends_on).output()

@router.get('/evidence/{key}')
def evidence(key:str,response:Response,starts_on:date|None=None,ends_on:date|None=None,territory_id:uuid.UUID|None=None,customer_id:uuid.UUID|None=None,executive_id:uuid.UUID|None=None,product_id:uuid.UUID|None=None,category_id:uuid.UUID|None=None,unassigned:str=Query(default='',pattern='^(|territory|customer|executive|product|category)$'),page:int=Query(default=1,ge=1),user=Depends(require_permission('owner.view')),db:Session=Depends(get_db)):
    response.headers['Cache-Control']='private, no-store'
    result=report(db,user,starts_on,ends_on)
    if key not in result.evidence:fail(404,'kpi_missing','Choose a control tower KPI.')
    rows=result.evidence[key]
    filters={'territory_id':territory_id,'customer_id':customer_id,'executive_id':executive_id,'product_id':product_id,'category_id':category_id}
    if (any(filters.values()) or unassigned) and key!='sales_revenue':fail(422,'kpi_filter','Territory, customer, executive, product and category drill-downs apply to invoiced net sales.')
    for name,value in filters.items():
        if value:rows=[r for r in rows if str(r.get(name,''))==str(value)]
    if unassigned:rows=[r for r in rows if not r.get(unassigned+'_id')]
    # Include a territory → customer breakdown at each sales drill level.
    customers={}
    for row in rows if key=='sales_revenue' else []:
        ident=row['customer_id']
        if ident not in customers:customers[ident]={'id':ident,'label':row['customer'],'value':0}
        customers[ident]['value']+=row['value']
    from decimal import Decimal
    return encode(dict(items=rows[(page-1)*25:page*25],total=len(rows),page=page,page_size=25,contribution_total=sum((Decimal(str(r['value'])) for r in rows if r.get('value') is not None),Decimal(0)),customers=list(customers.values()),basis=next(r['basis'] for r in result.metrics if r['key']==key)))
