import uuid
from decimal import Decimal as D
from sqlalchemy import select, func
from app.admin.models import CompanySettings
from app.core.security import fail
from app.db.models import User, utcnow
from app.masters import models as master
from app.masters.service import allocate_number, check_version, company_record
from app.pricing.engine import round_to
from app.sales import common as c
from . import models as m

ZERO = D(0)
VOID = ('cancelled','rejected','supplier_rejected')
INVOICE_CLAIM = ('matched','approved','part_paid','paid')

def own(db,model,ident,user):return company_record(db,model,ident,user.company_id)
def doc(db,ident,user,kind=None):
    row = own(db,m.Document,ident,user)
    if kind and row.kind != kind:fail(404,'procurement_document_unavailable','This procurement document is unavailable.')
    return row
def rows(db,item):return list(db.scalars(select(m.Line).where(m.Line.company_id == item.company_id,m.Line.document_id == item.id).order_by(m.Line.created_at,m.Line.id)))
def settings(db,user):return db.get(CompanySettings,user.company_id)
def money(db,user,value):return round_to(D(value),settings(db,user).tax_rounding_places)
def day(db,user):return c.today(db,user)
def supplier(db,ident,user,active=True,new_business=False):
    row = own(db,master.Supplier,ident,user)
    if active and (not row.is_active or row.status != 'approved'):fail(409,'supplier_not_approved','Use an active approved supplier.')
    if active and new_business:
        from app.onboarding.service import require_eligible
        require_eligible(db,row)
    return row
def product(db,ident,user):
    row=own(db,master.Product,ident,user)
    if not row.is_active or not row.in_catalogue or row.catalogue_status!='approved' or not row.procurement_eligible:
        fail(409,'procurement_item_ineligible','Use an active, approved procurement catalogue item.')
    return row

def line_product(db,row,user):
    """A non-stock purchase carries its approved specification, never a dummy SKU."""
    if row.product_id:return product(db,row.product_id,user)
    from types import SimpleNamespace
    data=row.data
    if data.get('item_type') not in ('non_stock_goods','service'):
        fail(409,'canonical_item_required','Map stock-controlled ad hoc goods to an approved canonical item before requisition/sourcing.')
    uom=row.uom_id if hasattr(row,'uom_id') else None
    return SimpleNamespace(id=None,code=data.get('product_code','NON-CATALOGUE'),name=data.get('product_name',data.get('description','Non-catalogue purchase')),uom_id=uom,purchase_uom_id=uom,conversion_factor=D(1),gst_rate=D(str(data.get('gst_rate',0))),item_type=data['item_type'])

def precision(db,uom,qty):
    if qty != qty.quantize(D(1).scaleb(-uom.decimal_places)):fail(422,'procurement_quantity_precision','Use the selected UOM decimal precision.')
def note(data):
    if not data.note:fail(422,'procurement_reason_required','Record the supporting reason or review evidence.')
def event(db,user,item,action,note='',data=None,receipt=None):
    db.add(m.Event(company_id=user.company_id,document_id=item.id if item else None,receipt_line_id=receipt.id if receipt else None,
        actor_id=user.id,action=action,note=note,data=c.encode(data or {})))
    if item and action=='po.approved':
        db.flush()
        from app.business_events.service import emit
        emit(db,user,'po.approved','purchase_order',item.id,{'reference':item.code},f'po-approved:{item.id}:{item.version}')
def new(db,user,kind,data,parent=None,supplier_id=None,warehouse_id=None,status='draft',reference='',external_key=None):
    prefix = {'requisition':'PURCHASE_REQUISITION','rfq':'RFQ','quotation':'SUPPLIER_QUOTATION','award':'AWARD','po':'PO','asn':'ASN','invoice':'SUPPLIER_INVOICE','payment':'SUPPLIER_PAYMENT'}[kind]
    short = {'requisition':'PR','quotation':'SQ','award':'AW','invoice':'PINV','payment':'PAY'}.get(kind)
    row = m.Document(company_id=user.company_id,kind=kind,code=allocate_number(db,user.company_id,prefix,short),status=status,parent_id=parent.id if parent else None,
        supplier_id=supplier_id or (parent.supplier_id if parent else None),warehouse_id=warehouse_id or (parent.warehouse_id if parent else None),
        created_by=user.id,note=data.note,reference=reference,currency=settings(db,user).currency,external_key=external_key,data={})
    db.add(row);db.flush();return row
def line(db,user,item,p,uom,qty,factor,source=None,requirement=None,unit_price=ZERO,discount=ZERO,tax=ZERO):
    base = qty*factor; precision(db,uom,qty);precision(db,own(db,master.Uom,p.uom_id,user),base)
    if base > D('999999999999999999'):fail(422,'procurement_quantity_limit','The base quantity exceeds the supported procurement limit.')
    net = money(db,user,qty*unit_price*(1-discount/100));tax_amount = money(db,user,net*tax/100)
    if net+tax_amount > D('99999999999999999999'):fail(422,'procurement_amount_limit','This line exceeds the supported commercial amount limit.')
    row = m.Line(company_id=user.company_id,document_id=item.id,source_line_id=source.id if source else None,requirement_id=requirement.id if requirement else None,
        product_id=p.id,uom_id=uom.id,base_uom_id=p.uom_id,quantity=qty,base_quantity=base,factor=factor,unit_price=unit_price,
        discount_percent=discount,tax_rate=tax,net_amount=net,tax_amount=tax_amount,
        data={**{key:value for key,value in (source.data if source else requirement.data if requirement else {}).items() if key in ('description','item_type','category_id','service_scope','gst_rate','hsn_sac')},'product_code':p.code,'product_name':p.name,'uom_code':uom.code,'base_uom_code':own(db,master.Uom,p.uom_id,user).code,'item_type':p.item_type})
    db.add(row);db.flush();return row
