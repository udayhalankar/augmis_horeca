from app.approvals.service import bridge as approval_bridge
import re,uuid
from datetime import timedelta
from decimal import Decimal as D
from sqlalchemy import select,func
from app.core.security import fail
from app.db.models import utcnow
from app.admin.models import CompanySettings,FinancialYear
from app.masters import models as master
from app.masters.service import check_version
from app.sales import common as c,models as sales
from . import models as m,posting as f


def activate(db,data,user):
    if f.control(db,user,False):fail(409,'finance_already_active','Finance is already active; opening balances cannot be imported twice.')
    settings=db.get(CompanySettings,user.company_id);day=c.today(db,user)
    years=list(db.scalars(select(FinancialYear).where(FinancialYear.company_id==user.company_id,FinancialYear.start_date<=day,FinancialYear.end_date>=day)))
    if len(years)!=1 or years[0].is_closed:fail(409,'financial_year_required','Configure one open financial year containing today before activating Finance.')
    if settings.gst_enabled and (not re.fullmatch(r'[0-9]{2}[A-Z0-9]{13}',settings.gstin or '') or settings.gstin[:2]!=settings.state_code):fail(422,'issuer_tax_setup','Configure company GSTIN and its matching two-digit state code before activating GST accounting.')
    positions=list(db.scalars(select(sales.CreditPosition).where(sales.CreditPosition.company_id==user.company_id)))
    coverage=list(db.scalars(select(sales.CreditCoverage).where(sales.CreditCoverage.company_id==user.company_id)))
    coverage_map={str(r.order_id):str(r.accounted_amount) for r in coverage}
    for order in db.scalars(select(sales.SalesOrder).where(sales.SalesOrder.company_id==user.company_id,sales.SalesOrder.status.in_(['delivered','closed']))):
        if D(coverage_map.get(str(order.id),0))<order.total_amount:fail(409,'opening_reconciliation_required','Verify prior delivered orders in the existing credit-position/covered-order controls before activating Finance.')
    for row in positions:
        if row.currency!=settings.currency or (day-row.as_of_date).days>1:fail(409,'opening_position_stale','Refresh verified customer opening positions in company currency before activating Finance.')
    for order in db.scalars(select(sales.SalesOrder).where(sales.SalesOrder.company_id==user.company_id,sales.SalesOrder.status.notin_(['delivered','closed','cancelled']))):
        if D(coverage_map.get(str(order.id),0))>0:fail(409,'opening_open_order','Resolve historical coverage on undelivered orders before activating Finance, to prevent duplicate invoicing.')
    from app.logistics.models import Collection
    if db.scalar(select(Collection.id).where(Collection.company_id==user.company_id,Collection.status=='unreconciled')):fail(409,'opening_cod_review','Verify or reject pending COD collections before activating Finance; include verified collections in opening positions.')
    coverage_map['__standard_costs__']={str(p.id):str(p.standard_cost) for p in db.scalars(select(master.Product).where(master.Product.company_id==user.company_id))}
    row=m.Control(company_id=user.company_id,started_at=utcnow(),currency=settings.currency,created_by=user.id,reference=data.reference,legacy_coverage=coverage_map)
    db.add(row);db.flush()
    for position in positions:
        for suffix,amount,due in [('overdue',position.overdue,day-timedelta(days=1)),('current',position.outstanding-position.overdue,day)]:
            if not amount:continue
            opening=f.new(db,user,'opening_ar',day,customer_id=position.customer_id,amount=amount,net=amount,source_key='opening-ar:'+str(position.id)+':'+suffix,source_kind='verified_credit_position',source_id=position.id,reference=position.source_reference,due_on=due,data={'verified_as_of':str(position.as_of_date),'opening_reference':data.reference})
            post(db,opening,user)
    from app.procurement import models as procurement,common as p
    if db.scalar(select(procurement.Document.id).where(procurement.Document.company_id==user.company_id,procurement.Document.kind=='payment',procurement.Document.status=='pending_approval')):fail(409,'opening_payments_review','Approve or reject pending supplier settlements before activating Finance, then verify opening payables.')
    for source in db.scalars(select(procurement.Document).where(procurement.Document.company_id==user.company_id,procurement.Document.kind=='invoice',procurement.Document.status.in_(['approved','part_paid','paid']))):
        outstanding=source.total_amount-p.paid(db,source)
        opening=f.new(db,user,'opening_ap',day,supplier_id=source.supplier_id,amount=outstanding,net=outstanding,source_key='ap:'+str(source.id),source_kind='procurement_invoice',source_id=source.id,reference=source.reference,due_on=source.due_on,data={'original_gross':str(source.total_amount),'previous_paid':str(p.paid(db,source)),'supplier_invoice_number':source.reference,'opening_reference':data.reference})
        post(db,opening,user)
    # Recognize existing received-not-invoiced PO goods at the same activation cost
    # basis as opening stock, so later approval clears GRNI rather than inventing expense.
    grni=f.ZERO
    for po_line in db.scalars(select(procurement.Line).join(procurement.Document,procurement.Document.id==procurement.Line.document_id).where(procurement.Line.company_id==user.company_id,procurement.Document.kind=='po')):
        received=db.scalar(select(func.coalesce(func.sum(procurement.ReceiptLine.received),0)).where(procurement.ReceiptLine.company_id==user.company_id,procurement.ReceiptLine.po_line_id==po_line.id))
        invoiced=db.scalar(select(func.coalesce(func.sum(procurement.Line.base_quantity),0)).join(procurement.Document,procurement.Document.id==procurement.Line.document_id).where(procurement.Line.company_id==user.company_id,procurement.Line.source_line_id==po_line.id,procurement.Document.kind=='invoice',procurement.Document.status.in_(['approved','part_paid','paid'])))
        grni+=f.money(db,user,max(f.ZERO,received-invoiced)*f.own(db,master.Product,po_line.product_id,user).standard_cost)
    if grni:f.journal(db,user,'opening-grni',day,[f.leg('OPENING',grni),f.leg('GRNI',-grni)],data.reference,data={'basis':'Unbilled canonical PO receipts at activation standard cost'})
    from app.wms.models import Balance
    stock=f.ZERO
    for b in db.scalars(select(Balance).where(Balance.company_id==user.company_id)):
        stock+=f.money(db,user,b.quantity*f.own(db,master.Product,b.product_id,user).standard_cost)
    if stock:f.journal(db,user,'opening-stock',day,[f.leg('STOCK',stock),f.leg('OPENING',-stock)],data.reference,data={'basis':'Verified on-hand snapshot at activation; standard cost; all physical stock buckets'})
    # Dispatched goods still on vehicles remain an asset until POD/warehouse return.
    from app.logistics.models import Delivery
    from app.logistics.service import quantities
    transit=f.ZERO
    for delivery in db.scalars(select(Delivery).where(Delivery.company_id==user.company_id,Delivery.status.in_(['in_transit','arrived','partial','failed','draft','planned']))):
        order=f.own(db,sales.SalesOrder,delivery.order_id,user)
        if order.status!='dispatched':continue
        for line in quantities(db,delivery):transit+=f.money(db,user,D(line['remaining'])*f.own(db,master.Product,uuid.UUID(line['product_id']),user).standard_cost)
    for order in db.scalars(select(sales.SalesOrder).where(sales.SalesOrder.company_id==user.company_id,sales.SalesOrder.status=='dispatched',~select(Delivery.id).where(Delivery.order_id==sales.SalesOrder.id).exists())):
        for line in db.scalars(select(sales.OrderLine).where(sales.OrderLine.order_id==order.id,sales.OrderLine.company_id==user.company_id)):
            transit+=f.money(db,user,line.base_quantity*f.own(db,master.Product,line.product_id,user).standard_cost)
    if transit:f.journal(db,user,'opening-transit',day,[f.leg('TRANSIT',transit),f.leg('OPENING',-transit)],data.reference,data={'basis':'Undelivered dispatched quantities at activation, at standard cost'})
    f.event(db,user,'finance.activated',data={'reference':data.reference,'opening_stock':stock,'opening_transit':transit,'legacy_positions':len(positions)})
    return {'active':True,'started_at':row.started_at,'currency':row.currency}


