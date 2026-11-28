from decimal import Decimal as D
from sqlalchemy import or_,select
from . import common as p, models as m

def lookup(db,resource,user,q,page,include):
    if resource == 'receipt-lines':
        stmt = select(m.ReceiptLine).join(m.Line,m.Line.id == m.ReceiptLine.po_line_id).join(m.Document,m.Document.id == m.Line.document_id).where(m.ReceiptLine.company_id == user.company_id)
        if include:stmt = stmt.where(m.ReceiptLine.id == include)
        else:stmt = stmt.where(or_(m.Document.code.icontains(q,autoescape=True),m.Line.data['product_code'].astext.icontains(q,autoescape=True)),m.ReceiptLine.received-m.ReceiptLine.putaway > 0)
        values = []
        for r in db.scalars(stmt.order_by(m.ReceiptLine.created_at.desc(),m.ReceiptLine.id).offset((page-1)*50).limit(50)):
            from .receiving import quarantine
            damage,rejected = quarantine(db,r,'damage',user),quarantine(db,r,'rejected',user)
            if not include and not (r.received-r.damaged-r.rejected-r.putaway > 0 or damage > 0 or rejected > 0):continue
            line = p.own(db,m.Line,r.po_line_id,user);po = p.doc(db,line.document_id,user,'po')
            from app.wms.models import Operation
            grn = p.own(db,Operation,r.grn_id,user)
            values.append({'id':r.id,'code':grn.code+' / '+po.code+' / '+line.data['product_code'],
                'name':f"QC pending {r.received-r.damaged-r.accepted-r.rejected-r.hold}, hold {r.hold}, putaway {r.accepted-r.putaway}, damage {damage}, rejected {rejected} {line.data['base_uom_code']}",'is_active':True})
        return values
    if resource == 'po-lines':
        stmt = select(m.Line,m.Document).join(m.Document,m.Document.id == m.Line.document_id).where(m.Line.company_id == user.company_id,m.Document.kind == 'po',or_(m.Line.data['item_type'].astext.is_(None),m.Line.data['item_type'].astext=='stock_goods'),m.Document.status.in_(['acknowledged','in_transit','part_received']))
        stmt = stmt.where(m.Line.id == include) if include else stmt.where(or_(m.Document.code.icontains(q,autoescape=True),m.Line.data['product_code'].astext.icontains(q,autoescape=True)))
        return [{'id':r.id,'code':doc.code+' / '+r.data['product_code'],'name':f"{r.data['product_name']} · ordered {r.base_quantity} {r.data['base_uom_code']}",'is_active':True}
            for r,doc in db.execute(stmt.order_by(m.Document.created_at.desc(),m.Line.id).offset((page-1)*50).limit(50))]
    kind = 'po' if resource == 'purchase-orders' else 'asn'
    states = ('acknowledged','in_transit','part_received') if kind == 'po' else ('in_transit','part_received')
    stmt = select(m.Document).where(m.Document.company_id == user.company_id,m.Document.kind == kind,m.Document.status.in_(states))
    stmt = stmt.where(m.Document.id == include) if include else stmt.where(m.Document.code.icontains(q,autoescape=True))
    return [{'id':r.id,'code':r.code,'name':p.supplier(db,r.supplier_id,user,False).name+' · '+r.status,'is_active':True}
        for r in db.scalars(stmt.order_by(m.Document.created_at.desc(),m.Document.id).offset((page-1)*50).limit(50))]
