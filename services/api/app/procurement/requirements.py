"""Procurement owns net replenishment requirements, including stock-origin demand."""
from decimal import Decimal
from sqlalchemy import select
from app.masters.service import company_record
from app.masters import models as master
from .models import Requirement

def current(db,user,warehouse_id,product_id):
    return db.scalar(select(Requirement).where(Requirement.company_id==user.company_id,Requirement.source_key==f'stock:{warehouse_id}:{product_id}'))

def reconcile_stock(db,user,warehouse_id,product_id,quantity):
    product=company_record(db,master.Product,product_id,user.company_id);company_record(db,master.Warehouse,warehouse_id,user.company_id)
    quantity=Decimal(str(quantity));row=current(db,user,warehouse_id,product_id)
    if quantity<0:raise ValueError('Negative replenishment')
    if row:
        if row.quantity!=quantity or row.status!=('open' if quantity else 'resolved'):
            row.quantity=quantity;row.status='open' if quantity else 'resolved';row.version+=1
    elif quantity:
        row=Requirement(company_id=user.company_id,product_id=product_id,warehouse_id=warehouse_id,uom_id=product.uom_id,source_key=f'stock:{warehouse_id}:{product_id}',reason='reorder_or_shortage',quantity=quantity,status='open');db.add(row)
    db.flush();return {'requirement_id':str(row.id) if row else None,'quantity':str(quantity),'status':row.status if row else 'no_requirement'}