def bank_create(db,data,user):
    f.control(db,user);f.exact(db,user,data.opening_balance);f.exact(db,user,data.overdraft_limit)
    if data.opening_balance < -data.overdraft_limit:fail(422,'opening_overdraft','The opening balance exceeds the approved overdraft.')
    if data.kind=='cash' and data.overdraft_limit:fail(422,'cash_overdraft','A cash account cannot have an overdraft.')
    row=m.BankAccount(company_id=user.company_id,code=data.code,name=data.name,kind=data.kind,currency=f.control(db,user).currency,account_last4=data.account_last4,overdraft_limit=data.overdraft_limit,is_active=True,version=1)
    db.add(row);db.flush()
    if data.opening_balance:
        doc=f.new(db,user,'bank_opening',bank_account_id=row.id,amount=abs(data.opening_balance),net=abs(data.opening_balance),reference=data.reference,note=data.note,source_key='bank-opening:'+str(row.id),data={'signed_balance':str(data.opening_balance)})
        f.event(db,user,'bank.opening_pending',doc)
    f.event(db,user,'bank.created',data={'bank_account_id':row.id,'reference':data.reference})
    return bank_output(db,row,user)
def bank_output(db,row,user):
    return c.encode({key:getattr(row,key) for key in ('id','code','name','kind','currency','account_last4','overdraft_limit','is_active','version')}|{'balance':f.balance(db,user,'BANK',row.id)})


