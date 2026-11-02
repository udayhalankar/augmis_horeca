"""Party-facing Finance projections with server-bound customer/supplier identities."""
import uuid
from datetime import date
from fastapi import APIRouter,Depends,Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.db.models import User
from app.db.session import get_db
from app.core.security import fail
from app.sales import common as c
from . import models as m,posting as f,reports as r
from .routes import csv_response,invoice_html
router=APIRouter(prefix='/api/v1',tags=['Party finance statements'])

def customer_invoices(db,user,customer_id,order_id=None):
    stmt=r.rows(db,user).where(m.Document.customer_id==customer_id,m.Document.status=='posted',m.Document.kind.in_(['customer_invoice','credit_note']))
    if order_id:stmt=stmt.where(m.Document.data['order_id'].astext==str(order_id))
    return c.encode([{'id':d.id,'code':d.code,'kind':d.kind,'posted_on':d.posted_on,'due_on':d.due_on,'amount':d.amount,'outstanding':f.outstanding(db,d) if d.kind=='customer_invoice' else f.available(db,d),'currency':d.currency} for d in db.scalars(stmt.order_by(m.Document.posted_on.desc(),m.Document.code))])

@router.get('/portal/finance/invoices/{ident}/print')
def customer_invoice(ident:uuid.UUID,user:User=Depends(require_permission('commerce.customer')),db:Session=Depends(get_db)):
    from app.commerce.service import identity
    _,subject,_=identity(db,user);row=f.own(db,m.Document,ident,user)
    if row.customer_id!=subject.id:fail(404,'customer_invoice_unavailable','This invoice is unavailable.')
    return invoice_html(db,row,user)

@router.get('/portal/finance/statement')
def customer_statement(starts_on:date,ends_on:date,format:str=Query(default='csv',pattern='^(csv|json)$'),user:User=Depends(require_permission('commerce.customer')),db:Session=Depends(get_db)):
    from app.commerce.service import identity
    _,subject,_=identity(db,user);f.control(db,user)
    report=r.statement(db,user,subject.id,'ar',starts_on,ends_on)
    return report if format=='json' else csv_response(report['items'],'customer-statement.csv')

@router.get('/supplier/finance/statement')
def supplier_statement(starts_on:date,ends_on:date,format:str=Query(default='csv',pattern='^(csv|json)$'),user:User=Depends(require_permission('srm.portal')),db:Session=Depends(get_db)):
    from app.procurement.common import identity
    subject=identity(db,user);f.control(db,user);report=r.statement(db,user,subject.id,'ap',starts_on,ends_on)
    return report if format=='json' else csv_response(report['items'],'supplier-statement.csv')
