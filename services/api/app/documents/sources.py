"""Business record authorization is always checked in addition to document grants."""
import uuid
from fastapi import HTTPException
from sqlalchemy import select
from app.core.security import fail
from app.masters.service import company_record
from app.sales import common as c
from app.masters import models as master

TYPES={'purchase_requirement':('Purchase Requirement','/procurement'),'requisition':('Purchase Requisition','/procurement'),'customer':('Customer','/masters/customers'),'supplier':('Supplier','/masters/suppliers'),
 'quotation':('Quotation','/sales'),'so':('Sales Order','/sales'),'rfq':('RFQ','/procurement'),'po':('Purchase Order','/procurement'),
 'grn':('GRN','/wms'),'invoice':('Finance Invoice','/finance'),'supplier_invoice':('Supplier Invoice','/procurement'),'supplier_quotation':('Supplier Quotation','/procurement'),
 'pod':('POD / Delivery','/logistics'),'rma':('RMA','/service'),'product':('Product','/masters/products'),
 'supplier_application':('Supplier Application','/onboarding'),'expense':('Sales Expense','/crm'),
 'customer_case':('Customer Case','/service'),'packaging_enquiry':('Packaging Enquiry','/commerce'),'auction':('Reverse Auction','/auctions')}

def external(user):return any(c.permitted(user,p) for p in ('commerce.customer','srm.portal')) or (c.permitted(user,'logistics.drive') and not c.permitted(user,'logistics.all.view'))

def source(db,kind,ident,user,write=False):
    from app.sales import models as sales
    from app.procurement import models as pm, common as procurement
    from app.wms.models import Operation
    from app.finance.models import Document as Invoice
    from app.logistics.models import Delivery
    from app.customer_service import models as sm
    from app.onboarding.models import Application
    from app.crm.models import Expense
    from app.commerce.models import PackagingEnquiry
    from app.auctions.models import Auction
    models={'purchase_requirement':pm.Requirement,'requisition':pm.Document,'customer':master.Customer,'supplier':master.Supplier,'product':master.Product,'quotation':sales.Quotation,'so':sales.SalesOrder,
        'rfq':pm.Document,'po':pm.Document,'supplier_invoice':pm.Document,'supplier_quotation':pm.Document,'grn':Operation,'invoice':Invoice,'pod':Delivery,
        'rma':sm.Rma,'supplier_application':Application,'expense':Expense,'customer_case':sm.Case,'packaging_enquiry':PackagingEnquiry,'auction':Auction}
    if kind not in models:fail(404,'document_source','Unknown document record type.')
    row=company_record(db,models[kind],uuid.UUID(str(ident)),user.company_id)
    def permission(code):
        if not c.permitted(user,code):fail(404,'document_source','This related record is unavailable.')
    if write and external(user):fail(403,'document_write','Use the source portal to submit externally controlled evidence.')
    if kind=='auction':
        if not write and c.permitted(user,'srm.portal'):
            from app.auctions.participants import current_access
            current_access(db,row.id,user)
        else:
            permission('auctions.write' if write else 'auctions.view')
            if write:
                from app.auctions.service import may_edit
                if row.status!='draft' or not may_edit(row,user):fail(409,'auction_attachments_frozen','Published specifications and attachments require a controlled draft revision.')
    elif kind in ('customer','supplier','product'):
        if not write and external(user):
            if kind=='customer':
                from app.commerce.service import identity
                if identity(db,user)[1].id!=row.id:fail(404,'document_source','This customer is unavailable.')
            elif kind=='supplier':
                if procurement.identity(db,user).id!=row.id:fail(404,'document_source','This supplier is unavailable.')
            else:fail(404,'document_source','Product documents are managed internally.')
        else:
            permission(f'masters.{kind+"s"}.{"manage" if write else "view"}')
            if kind=='customer' and c.permitted(user,'sales.write') and not c.all_access(user) and row.sales_executive_id!=user.id:fail(404,'document_source','This customer is not assigned to you.')
    elif kind in ('purchase_requirement','requisition'):
        permission('srm.write' if write else 'srm.internal')
        if kind=='requisition' and row.kind!='requisition':fail(404,'document_source','This is not a requisition.')
    elif kind in ('quotation','so'):
        if not write and c.permitted(user,'commerce.customer'):
            from app.commerce.service import identity
            if row.customer_id!=identity(db,user)[1].id or (kind=='quotation' and row.status not in ('approved','converted')):fail(404,'document_source','This sales record is unavailable.')
        else:
            permission('sales.write' if write else 'sales.view');c.document(db,models[kind],row.id,user)
    elif kind in ('rfq','po','supplier_invoice','supplier_quotation'):
        expected={'rfq':'rfq','po':'po','supplier_invoice':'invoice','supplier_quotation':'quotation'}[kind]
        if row.kind!=expected:fail(404,'document_source','The related record has a different type.')
        if not write and c.permitted(user,'srm.portal'):
            procurement.portal_doc(db,row.id,user,expected)
            if row.kind=='po' and row.status in ('draft','pending_approval','rejected'):fail(404,'document_source','This order is not published.')
        else:permission(('srm.invoice.write' if kind=='supplier_invoice' else 'srm.write') if write else 'srm.internal')
    elif kind=='grn':
        permission('wms.receive' if write else 'wms.view')
        if row.kind!='receiving':fail(404,'document_source','Choose a goods receipt.')
    elif kind=='invoice':
        if row.kind not in ('customer_invoice','supplier_invoice','opening_ar','opening_ap'):fail(404,'document_source','Choose a customer or supplier invoice.')
        if not write and c.permitted(user,'commerce.customer'):
            from app.commerce.service import identity
            if row.customer_id!=identity(db,user)[1].id or row.status!='posted':fail(404,'document_source','This invoice is unavailable.')
        elif not write and c.permitted(user,'srm.portal'):
            if row.supplier_id!=procurement.identity(db,user).id or row.status!='posted':fail(404,'document_source','This invoice is unavailable.')
        else:permission('finance.manage' if write else 'finance.view')
    elif kind=='pod':
        if not write and c.permitted(user,'commerce.customer'):
            from app.commerce.service import identity
            order=db.get(sales.SalesOrder,row.order_id)
            if order.customer_id!=identity(db,user)[1].id:fail(404,'document_source','This delivery is unavailable.')
        else:
            from app.logistics.service import delivery
            permission('logistics.manage' if write else 'logistics.view');delivery(db,row.id,user)
    elif kind in ('rma','customer_case'):
        from app.customer_service.service import case
        case_row=case(db,row.case_id if kind=='rma' else row.id,user)
        if write:
            permission('service.write')
            if case_row.status=='closed':fail(409,'case_closed','Closed case evidence cannot change.')
    elif kind=='supplier_application':
        permission('onboarding.verify' if write else 'onboarding.view')
    elif kind=='expense':
        from app.crm.service import get
        permission('crm.write' if write else 'crm.view');get(db,Expense,row.id,user)
        if write and (row.executive_id!=user.id or row.status not in ('draft','rejected')):fail(409,'expense_locked','Use the claimant draft expense evidence workflow.')
    elif kind=='packaging_enquiry':
        if not write and c.permitted(user,'commerce.customer'):
            from app.commerce.service import own_enquiry
            own_enquiry(db,user,row.id)
        else:permission('commerce.enquiries.manage')
    return row