def receipt(db,data,user):
    f.period(db,user,data.posted_on);f.own(db,master.Customer,data.customer_id,user);f.bank(db,data.bank_account_id,user);f.exact(db,user,data.amount)
    row=f.new(db,user,'receipt',data.posted_on,customer_id=data.customer_id,bank_account_id=data.bank_account_id,amount=data.amount,net=data.amount,reference=data.reference,note=data.note,external_key=str(data.bank_account_id)+':'+data.reference.casefold())
    f.event(db,user,'receipt.pending',row);return f.output(db,row,user)


def post(db,row,user):
    if row.status=='posted':return row
    f.period(db,user,row.posted_on)
    customer={'customer_id':row.customer_id};supplier={'supplier_id':row.supplier_id}
    bank_values={'bank_account_id':row.bank_account_id,'reconcilable':True}
    kind=row.kind;legs=[]
    if kind=='customer_invoice':legs=[f.leg('AR',row.amount,**customer),f.leg('SALES',-row.net),f.leg('GST_OUTPUT',-row.tax)]
    elif kind=='opening_ar':legs=[f.leg('AR',row.amount,**customer),f.leg('OPENING',-row.amount)]
    elif kind=='opening_ap':legs=[f.leg('OPENING',row.amount),f.leg('AP',-row.amount,**supplier)]
    elif kind=='receipt':
        legs=[f.leg('BANK' if row.bank_account_id else 'SETTLEMENT_CLEARING',row.amount,**(bank_values if row.bank_account_id else {})),f.leg('AR',-row.amount,**customer)]
    elif kind in ('credit_note','legacy_coverage'):
        legs=[f.leg('OPENING' if kind=='legacy_coverage' else 'SALES',row.net),f.leg('GST_OUTPUT',row.tax),f.leg('AR',-row.amount,**customer)]
    elif kind=='refund':legs=[f.leg('AR',row.amount,**customer),f.leg('BANK',-row.amount,**bank_values)]
    elif kind=='supplier_invoice':
        standard=D(row.data.get('standard_cost',row.net));charges=D(row.data.get('charges',0));nonstock=D(row.data.get('nonstock_net',0))
        legs=[f.leg('GRNI',standard),f.leg('VARIANCE',row.net-charges-standard-nonstock),f.leg('NONSTOCK_EXPENSE',nonstock),f.leg('FREIGHT',charges),f.leg('GST_INPUT_PENDING',row.tax),f.leg('AP',-row.amount,**supplier)]
    elif kind=='payment':legs=[f.leg('AP',row.amount,**supplier),f.leg('BANK' if row.bank_account_id else 'SETTLEMENT_CLEARING',-row.amount,**(bank_values if row.bank_account_id else {}))]
    elif kind=='debit_note':
        parent=f.own(db,m.Document,row.parent_id,user);assessment=db.scalar(select(m.TaxAssessment).where(m.TaxAssessment.document_id==parent.id))
        code='GST_INPUT' if assessment and assessment.itc_eligible else 'TAX_EXPENSE' if assessment else 'GST_INPUT_PENDING'
        legs=[f.leg('AP',row.amount,**supplier),f.leg('VARIANCE',-row.net),f.leg(code,-row.tax)]
    elif kind=='bank_opening':
        amount=D(row.data['signed_balance']);legs=[f.leg('BANK',amount,bank_account_id=row.bank_account_id),f.leg('OPENING',-amount)]
    elif kind=='transfer':legs=[f.leg('BANK',row.amount,bank_account_id=uuid.UUID(row.data['target_account_id']),reconcilable=True),f.leg('BANK',-row.amount,**bank_values)]
    elif kind=='bank_assignment':
        original=f.own(db,m.Document,row.parent_id,user);direction=D(1) if original.kind=='receipt' else D(-1)
        legs=[f.leg('BANK',row.amount*direction,**bank_values),f.leg('SETTLEMENT_CLEARING',-row.amount*direction)]
    elif kind in ('bank_charge','bank_interest'):
        direction=D(-1) if kind=='bank_charge' else D(1)
        legs=[f.leg('BANK',row.amount*direction,**bank_values),f.leg('BANK_FEES' if direction<0 else 'INTEREST',-row.amount*direction)]
    elif kind=='freight_expense':legs=[f.leg('FREIGHT',row.net),f.leg('GST_INPUT_PENDING',row.tax),f.leg('SETTLEMENT_CLEARING',-row.amount)]
    else:fail(422,'finance_kind','This accounting document cannot be posted.')
    f.finish_number(db,row,user);row.status='posted';row.version+=1
    f.journal(db,user,'document:'+str(row.id),row.posted_on,legs,row.reference or row.code,row,data={'kind':kind,'source_kind':row.source_kind,'source_id':row.source_id},check_bank=kind!='bank_opening')
    f.event(db,user,kind+'.posted',row,{'amount':row.amount,'source_id':row.source_id})
    if kind=='credit_note':
        parent=f.own(db,m.Document,row.parent_id,user);amount=min(f.available(db,row),f.outstanding(db,parent))
        if amount:f.allocate(db,user,row,parent,amount,row.reference,'auto-note:'+str(row.id))
    if kind=='refund':f.allocate(db,user,f.own(db,m.Document,row.parent_id,user),row,row.amount,row.reference,'refund:'+str(row.id))
    if kind in ('payment','debit_note'):
        parent=f.own(db,m.Document,row.parent_id,user);f.allocate(db,user,parent,row,row.amount,row.reference,'ap-settlement:'+str(row.id))
    return row


