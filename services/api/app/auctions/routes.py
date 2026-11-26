import uuid
from datetime import date
from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.db.session import get_db
from app.db.models import User
from app.core.security import fail
from app.sales import common as c
from app.procurement.models import Document
from app.masters.models import PaymentTerm
from . import models as m, schemas as s, service as v

router = APIRouter(prefix='/api/v1/auctions',tags=['Reverse auctions'],dependencies=[Depends(require_permission('auctions.view'))])


def report_parameters(request,extra=()):
    allowed={'starts_on','ends_on','status','auction_id',*extra}
    if any(key not in allowed or len(request.query_params.getlist(key))!=1 for key in request.query_params):fail(422,'auction_report_parameters','Provide each supported filter once.')


@router.get('/analytics')
def analytics(request:Request,response:Response,starts_on:date|None=None,ends_on:date|None=None,status:str='',auction_id:uuid.UUID|None=None,
    user=Depends(require_permission('auctions.view')),db:Session=Depends(get_db)):
    from .analytics import Dataset
    report_parameters(request)
    response.headers['Cache-Control']='private, no-store'
    c.lock(db,user)
    result=Dataset(db,user,starts_on,ends_on,status,auction_id).dashboard();result['can_export']=c.permitted(user,'auctions.export')
    db.commit()
    return result


@router.get('/export/{kind}/{format}')
def export(kind:str,format:str,request:Request,starts_on:date|None=None,ends_on:date|None=None,status:str='',auction_id:uuid.UUID|None=None,
    user=Depends(require_permission('auctions.export')),db:Session=Depends(get_db)):
    from .analytics import Dataset
    from app.reporting.exports import csv_bytes,xlsx_bytes,MIME_XLSX
    from app.masters.service import audit
    report_parameters(request)
    if format not in ('csv','xlsx'):fail(404,'auction_export_format','Choose CSV or Excel.')
    c.lock(db,user)
    definition,rows,metadata=Dataset(db,user,starts_on,ends_on,status,auction_id).report(kind)
    db.commit()  # Release business serialization before formatting a large file.
    payload=csv_bytes(definition,rows) if format=='csv' else xlsx_bytes(definition,rows,metadata)
    audit(db,user,request.state.request_id,'auction.export','auction',auction_id,after={'report':kind,'format':format,'rows':len(rows),'starts_on':str(starts_on) if starts_on else None,'ends_on':str(ends_on) if ends_on else None})
    db.commit()
    return Response(payload,media_type='text/csv; charset=utf-8' if format=='csv' else MIME_XLSX,headers={'Content-Disposition':f'attachment; filename="nexahoreca-auction-{kind}.{format}"','Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','X-Report-Rows':str(len(rows))})


@router.get('/{ident}/evaluation')
def evaluation(ident:uuid.UUID,user=Depends(require_permission('auctions.view')),db:Session=Depends(get_db)):
    from . import awards
    c.lock(db,user)
    result=awards.comparison(db,v.own(db,ident,user),user)
    db.commit()
    return result


@router.post('/{ident}/awards')
def recommend(ident:uuid.UUID,data:s.AwardInput,request:Request,user=Depends(require_permission('auctions.award')),db:Session=Depends(get_db)):
    from . import awards
    return c.command(db,user,request.state.request_id,f'auctions.{ident}.awards',data,lambda:awards.recommend(db,v.own(db,ident,user),data,user))


@router.get('/catalog')
def catalog(user=Depends(require_permission('auctions.view'))):
    return {'lifecycle':v.LIFECYCLE,'currency':'INR','bidding_enabled':True,
        'can_create':c.permitted(user,'auctions.write'),'can_publish':c.permitted(user,'auctions.publish')}


@router.get('/lookups/{kind}')
def lookups(kind:str,q:str=Query(default='',max_length=100),page:int=Query(default=1,ge=1),include:uuid.UUID|None=None,
            user=Depends(require_permission('auctions.view')),db:Session=Depends(get_db)):
    if kind == 'sources':
        model=Document; name=Document.code
        query=select(model).where(model.company_id == user.company_id,
            or_((model.kind == 'requisition') & model.status.in_(['approved','sourcing']), (model.kind == 'rfq') & model.status.in_(['draft','published'])))
    elif kind == 'owners':
        model=User; name=User.full_name; query=select(model).where(model.company_id == user.company_id,model.is_active)
    elif kind == 'terms':
        model=PaymentTerm; name=model.name; query=select(model).where(model.company_id == user.company_id,model.is_active)
    else: fail(404,'auction_lookup','This lookup is unavailable.')
    search=or_(name.icontains(q,autoescape=True),(model.email if kind=='owners' else model.code).icontains(q,autoescape=True))
    rows=list(db.scalars(query.where(model.id == include if include else search).order_by(name,model.id)))
    if kind == 'owners': rows=[r for r in rows if c.permitted(r,'auctions.write')]
    return [{'id':str(r.id),'code':r.email if kind=='owners' else r.code,'name':r.full_name if kind == 'owners' else ('Approved purchase requisition' if r.kind=='requisition' else 'Request for quotation') if kind == 'sources' else r.name}
        for r in rows[(page-1)*50:page*50]]


@router.get('/sources/{ident}')
def source(ident:uuid.UUID,user=Depends(require_permission('auctions.write')),db:Session=Depends(get_db)):
    _,_,context=v.source(db,ident,user)
    return context


@router.get('')
def listing(q:str=Query(default='',max_length=100),status:str='',page:int=Query(default=1,ge=1),
            user=Depends(require_permission('auctions.view')),db:Session=Depends(get_db)):
    stmt=select(m.Auction).where(m.Auction.company_id == user.company_id)
    if q: stmt=stmt.where(or_(m.Auction.code.icontains(q,autoescape=True),m.Auction.title.icontains(q,autoescape=True)))
    if status: stmt=stmt.where(m.Auction.status == status)
    total=db.scalar(select(func.count()).select_from(stmt.subquery()))
    return {'items':[v.output(db,r,user,False) for r in db.scalars(stmt.order_by(m.Auction.created_at.desc(),m.Auction.id).offset((page-1)*25).limit(25))],
        'total':total,'page':page,'page_size':25}


@router.get('/{ident}')
def detail(ident:uuid.UUID,user=Depends(require_permission('auctions.view')),db:Session=Depends(get_db)):
    return v.output(db,v.own(db,ident,user),user)


@router.post('')
def create(data:s.Configuration,request:Request,user=Depends(require_permission('auctions.write')),db:Session=Depends(get_db)):
    return c.command(db,user,request.state.request_id,'auctions.create',data,lambda:v.save(db,data,user))


@router.put('/{ident}')
def update(ident:uuid.UUID,data:s.Configuration,request:Request,user=Depends(require_permission('auctions.write')),db:Session=Depends(get_db)):
    if data.version is None: fail(422,'auction_version','Reload the record before saving.')
    return c.command(db,user,request.state.request_id,f'auctions.{ident}.update',data,lambda:v.save(db,data,user,v.own(db,ident,user)))


def register(action,permission):
    def handler(ident:uuid.UUID,data:s.Version,request:Request,user=Depends(require_permission(permission)),db:Session=Depends(get_db)):
        return c.command(db,user,request.state.request_id,f'auctions.{ident}.{action}',data,
            lambda:v.act(db,v.own(db,ident,user),data,user,action))
    router.add_api_route('/{ident}/'+action,handler,methods=['POST'],operation_id='auction_'+action)


for action,permission in [('submit','auctions.write'),('publish','auctions.publish'),('revise','auctions.write'),('cancel','auctions.manage')]: register(action,permission)
