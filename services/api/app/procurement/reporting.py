from decimal import Decimal as D
from sqlalchemy import select
from app.core.security import fail
from app.db.models import User
from app.masters import models as master
from app.masters.service import check_version
from app.sales import common as c
from app.wms import models as stock
from . import common as p, models as m


def save_access(db,data,user):
    person = p.own(db,User,data.user_id,user);subject = p.supplier(db,data.supplier_id,user,False)
    if not c.permitted(person,'srm.portal'):fail(422,'supplier_role_required','Assign the built-in Supplier role to this login first.')
    row = db.scalar(select(m.SupplierAccess).where(m.SupplierAccess.company_id == user.company_id,m.SupplierAccess.user_id == person.id))
    if row:
        check_version(row,data.version)
        if row.supplier_id != subject.id:fail(409,'supplier_link_immutable','A login cannot change supplier identity. Provision a separate login.')
        row.version += 1
    else:
        if data.version is not None:fail(409,'supplier_access_changed','Reload this supplier access record.')
        row = m.SupplierAccess(company_id=user.company_id,user_id=person.id,supplier_id=subject.id);db.add(row)
    row.is_active = data.is_active;db.flush()
    return {'id':str(row.id),'version':row.version,'supplier_id':str(row.supplier_id),'user_id':str(row.user_id),'is_active':row.is_active}


def performance(db,user,supplier_id=None):
    stmt = select(master.Supplier).where(master.Supplier.company_id == user.company_id)
    if supplier_id:stmt = stmt.where(master.Supplier.id == supplier_id)
    result = []
    for supplier in db.scalars(stmt.order_by(master.Supplier.name)):
        pos = list(db.scalars(select(m.Document).where(m.Document.company_id == user.company_id,m.Document.kind == 'po',m.Document.supplier_id == supplier.id,
            m.Document.status.notin_(('draft','pending_approval',*p.VOID)))))
        inspections = [];completed = [];ontime = 0;overdue = 0
        for po in pos:
            ids = [r.id for r in p.rows(db,po)]
            receipts = list(db.scalars(select(m.ReceiptLine).where(m.ReceiptLine.company_id == user.company_id,m.ReceiptLine.po_line_id.in_(ids))))
            inspections.extend(receipts)
            if po.status == 'received':
                completed.append(po)
                last = max((p.own(db,stock.Operation,r.grn_id,user).created_at for r in receipts),default=None)
                from zoneinfo import ZoneInfo
                dates=[last.astimezone(ZoneInfo(p.settings(db,user).timezone)).date()] if last else []
                dates.extend(row.accepted_on for row in db.scalars(select(m.NonStockAcceptance).where(m.NonStockAcceptance.company_id==user.company_id,m.NonStockAcceptance.po_line_id.in_(ids))))
                if dates and max(dates)<=po.due_on:ontime+=1
            elif po.due_on < p.day(db,user):overdue += 1
        inspected = [r for r in inspections if r.received > 0 and r.received == r.damaged+r.accepted+r.rejected and not r.hold]
        passed = sum(r.accepted == r.received for r in inspected)
        rejected = sum(r.damaged+r.rejected > 0 for r in inspections if r.received > 0)
        invoices = list(db.scalars(select(m.Document).where(m.Document.company_id == user.company_id,m.Document.kind == 'invoice',m.Document.supplier_id == supplier.id,m.Document.status.notin_(p.VOID))))
        variance = D(0)
        for invoice in invoices:
            for line in p.rows(db,invoice):
                src = p.own(db,m.Line,line.source_line_id,user)
                variance += line.net_amount-p.money(db,user,line.quantity*src.unit_price*(1-src.discount_percent/100))
        approved = [r for r in invoices if r.status in ('approved','part_paid','paid')]
        result.append({'supplier_id':supplier.id,'supplier_code':supplier.code,'supplier_name':supplier.name,'purchase_orders':len(pos),
            'fully_received_orders':len(completed),'on_time_delivery_percent':D(ontime)*100/len(completed) if completed else None,
            'overdue_open_orders':overdue,'quality_receipt_line_pass_percent':D(passed)*100/len(inspected) if inspected else None,
            'receipt_lines_with_rejection':rejected,'inspected_receipt_lines':len(inspected),'quality_pending_receipt_lines':len(inspections)-len(inspected),
            'price_variance_amount':variance,'approved_invoice_amount':sum((r.total_amount for r in approved),D(0)),
            'paid_amount':sum((p.paid(db,r) for r in approved),D(0)),'currency':p.settings(db,user).currency})
    return c.encode(result)