@approval_bridge('finance')
def review(db,row,data,user):
    check_version(row,data.version)
    if row.status!='pending_approval':fail(409,'finance_review_state','Review a document awaiting approval.')
    if row.created_by==user.id:fail(403,'finance_independent_review','A different authorized Finance user must approve this transaction.')
    if not data.note:fail(422,'review_note','Record the review reason and evidence.')
    row.reviewed_by=user.id
    if data.decision=='reject':row.status='rejected';row.version+=1;f.event(db,user,'document.rejected',row,{'reference':data.reference,'note':data.note})
    else:
        if row.kind=='credit_note':validate_note_balance(db,row,user)
        if row.kind=='refund':
            credit=f.own(db,m.Document,row.parent_id,user)
            if f.available(db,credit)<row.amount:fail(409,'refund_balance','Customer credit is no longer available for this refund.')
        if row.kind=='debit_note':validate_debit(db,row,user)
        if row.kind=='payment' and row.source_kind=='migration_opening_payment':validate_opening_settlement(db,row,user)
        post(db,row,user)
        if row.kind=='debit_note':
            from app.procurement import models as procurement,common as p
            if row.data.get('procurement_invoice_id') not in (None,'None'):
                original=f.own(db,procurement.Document,uuid.UUID(row.data['procurement_invoice_id']),user)
                original.status='paid' if ap_remaining(db,original)<=0 else 'part_paid';original.version+=1
        if row.kind in ('bank_charge','bank_interest'):
            from .banking import match
            from types import SimpleNamespace
            entries=list(db.scalars(select(m.Entry.id).join(m.Journal,m.Journal.id==m.Entry.journal_id).where(m.Journal.document_id==row.id,m.Entry.account_code=='BANK')))
            match(db,SimpleNamespace(bank_line_id=uuid.UUID(row.data['bank_line_id']),entry_ids=entries,reference=data.reference),user)
    return f.output(db,row,user)


