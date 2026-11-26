"""Canonical invoice-line facts shared by executive and tabular sales reporting."""
from decimal import Decimal as D
from sqlalchemy import select
from app.db.models import User
from app.masters import models as master
from app.sales.models import SalesOrder
from app.finance import models as fin

def invoiced_sales(db,user,start,end):
    def own(model,*conditions):return list(db.scalars(select(model).where(model.company_id==user.company_id,*conditions)))
    customers={str(r.id):r for r in own(master.Customer)}
    products={str(r.id):r for r in own(master.Product)}
    orders={str(r.id):r for r in own(SalesOrder)}
    territories={str(r.id):r.name for r in own(master.Territory)}
    people={str(r.id):r.full_name for r in own(User)}
    categories={str(r.id):r.name for r in own(master.ProductCategory)}
    parents={r.id:r for r in own(fin.Document,fin.Document.kind=='customer_invoice')}
    result=[]
    for doc in own(fin.Document,fin.Document.status=='posted',fin.Document.kind.in_(['customer_invoice','credit_note']),fin.Document.posted_on>=start,fin.Document.posted_on<=end):
        source=parents.get(doc.parent_id,doc) if doc.kind=='credit_note' else doc
        order=orders.get(str(source.data.get('order_id','')))
        customer=customers.get(str(doc.customer_id))
        tid=str(customer.territory_id or '') if customer else ''
        eid=str(order.executive_id) if order else ''
        cid=str(doc.customer_id or '')
        amounts=[(line.get('product_id',''),D(line['net']),line.get('uom','')) for line in doc.data.get('lines',[])]
        remainder=doc.net-sum((value for _,value,_ in amounts),D(0))
        if remainder or not amounts:amounts.append(('',remainder,''))
        for index,(pid,value,uom) in enumerate(amounts):
            product=products.get(str(pid));category=str(product.category_id or '') if product else ''
            result.append(dict(id=str(doc.id)+':'+str(index),label=doc.code,value=value*(-1 if doc.kind=='credit_note' else 1),status=doc.kind,path='/finance',
                territory_id=tid,territory=territories.get(tid,'Unassigned'),executive_id=eid,executive=people.get(eid,'Unattributed'),customer_id=cid,customer=customer.name if customer else 'Unattributed',
                product_id=str(pid),product=product.name if product else 'Delivery / unallocated',category_id=category,category=categories.get(category,'Uncategorised'),order_code=order.code if order else '',posted_on=doc.posted_on,currency=doc.currency,uom=uom))
    return result
