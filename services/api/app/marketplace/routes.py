import uuid
from datetime import date, datetime
from decimal import Decimal
from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from pydantic import Field
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.db.session import get_db
from app.masters.schemas import Input
from app.sales import common as c
from . import service as v

customer_user = require_permission('commerce.customer')
portal = APIRouter(prefix='/api/v1/portal/marketplace', tags=['Customer auctions'])
staff = APIRouter(prefix='/api/v1/marketplace', tags=['Customer auctions'])


class Custom(Input):
    name: str = Field(min_length=3, max_length=200)
    length: Decimal | None = Field(default=None, gt=0, le=1000000)
    width: Decimal | None = Field(default=None, gt=0, le=1000000)
    height: Decimal | None = Field(default=None, gt=0, le=1000000)
    dimension_unit: str = Field(default='mm', max_length=4)
    weight: str = Field(default='', max_length=60)
    material: str = Field(default='', max_length=200)
    colour: str = Field(default='', max_length=100)
    finish: str = Field(default='', max_length=200)
    specifications: str = Field(min_length=20, max_length=4000)


class RequestInput(Input):
    command_id: uuid.UUID
    category_id: uuid.UUID
    allow_parent: bool = False
    product_id: uuid.UUID | None = None
    custom: Custom | None = None
    specifications: str = Field(default='', max_length=4000)
    quantity: Decimal = Field(gt=0, le=Decimal('100000000'))
    uom_id: uuid.UUID | None = None
    address_id: str | None = Field(default=None, max_length=40)
    required_on: date
    budget: Decimal = Field(gt=0, le=Decimal('1000000000'))
    step_percent: Decimal | None = Field(default=None, gt=0, le=50)
    floor_percent: Decimal | None = Field(default=None, gt=0, lt=100)
    opens_at: datetime | None = None
    duration_minutes: int = Field(default=60, ge=1, le=10080)


class Versioned(Input):
    command_id: uuid.UUID
    version: int = Field(ge=1)


@portal.get('/options')
def options(user=Depends(customer_user), db: Session = Depends(get_db)):
    return v.options(db, user)


@portal.get('/products')
def products(category_id: uuid.UUID, user=Depends(customer_user), db: Session = Depends(get_db)):
    return v.products(db, user, category_id)


@portal.get('/requests')
def mine(page: int = Query(default=1, ge=1), user=Depends(customer_user), db: Session = Depends(get_db)):
    return v.mine(db, user, page)


@portal.post('/requests')
def create(data: RequestInput, request: Request, user=Depends(customer_user), db: Session = Depends(get_db)):
    return c.command(db, user, request.state.request_id, 'marketplace.request.create', data, lambda: v.create(db, user, data))


@portal.get('/requests/{ident}')
def one(ident: uuid.UUID, user=Depends(customer_user), db: Session = Depends(get_db)):
    return v.output(db, v.own(db, user, ident), user)


@portal.post('/requests/{ident}/pay')
def pay(ident: uuid.UUID, data: Versioned, request: Request, user=Depends(customer_user), db: Session = Depends(get_db)):
    return c.command(db, user, request.state.request_id, f'marketplace.request.{ident}.pay', data, lambda: v.pay_fee(db, user, ident, data))


@portal.post('/requests/{ident}/cancel')
def cancel(ident: uuid.UUID, data: Versioned, request: Request, user=Depends(customer_user), db: Session = Depends(get_db)):
    return c.command(db, user, request.state.request_id, f'marketplace.request.{ident}.cancel', data, lambda: v.cancel(db, user, ident, data))


@portal.post('/requests/{ident}/files')
async def upload(ident: uuid.UUID, file: UploadFile = File(), user=Depends(customer_user), db: Session = Depends(get_db)):
    c.lock(db, user)
    data = await file.read(10 * 1024 * 1024 + 1); await file.close()
    result = v.attach(db, user, ident, file.filename, data); db.commit()
    return result


@portal.get('/requests/{ident}/files/{file_id}')
def download(ident: uuid.UUID, file_id: uuid.UUID, user=Depends(customer_user), db: Session = Depends(get_db)):
    from app.commerce.routes import stored_file
    return stored_file(v.file_for(db, user, ident, file_id))


@staff.get('/requests')
def staff_list(page: int = Query(default=1, ge=1), user=Depends(require_permission('auctions.view')), db: Session = Depends(get_db)):
    return v.staff_list(db, user, page)