def allocate_receipt(db,row,data,user):
    check_version(row,data.version)
    if row.kind not in ('receipt','credit_note'):fail(422,'customer_credit_required','Allocate a customer receipt or credit note.')
    if len({line.invoice_id for line in data.lines})!=len(data.lines):fail(422,'duplicate_allocation','Use each invoice once.')
    for index,line in enumerate(data.lines):
        invoice=f.own(db,m.Document,line.invoice_id,user)
        if invoice.kind not in ('customer_invoice','opening_ar'):fail(422,'invoice_required','Select an outstanding customer invoice/opening balance.')
        f.allocate(db,user,row,invoice,line.amount,data.reference,str(data.command_id)+':'+str(index))
    return f.output(db,row,user)


def credited_base(line,original):
    # Older notes copied the full invoice base_quantity even for a partial
    # invoice-UOM credit. Preserve those immutable facts and derive their
    # actual credited base quantity from the original invoice ratio.
    if line.get('quantity_basis')=='base':return D(line['base_quantity'])
    return D(line['quantity'])*D(original.get('base_quantity',original['quantity']))/D(original['quantity'])

def credit_note(db,data,user):
    invoice=f.own(db,m.Document,data.invoice_id,user)
    if invoice.kind!='customer_invoice' or invoice.status!='posted':fail(409,'credit_invoice','Credit a posted customer invoice.')
    if not data.note:fail(422,'credit_reason','Record the commercial/return reason; stock returns are recorded through WMS.')
    source={line['key']:line for line in invoice.data['lines']};lines=[]
    if len({line.line_key for line in data.lines})!=len(data.lines):fail(422,'duplicate_credit_line','Use each original invoice line once.')
    for value in data.lines:
        original=source.get(value.line_key)
        if not original:fail(422,'credit_line','Select a line from the original invoice.')
        quantity=value.quantity
        if value.base_quantity is not None:
            if not original.get('product_id') or not D(original.get('base_quantity','0')):fail(422,'credit_base_quantity','This invoice line has no product base quantity.')
            product=f.own(db,master.Product,__import__('uuid').UUID(original['product_id']),user)
            from app.wms.service import precision
            precision(db,product,value.base_quantity)
            quantity=value.base_quantity*D(original['quantity'])/D(original['base_quantity'])
        uom=db.scalar(select(master.Uom).where(master.Uom.company_id==user.company_id,master.Uom.code==original.get('uom')))
        if value.base_quantity is None and uom and quantity!=quantity.quantize(D(1).scaleb(-uom.decimal_places)):fail(422,'credit_quantity_precision','Use the original invoice UOM quantity precision.')
        previous=[line for doc in db.scalars(select(m.Document).where(m.Document.company_id==user.company_id,m.Document.parent_id==invoice.id,m.Document.kind=='credit_note',m.Document.status.in_(['posted','pending_approval']))) for line in doc.data['lines'] if line['key']==value.line_key]
        last=(value.base_quantity+sum((credited_base(line,original) for line in previous),f.ZERO)==D(original['base_quantity'])) if value.base_quantity is not None else quantity+sum((D(line['quantity']) for line in previous),f.ZERO)==D(original['quantity'])
        net=D(original['net'])-sum((D(line['net']) for line in previous),f.ZERO) if last else f.money(db,user,D(original['net'])*quantity/D(original['quantity']))
        tax=D(original['tax'])-sum((D(line['tax']) for line in previous),f.ZERO) if last else f.money(db,user,D(original['tax'])*quantity/D(original['quantity']))
        base_quantity=value.base_quantity if value.base_quantity is not None else quantity*D(original.get('base_quantity',original['quantity']))/D(original['quantity'])
        lines.append({**original,'quantity':str(quantity),'base_quantity':str(base_quantity),'quantity_basis':'base' if value.base_quantity is not None else 'invoice','net':str(net),'tax':str(tax)})
    net=sum((D(line['net']) for line in lines),f.ZERO);tax=sum((D(line['tax']) for line in lines),f.ZERO)
    row=f.new(db,user,'credit_note',parent_id=invoice.id,customer_id=invoice.customer_id,net=net,tax=tax,amount=net+tax,reference=data.reference,note=data.note,
        data={**invoice.data,'lines':lines,'original_invoice_code':invoice.code,'original_invoice_date':str(invoice.posted_on),'tax_split':f.tax_split(db,user,tax,invoice.data.get('place_of_supply'),invoice.data.get('company',{}).get('state_code'))})
    validate_note_balance(db,row,user);f.event(db,user,'credit_note.pending',row);return f.output(db,row,user)

