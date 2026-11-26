import uuid
from fastapi import APIRouter, Depends, Request, Query
from sqlalchemy import select, or_
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.db.session import get_db
from app.db.models import User
from app.masters import models as master
from app.masters.service import company_record
from app.procurement.models import SupplierAccess
from app.sales import common as c
from app.core.security import fail
from . import models as m, schemas as s, service as v, participants as p

router=APIRouter(prefix='/api/v1/auctions',tags=['Auction qualification'])
portal=APIRouter(prefix='/api/v1/supplier/auctions',tags=['Supplier auctions'],dependencies=[Depends(require_permission('srm.portal'))])


@router.get('/{ident}/participants')
def listing(ident:uuid.UUID,user=Depends(require_permission('auctions.view')),db:Session=Depends(get_db)):
    item=v.own(db,ident,user)
    rows=db.scalars(select(m.Participant).where(m.Participant.auction_id==item.id).order_by(m.Participant.created_at,m.Participant.id))
    from fastapi import HTTPException
    issue=''
    try:requirements=p.requirements(db,item)
    except HTTPException as exc:requirements=[];issue=exc.detail['message'] if isinstance(exc.detail,dict) else str(exc.detail)
    return {'items':[p.output(db,row,item,True) for row in rows],'requirements':requirements,'setup_issue':issue,'clarifications':p.questions(db,item),'can_invite':not issue and p.window(item) and c.permitted(user,'auctions.write'),'can_qualify':not issue and p.window(item) and c.permitted(user,'auctions.manage')}


@router.get('/{ident}/candidates')
def candidates(ident:uuid.UUID,q:str=Query(default='',max_length=100),include:uuid.UUID|None=None,page:int=Query(default=1,ge=1),user=Depends(require_permission('auctions.write')),db:Session=Depends(get_db)):
    v.own(db,ident,user)
    rows=db.scalars(select(master.Supplier).where(master.Supplier.company_id==user.company_id,master.Supplier.status=='approved',master.Supplier.is_active,
        master.Supplier.id==include if include else or_(master.Supplier.name.icontains(q,autoescape=True),master.Supplier.code.icontains(q,autoescape=True))).order_by(master.Supplier.name,master.Supplier.id))
    eligible=[row for row in rows if not p.supplier_reasons(db,row)]
    return [{'id':str(row.id),'code':row.code,'name':row.name} for row in eligible[(page-1)*50:page*50]]


@router.get('/{ident}/contacts/{supplier_id}')
def contacts(ident:uuid.UUID,supplier_id:uuid.UUID,q:str=Query(default='',max_length=100),include:uuid.UUID|None=None,page:int=Query(default=1,ge=1),user=Depends(require_permission('auctions.write')),db:Session=Depends(get_db)):
    v.own(db,ident,user);company_record(db,master.Supplier,supplier_id,user.company_id)
    rows=db.scalars(select(User).join(SupplierAccess,SupplierAccess.user_id==User.id).where(User.company_id==user.company_id,User.is_active,
        SupplierAccess.company_id==user.company_id,SupplierAccess.supplier_id==supplier_id,SupplierAccess.is_active,
        User.id==include if include else or_(User.full_name.icontains(q,autoescape=True),User.email.icontains(q,autoescape=True))).order_by(User.full_name,User.id))
    eligible=[row for row in rows if c.permitted(row,'srm.portal') and c.permitted(row,'auctions.bid')]
    return [{'id':str(row.id),'code':row.email,'name':row.full_name} for row in eligible[(page-1)*50:page*50]]


@router.post('/{ident}/participants')
def invite(ident:uuid.UUID,data:s.Invite,request:Request,user=Depends(require_permission('auctions.write')),db:Session=Depends(get_db)):
    return c.command(db,user,request.state.request_id,f'auctions.{ident}.invite',data,lambda:p.invite(db,v.own(db,ident,user),data,user))


@router.post('/{ident}/participants/{participant_id}/qualify')
def qualify(ident:uuid.UUID,participant_id:uuid.UUID,data:s.Qualification,request:Request,user=Depends(require_permission('auctions.manage')),db:Session=Depends(get_db)):
    def execute():
        row,item=p.own_participant(db,participant_id,user)
        if item.id!=ident:fail(404,'auction_participant','This participant is unavailable.')
        return p.qualify(db,row,item,data,user)
    return c.command(db,user,request.state.request_id,f'auctions.{ident}.{participant_id}.qualify',data,execute)


@router.post('/{ident}/participants/{participant_id}/revoke')
def revoke(ident:uuid.UUID,participant_id:uuid.UUID,data:s.Version,request:Request,user=Depends(require_permission('auctions.manage')),db:Session=Depends(get_db)):
    def execute():
        row,item=p.own_participant(db,participant_id,user)
        if item.id!=ident:fail(404,'auction_participant','This participant is unavailable.')
        return p.revoke(db,row,item,data,user)
    return c.command(db,user,request.state.request_id,f'auctions.{ident}.{participant_id}.revoke',data,execute)


@router.post('/{ident}/questions/{question_id}/answer')
def answer(ident:uuid.UUID,question_id:uuid.UUID,data:s.Answer,request:Request,user=Depends(require_permission('auctions.manage')),db:Session=Depends(get_db)):
    return c.command(db,user,request.state.request_id,f'auctions.{ident}.{question_id}.answer',data,lambda:p.answer(db,v.own(db,ident,user),question_id,data,user))


@portal.get('')
def inbox(user=Depends(require_permission('auctions.bid')),db:Session=Depends(get_db)):
    rows=db.scalars(select(m.Participant).where(m.Participant.company_id==user.company_id,m.Participant.contact_id==user.id).order_by(m.Participant.created_at.desc(),m.Participant.id))
    return [p.output(db,row,db.get(m.Auction,row.auction_id)) for row in rows if p.contact_valid(db,row)]


@portal.get('/notices')
def notices(user=Depends(require_permission('auctions.bid')),db:Session=Depends(get_db)):
    from app.work.models import Notification
    return [c.encode({'id':r.id,'title':r.title,'body':r.body,'created_at':r.created_at,'email_status':r.email_status}) for r in db.scalars(select(Notification).where(
        Notification.company_id==user.company_id,Notification.recipient_id==user.id,Notification.external_recipient,
        Notification.source_path=='/supplier/auctions').order_by(Notification.created_at.desc()).limit(100))]


@portal.get('/{ident}')
def detail(ident:uuid.UUID,user=Depends(require_permission('auctions.bid')),db:Session=Depends(get_db)):
    row,item=p.portal_access(db,ident,user)
    return p.portal_detail(db,row,item)


@portal.post('/{ident}/respond')
def respond(ident:uuid.UUID,data:s.Participation,request:Request,user=Depends(require_permission('auctions.bid')),db:Session=Depends(get_db)):
    p.portal_access(db,ident,user)  # Replays still require current contact authorization.
    def execute():
        row,item=p.portal_access(db,ident,user)
        return p.respond(db,row,item,data,user)
    return c.command(db,user,request.state.request_id,f'auctions.portal.{ident}.respond',data,execute)


@portal.post('/{ident}/questions')
def ask(ident:uuid.UUID,data:s.QuestionInput,request:Request,user=Depends(require_permission('auctions.bid')),db:Session=Depends(get_db)):
    p.portal_access(db,ident,user)
    def execute():
        row,item=p.portal_access(db,ident,user)
        return p.ask(db,row,item,data,user)
    return c.command(db,user,request.state.request_id,f'auctions.portal.{ident}.question',data,execute)