def readable(db,kind,ident,user,write=False):
    try:return source(db,kind,ident,user,write)
    except HTTPException:return None

def info(db,kind,ident,user):
    row=source(db,kind,ident,user)
    return describe(row,kind)

def describe(row,kind):
    return {'entity_type':kind,'id':str(row.id),'code':getattr(row,'code',getattr(row,'reference','')),
        'name':getattr(row,'name',getattr(row,'title',getattr(row,'description',getattr(row,'code',TYPES[kind][0])))), 'path':TYPES[kind][1]}

def model_for(kind):
    from app.auctions.models import Auction
    from app.sales import models as s
    from app.procurement.models import Document as P, Requirement
    from app.wms.models import Operation
    from app.finance.models import Document as F
    from app.logistics.models import Delivery
    from app.customer_service.models import Rma,Case
    from app.onboarding.models import Application
    from app.crm.models import Expense
    from app.commerce.models import PackagingEnquiry
    return {'purchase_requirement':Requirement,'requisition':P,'customer':master.Customer,'supplier':master.Supplier,'product':master.Product,'quotation':s.Quotation,'so':s.SalesOrder,
        'rfq':P,'po':P,'supplier_invoice':P,'supplier_quotation':P,'grn':Operation,'invoice':F,'pod':Delivery,'rma':Rma,
        'supplier_application':Application,'expense':Expense,'customer_case':Case,'packaging_enquiry':PackagingEnquiry,'auction':Auction}.get(kind)