def validate_note_balance(db,row,user):
    parent=f.own(db,m.Document,row.parent_id,user);base={line['key']:line for line in parent.data['lines']}
    others=list(db.scalars(select(m.Document).where(m.Document.company_id==user.company_id,m.Document.parent_id==parent.id,m.Document.kind=='credit_note',m.Document.status.in_(['posted','pending_approval']),m.Document.id!=row.id)))
    for line in row.data['lines']:
        prior=[otherline for other in others for otherline in other.data['lines'] if otherline['key']==line['key']]
        original=base[line['key']]
        exceeds_quantity=credited_base(line,original)+sum((credited_base(old,original) for old in prior),f.ZERO)>D(original.get('base_quantity',original['quantity']))
        if exceeds_quantity or D(line['net'])+sum((D(old['net']) for old in prior),f.ZERO)>D(base[line['key']]['net']) or D(line['tax'])+sum((D(old['tax']) for old in prior),f.ZERO)>D(base[line['key']]['tax']):fail(409,'credit_exceeds_invoice','Posted and pending credit notes already use this invoice line balance.')


def refund(db,data,user):
    credit=f.own(db,m.Document,data.credit_id,user);f.bank(db,data.bank_account_id,user);f.exact(db,user,data.amount);f.period(db,user,data.posted_on)
    pending=db.scalar(select(func.coalesce(func.sum(m.Document.amount),0)).where(m.Document.company_id==user.company_id,m.Document.kind=='refund',m.Document.parent_id==credit.id,m.Document.status=='pending_approval'))
    if credit.kind not in ('receipt','credit_note') or credit.status!='posted' or data.amount>f.available(db,credit)-pending:fail(409,'refund_credit','Refund only available, unallocated customer credit.')
    if not data.note:fail(422,'refund_reason','Record the refund reason and completed bank/cash evidence.')
    row=f.new(db,user,'refund',data.posted_on,parent_id=credit.id,customer_id=credit.customer_id,bank_account_id=data.bank_account_id,amount=data.amount,net=data.amount,reference=data.reference,note=data.note,external_key=str(data.bank_account_id)+':'+data.reference.casefold())
    f.event(db,user,'refund.pending',row);return f.output(db,row,user)


def ap_adjustment(db,invoice_id,include_pending=False):
    states=['posted','pending_approval'] if include_pending else ['posted']
    return db.scalar(select(func.coalesce(func.sum(m.Document.amount),0)).where(m.Document.company_id==invoice_id.company_id,m.Document.kind=='debit_note',m.Document.source_id==invoice_id.id,m.Document.status.in_(states)))
def ap_remaining(db,invoice,include_pending=False):
    from app.procurement.common import paid
    return max(f.ZERO,invoice.total_amount-paid(db,invoice,include_pending)-ap_adjustment(db,invoice,include_pending))

