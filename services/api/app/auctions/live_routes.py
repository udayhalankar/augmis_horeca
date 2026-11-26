import uuid
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.db.session import get_db
from . import schemas as s, live

router=APIRouter(tags=['Live auctions'])


@router.get('/api/v1/auctions/{ident}/live')
def buyer(ident:uuid.UUID,user=Depends(require_permission('auctions.view')),db:Session=Depends(get_db)):
    return live.get_room(db,user,ident,True)


@router.post('/api/v1/auctions/{ident}/control')
def control(ident:uuid.UUID,data:s.LiveControl,request:Request,user=Depends(require_permission('auctions.manage')),db:Session=Depends(get_db)):
    return live.control(db,user,ident,data,request.state.request_id)


@router.get('/api/v1/supplier/auctions/{ident}/room',dependencies=[Depends(require_permission('srm.portal'))])
def supplier(ident:uuid.UUID,user=Depends(require_permission('auctions.bid')),db:Session=Depends(get_db)):
    return live.get_room(db,user,ident)


@router.post('/api/v1/supplier/auctions/{ident}/bids',dependencies=[Depends(require_permission('srm.portal'))])
def submit(ident:uuid.UUID,data:s.BidInput,request:Request,user=Depends(require_permission('auctions.bid')),db:Session=Depends(get_db)):
    return live.submit(db,user,ident,data,request.state.request_id)