def copy_lines(db,item,target,user):
    for src in rows(db,item):
        p = line_product(db,src,user)
        if p.uom_id != src.base_uom_id:fail(409,'procurement_uom_changed','The product base UOM changed after this offer.')
        row = line(db,user,target,p,own(db,master.Uom,src.uom_id,user),src.quantity,src.factor,source=src,
            unit_price=src.unit_price,discount=src.discount_percent,tax=src.tax_rate)
        row.data = dict(src.data)
def history(db,item,user):
    return [{'id':e.id,'action':e.action,'note':e.note,'actor_name':own(db,User,e.actor_id,user).full_name,'created_at':e.created_at,'data':e.data}
        for e in db.scalars(select(m.Event).where(m.Event.company_id == user.company_id,m.Event.document_id == item.id).order_by(m.Event.created_at,m.Event.id))]
def output(db,item,user,portal=False):
    data = dict(item.data)
    if portal:
        allowed = {'supplier_reference','valid_until','delivery_on','lead_time_days','minimum_order_quantity','payment_term_id','payment_term_name',
            'freight','other_charges','charges_tax_rate','charges_tax','net_amount','tax_amount','landed_cost','closes_on','terms','required_on','ship_to',
            'supplier_snapshot','company_snapshot','warehouse_name','promised_delivery_on','dispatch_on','estimated_arrival','carrier','tracking_reference','location','invoice_date',
            'declared_total','match_status','payment_balance','paid_on','method','evidence_reference','amount','published_at'}
        data = {k:v for k,v in data.items() if k in allowed}
        if item.kind == 'invoice' and 'match_result' in item.data:
            data['match_result'] = {key:item.data['match_result'][key] for key in ('matched','reasons')}
    result = {'id':item.id,'code':item.code,'kind':item.kind,'status':item.status,'version':item.version,'parent_id':item.parent_id,
        'supplier_id':item.supplier_id,'supplier_name':supplier(db,item.supplier_id,user,False).name if item.supplier_id else None,
        'warehouse_id':item.warehouse_id,'warehouse_name':own(db,master.Warehouse,item.warehouse_id,user).name if item.warehouse_id else None,
        'currency':item.currency,'total_amount':item.total_amount,'due_on':item.due_on,'reference':item.reference,
        'data':data,'created_at':item.created_at,'updated_at':item.updated_at,
        'lines':[{**{k:getattr(r,k) for k in ('id','source_line_id','requirement_id','product_id','uom_id','base_uom_id','quantity','base_quantity','factor','unit_price','discount_percent','tax_rate','net_amount','tax_amount')},**r.data} for r in rows(db,item)]}
    if portal:
        for row in result['lines']:
            # The supplier sees its own offer/PO lines, never internal demand IDs.
            row.pop('requirement_id',None)
        if item.kind == 'rfq':
            for row in result['lines']:
                for key in ('source_line_id','unit_price','net_amount','tax_amount','discount_percent'):row.pop(key,None)
        if item.kind == 'payment':result['reference'] = item.reference
    else:result.update(created_by=item.created_by,reviewed_by=item.reviewed_by,note=item.note,history=history(db,item,user))
    return c.encode(result)
def finish(db,item,user,action,data):
    item.version += 1;db.flush();event(db,user,item,action,data.note,{'status':item.status,'snapshot':output(db,item,user) | {'history':[]}});db.flush()
    if item.warehouse_id and not db.info.get('replenishing'):
        from app.wms.service import refresh_requirements
        refresh_requirements(db,user,item.warehouse_id)
        from .service_coverage import evaluate_company
        evaluate_company(db,user,warehouse_id=item.warehouse_id)
    return output(db,item,user)
def independent(item,user):
    if item.created_by == user.id:fail(403,'procurement_self_approval','A different authorized person must review this document.')
def children(db,item,kind,active=True):
    stmt = select(m.Document).where(m.Document.company_id == item.company_id,m.Document.parent_id == item.id,m.Document.kind == kind)
    if active:stmt = stmt.where(m.Document.status.notin_(VOID))
    return list(db.scalars(stmt.order_by(m.Document.created_at,m.Document.id)))
def identity(db,user,writing=False):
    if not c.permitted(user,'srm.portal'):fail(403,'supplier_login_required','Sign in with a supplier account.')
    access = db.scalar(select(m.SupplierAccess).where(m.SupplierAccess.company_id == user.company_id,m.SupplierAccess.user_id == user.id,m.SupplierAccess.is_active))
    if not access:fail(403,'supplier_account_unlinked','An administrator must link this login to your supplier account.')
    return supplier(db,access.supplier_id,user,writing)
def portal_doc(db,ident,user,kind=None,writing=False):
    subject = identity(db,user,writing);item = doc(db,ident,user,kind)
    if item.kind == 'rfq':
        found = db.scalar(select(m.Invitation.id).where(m.Invitation.company_id == user.company_id,m.Invitation.rfq_id == item.id,m.Invitation.supplier_id == subject.id))
        if not found or item.status == 'draft':fail(404,'supplier_document_unavailable','This document is unavailable in your supplier account.')
    elif item.supplier_id != subject.id:fail(404,'supplier_document_unavailable','This document is unavailable in your supplier account.')
    return item
def paid(db,item,include_pending=False):
    states = ('posted','pending_approval') if include_pending else ('posted',)
    return db.scalar(select(func.coalesce(func.sum(m.Document.total_amount),0)).where(m.Document.company_id == item.company_id,
        m.Document.kind == 'payment',m.Document.parent_id == item.id,m.Document.status.in_(states)))