def debit_note(db,data,user):
    invoice=f.own(db,m.Document,data.invoice_id,user)
    if invoice.kind not in ('supplier_invoice','opening_ap') or invoice.status!='posted':fail(409,'debit_invoice','Use the existing posted supplier invoice/opening payable.')
    f.exact(db,user,data.amount);f.exact(db,user,data.tax)
    if not data.note:fail(422,'debit_reason','Record the supplier credit-note/dispute reason and evidence reference.')
    row=f.new(db,user,'debit_note',parent_id=invoice.id,supplier_id=invoice.supplier_id,net=data.amount,tax=data.tax,amount=data.amount+data.tax,reference=data.reference,note=data.note,source_id=invoice.source_id,source_kind='supplier_credit_note',external_key=str(invoice.supplier_id)+':'+data.reference.casefold(),data={'supplier':invoice.data.get('supplier',{}),'procurement_invoice_id':str(invoice.source_id),'original_invoice_code':invoice.code,'original_external_reference':invoice.reference,'place_of_supply':invoice.data.get('place_of_supply')})
    validate_debit(db,row,user);f.event(db,user,'debit_note.pending',row);return f.output(db,row,user)

def validate_debit(db,row,user):
    parent=f.own(db,m.Document,row.parent_id,user)
    others=list(db.scalars(select(m.Document).where(m.Document.company_id==user.company_id,m.Document.parent_id==parent.id,m.Document.kind=='debit_note',m.Document.status.in_(['posted','pending_approval']),m.Document.id!=row.id)))
    if row.net+sum((r.net for r in others),f.ZERO)>parent.net or row.tax+sum((r.tax for r in others),f.ZERO)>parent.tax:fail(409,'debit_amount','Supplier credit exceeds the invoice taxable/tax balance.')
    if parent.source_kind=='migration_opening_ap':
        validate_opening_settlement(db,row,user);return
    from app.procurement.models import Document
    original=f.own(db,Document,uuid.UUID(row.data['procurement_invoice_id']),user)
    if row.amount>ap_remaining(db,original,True)+ (row.amount if row.status=='pending_approval' else 0):fail(409,'debit_payable_balance','Pending payments and debit notes already cover the supplier invoice.')

def validate_opening_settlement(db,row,user):
    parent=f.own(db,m.Document,row.parent_id,user)
    if parent.kind!='opening_ap' or parent.source_kind!='migration_opening_ap' or parent.status!='posted':fail(409,'opening_payable','Select a posted imported opening payable.')
    pending=db.scalar(select(func.coalesce(func.sum(m.Document.amount),0)).where(m.Document.company_id==user.company_id,m.Document.parent_id==parent.id,m.Document.kind.in_(['payment','debit_note']),m.Document.status=='pending_approval',m.Document.id!=row.id))
    if row.amount>f.available(db,parent)-pending:fail(409,'opening_payable_balance','Pending settlements and notes already cover the available opening payable.')

def opening_payment(db,data,user):
    parent=f.own(db,m.Document,data.invoice_id,user);f.bank(db,data.bank_account_id,user);f.period(db,user,data.paid_on);f.exact(db,user,data.amount)
    row=f.new(db,user,'payment',data.paid_on,parent_id=parent.id,supplier_id=parent.supplier_id,bank_account_id=data.bank_account_id,amount=data.amount,net=data.amount,reference=data.reference,note=data.note,source_kind='migration_opening_payment',external_key=str(data.bank_account_id)+':'+data.reference.casefold())
    validate_opening_settlement(db,row,user);f.event(db,user,'opening_payment.pending',row);return f.output(db,row,user)


def payment(db,data,user):
    from app.procurement import schemas as ps,purchasing as p
    f.bank(db,data.bank_account_id,user);f.period(db,user,data.paid_on)
    payload=ps.Payment(**data.model_dump(exclude={'bank_account_id'}));result=p.payment(db,payload,user)
    db.add(m.PaymentFunding(company_id=user.company_id,payment_id=uuid.UUID(result['id']),bank_account_id=data.bank_account_id));db.flush()
    return result

def payment_review(db,ident,data,user):
    from app.procurement import models as procurement,purchasing as p,schemas as ps
    row=f.own(db,procurement.Document,ident,user)
    if row.kind!='payment':fail(404,'payment_unavailable','This payment voucher is unavailable.')
    result=p.review(db,row,ps.Decision(command_id=data.command_id,version=data.version,decision=data.decision,note=data.note or data.reference),user)
    from .integration import sync
    sync(db,user);return result


def tax_review(db,row,data,user):
    check_version(row,data.version)
    if data.place_of_supply not in {str(i).zfill(2) for i in range(1,39)}|{'97'}:fail(422,'gst_state','Use a valid Indian GST state/territory code.')
    if db.scalar(select(m.TaxAssessment.id).where(m.TaxAssessment.document_id==row.id)):fail(409,'tax_already_verified','This document tax classification has already been verified.')
    settings=db.get(CompanySettings,user.company_id)
    if row.kind=='customer_invoice':
        if row.status!='pending_tax':fail(409,'tax_review_state','Select an invoice awaiting tax verification.')
        if not settings.gst_enabled or not re.fullmatch(r'[0-9]{2}[A-Z0-9]{13}',settings.gstin or '') or settings.gstin[:2]!=settings.state_code:fail(422,'issuer_tax_setup','Complete issuer GSTIN/state configuration first.')
        lines=[{**line,'hsn_sac':line.get('hsn_sac') or (f.own(db,master.Product,uuid.UUID(line['product_id']),user).hsn_sac if line.get('product_id') else '')} for line in row.data['lines']]
        if any(not line.get('hsn_sac') for line in lines):fail(409,'missing_hsn','Complete HSN/SAC in the relevant product masters, then verify this pending invoice again.')
        row.data={**row.data,'lines':lines,'company':{**row.data['company'],'gstin':settings.gstin,'state_code':settings.state_code}}
        row.data={**row.data,'place_of_supply':data.place_of_supply,'tax_split':f.tax_split(db,user,row.tax,data.place_of_supply),'issue':''};post(db,row,user)
    elif row.kind in ('supplier_invoice','freight_expense') and row.status=='posted':
        # Debit notes posted before verification already reversed pending input tax.
        notes=list(db.scalars(select(m.Document).where(m.Document.company_id==user.company_id,m.Document.parent_id==row.id,m.Document.kind=='debit_note',m.Document.status=='posted')))
        amount=row.tax-sum((r.tax for r in notes),f.ZERO)
        f.journal(db,user,'tax:'+str(row.id),c.today(db,user),[f.leg('GST_INPUT' if data.itc_eligible else 'TAX_EXPENSE',amount),f.leg('GST_INPUT_PENDING',-amount)],data.reference,row,data={'assessment_of':row.id,'eligible':data.itc_eligible})
    else:fail(409,'tax_review_state','Verify a pending customer invoice or posted purchase/freight invoice.')
    db.add(m.TaxAssessment(company_id=user.company_id,document_id=row.id,place_of_supply=data.place_of_supply,itc_eligible=data.itc_eligible,actor_id=user.id,reference=data.reference));db.flush()
    f.event(db,user,'tax.verified',row,{'place_of_supply':data.place_of_supply,'itc_eligible':data.itc_eligible,'reference':data.reference});return f.output(db,row,user)


def credit_control(db,data,user):
    f.control(db,user);subject=f.own(db,master.Customer,data.customer_id,user);check_version(subject,data.version);f.exact(db,user,data.credit_limit)
    from app.approvals.service import guard_master_change
    guard_master_change(db,subject,'credit_limit',data.credit_limit)
    before={'credit_limit':subject.credit_limit,'status':subject.status,'version':subject.version}
    subject.credit_limit=data.credit_limit;subject.status=data.status;subject.version+=1;db.flush()
    f.event(db,user,'customer.credit_control',data={'customer_id':subject.id,'before':before,'after':{'credit_limit':subject.credit_limit,'status':subject.status,'version':subject.version},'reference':data.reference,'note':data.note})
    return c.encode({'id':subject.id,'version':subject.version,'credit_limit':subject.credit_limit,'status':subject.status})
