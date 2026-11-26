from app.approvals.service import bridge as approval_bridge
import hashlib
import secrets
import uuid
from datetime import timedelta
from decimal import Decimal as D
from sqlalchemy import select, func
from app.core.security import fail
from app.core.config import get_settings
from app.db.models import User, utcnow
from app.masters import models as master
from app.masters.service import company_record,check_version,allocate_number,cipher
from app.sales import common as c,models as sales
from app.logistics import models as logistics
from app.wms import service as w
from . import models as m,notifications

CATEGORIES=('wrong_item','short_delivery','damage','quality','billing','late_delivery')
DEFAULT_SLA={key:{'response_hours':4 if key in ('damage','quality') else 8,'resolution_hours':48 if key!='quality' else 72} for key in CATEGORIES}

def internal(user):return c.permitted(user,'service.view')
def can_comment(user):return not internal(user) or any(c.permitted(user,key) for key in ('service.write','service.warehouse','service.approve'))
def access(db,user):
    if internal(user):return None
    from app.commerce.service import identity
    return identity(db,user)[1].id
def own(db,model,ident,user):return company_record(db,model,ident,user.company_id)
def case(db,ident,user):
    row=own(db,m.Case,ident,user);customer=access(db,user)
    if customer and row.customer_id!=customer:fail(404,'case_unavailable','This case is unavailable.')
    return row
def order(db,ident,user):
    row=own(db,sales.SalesOrder,ident,user);customer=access(db,user)
    if customer and row.customer_id!=customer:fail(404,'order_unavailable','Select an order from your business account.')
    if row.status in ('draft','cancelled'):fail(409,'order_not_confirmed','Select a confirmed, non-cancelled order.')
    return row
def policy(db,user):
    row=db.get(m.Policy,user.company_id)
    return {'version':row.version if row else 1,'categories':row.data if row else DEFAULT_SLA,'clock':'elapsed_hours','pause_while_awaiting_customer':False}
def save_policy(db,data,user):
    row=db.get(m.Policy,user.company_id)
    if row:check_version(row,data.version);row.version+=1;row.data=c.encode(data.categories)
    else:
        if data.version!=1:fail(409,'version_conflict','Reload the SLA policy.')
        row=m.Policy(company_id=user.company_id,version=2,data=c.encode(data.categories));db.add(row)
    db.flush();return policy(db,user)

def delivered(db,row):
    delivery=db.scalar(select(logistics.Delivery).where(logistics.Delivery.company_id==row.company_id,logistics.Delivery.order_id==row.id))
    quantities={}
    if delivery:
        for attempt in db.scalars(select(logistics.Attempt).where(logistics.Attempt.company_id==row.company_id,logistics.Attempt.delivery_id==delivery.id)):
            for line in attempt.lines:
                key=line['order_line_id'];quantities[key]=quantities.get(key,D(0))+D(str(line['quantity']))
    elif row.status in ('delivered','closed'):
        # Legacy evidenced delivery is canonical only after its completed sales handoff.
        for line in db.scalars(select(sales.OrderLine).where(sales.OrderLine.company_id==row.company_id,sales.OrderLine.order_id==row.id)):
            quantities[str(line.id)]=line.base_quantity
    return quantities

def order_output(db,row,user):
    quantities=delivered(db,row);subject=own(db,master.Customer,row.customer_id,user)
    lines=list(db.scalars(select(sales.OrderLine).where(sales.OrderLine.company_id==user.company_id,sales.OrderLine.order_id==row.id).order_by(sales.OrderLine.line_number)))
    from app.finance.models import Document
    invoices=list(db.scalars(select(Document).where(Document.company_id==user.company_id,Document.kind=='customer_invoice',Document.data['order_id'].astext==str(row.id))))
    return c.encode({'id':row.id,'code':row.code,'status':row.status,'customer_id':subject.id,'customer':subject.name,
        'total':row.total_amount,'currency':row.currency,'delivery':row.snapshot.get('delivery',{}),'reference':row.input_data.get('customer_reference',''),
        'invoices':[{'id':r.id,'code':r.code,'status':r.status,'amount':r.amount} for r in invoices],
        'lines':[{'id':l.id,'product_id':l.product_id,'code':l.snapshot['product_code'],'name':l.snapshot['product_name'],
            'quantity':l.quantity,'uom':own(db,master.Uom,l.uom_id,user).code,'base_quantity':l.base_quantity,
            'base_uom':own(db,master.Uom,l.base_uom_id,user).code,'delivered':quantities.get(str(l.id),D(0)),
            'net':l.snapshot['net_amount'],'tax':l.snapshot['tax_amount']} for l in lines]})

def event(db,row,user,kind,message,public=True,data=None,tracking_url=None):
    e=m.Event(company_id=row.company_id,case_id=row.id,actor_id=user.id if user else None,kind=kind,message=message,public=public,data=c.encode(data or {}))
    db.add(e);db.flush();notifications.queue(db,row,e,tracking_url)
    if user and kind=='return_inspected':
        from app.business_events.service import emit
        ret=rma(db,row)
        emit(db,user,'rma.accepted','customer_return',ret.id,{'case_id':row.id,'receipt_id':data['receipt_id'],'inspection_result':data['inspection']['result'],'reference':ret.code},'rma-accepted:'+str(e.id))
    return e

def create(db,data,user):
    source=order(db,data.order_id,user);context=order_output(db,source,user);items={l['id']:l for l in context['lines']}
    if len({l.order_line_id for l in data.lines})!=len(data.lines):fail(422,'duplicate_case_line','Use each affected order item once.')
    lines=[]
    for value in data.lines:
        line=items.get(str(value.order_line_id))
        if not line:fail(422,'wrong_order_item','Select affected items from the selected order.')
        p=own(db,master.Product,uuid.UUID(line['product_id']),user);w.precision(db,p,value.quantity)
        if value.quantity>D(line['base_quantity']):fail(422,'case_quantity','Affected quantity cannot exceed the ordered base quantity.')
        if data.category=='wrong_item' and not value.received_description:fail(422,'wrong_item_description','Describe the item actually received.')
        lines.append({**line,'quantity':str(value.quantity),'issue':value.issue,'received_description':value.received_description})
    now=utcnow();sla=policy(db,user)['categories'][data.category];factor={'normal':1,'high':0.5,'urgent':0.25}[data.priority]
    token=secrets.token_urlsafe(32)
    row=m.Case(company_id=user.company_id,code='CASE-'+uuid.uuid4().hex[:12].upper(),order_id=source.id,customer_id=source.customer_id,created_by=user.id,
        category=data.category,priority=data.priority,subject=data.subject,description=data.description,complainant=data.complainant,email=str(data.email).lower(),phone=data.phone,
        lines=lines,resolution={'requested':data.requested_resolution},tracking_hash=hashlib.sha256(token.encode()).hexdigest(),
        response_due=now+timedelta(hours=sla['response_hours']*factor),resolution_due=now+timedelta(hours=sla['resolution_hours']*factor))
    db.add(row);db.flush()
    url=get_settings().frontend_base_url.rstrip('/')+'/support/track#'+str(row.id)+':'+token
    event(db,row,user,'submitted','Your complaint has been registered. Our service team will review the order and affected items.',tracking_url=url)
    # The receipt link is only returned to its authenticated creator and stored encrypted in the notification.
    return {**output(db,row,user),'tracking_url':url}

def rma(db,row):return db.scalar(select(m.Rma).where(m.Rma.company_id==row.company_id,m.Rma.case_id==row.id))
def output(db,row,user=None,public=False):
    public=public or (user is not None and not internal(user));now=utcnow();ret=rma(db,row)
    history=list(db.scalars(select(m.Event).where(m.Event.case_id==row.id,m.Event.company_id==row.company_id).order_by(m.Event.created_at,m.Event.id)))
    files=list(db.scalars(select(m.Attachment).where(m.Attachment.case_id==row.id,m.Attachment.company_id==row.company_id)))
    resolution={**row.resolution}
    from app.finance.models import Document
    for key in ('credit_note_id','refund_id'):
        if resolution.get(key):
            doc=db.get(Document,uuid.UUID(resolution[key]));resolution[key.replace('_id','_status')]=doc.status if doc else 'missing'
            if doc:resolution[key.replace('_id','_code')]=doc.code
    if resolution.get('replacement_order_id'):
        so=db.get(sales.SalesOrder,uuid.UUID(resolution['replacement_order_id']));resolution['replacement_status']=so.status if so else 'missing'
    return_lines=ret.lines if ret else []
    if public:
        resolution={key:value for key,value in resolution.items() if key in ('requested','kind','message','credit_note_code','credit_note_status','refund_code','refund_status','replacement_order_code','replacement_status','replacement_total')}
        names={line['id']:line for line in row.lines}
        return_lines=[{'order_line_id':line['order_line_id'],'product_id':line['product_id'],'quantity':line['quantity'],
            'product_code':line.get('product_code',names.get(line['order_line_id'],{}).get('code','')),
            'product_name':line.get('product_name',names.get(line['order_line_id'],{}).get('name','')),
            'base_uom':line.get('base_uom',names.get(line['order_line_id'],{}).get('base_uom','')),
            'receipts':[{'id':r['id'],'quantity':r['quantity'],'reference':'Return receipt',
                'inspection':{'result':r['inspection']['result'],'findings':'','reference':''} if r['inspection'] else None,
                'dispositions':[{'kind':d['kind'],'quantity':d['quantity'],'reference':'','supplier_id':None} for d in r['dispositions']]} for r in line['receipts']]} for line in return_lines]
    result={key:getattr(row,key) for key in ('id','code','order_id','customer_id','category','priority','subject','description','complainant','status','version','response_due','resolution_due','responded_at','closed_at','created_at','lines')}
    result.update(resolution=resolution,response_breached=(row.responded_at or now)>row.response_due,resolution_breached=(row.closed_at or now)>row.resolution_due,
        history=[{'id':e.id,'kind':e.kind,'message':e.message,'public':e.public,'created_at':e.created_at,'data':{} if public else e.data} for e in history if not public or e.public],
        attachments=[{'id':f.id,'filename':f.filename,'content_type':f.content_type} for f in files],
        rma=({'id':ret.id,'code':ret.code,'version':ret.version,'status':ret.status,'lines':return_lines} if ret else None))
    if not public:
        result.update(email=row.email,phone=row.phone,assigned_to=row.assigned_to,created_by=row.created_by,root_cause=row.root_cause,
            notifications=[{'id':n.id,'recipient':n.recipient,'status':n.status,'attempts':n.attempts,'last_error':n.last_error,'submitted_at':n.submitted_at} for n in db.scalars(select(m.Notification).where(m.Notification.case_id==row.id))])
    return c.encode(result)

def active(row,data):
    check_version(row,data.version)
    if row.status=='closed':fail(409,'case_closed','This case is closed; create a new linked-order complaint for a new issue.')
def update(db,row,data,user):
    active(row,data)
    if data.assigned_to:
        person=own(db,User,data.assigned_to,user)
        if not person.is_active or not c.permitted(person,'service.write'):fail(422,'invalid_service_agent','Assign an active customer service agent.')
    row.assigned_to=data.assigned_to;row.status=data.status;row.version+=1
    if data.public and not row.responded_at:row.responded_at=utcnow()
    event(db,row,user,'status_updated',data.message,data.public,{'assigned_to':data.assigned_to,'status':data.status});return output(db,row,user)
def comment(db,row,data,user):
    if not can_comment(user):fail(403,'permission_denied','A read-only service role cannot add case messages.')
    active(row,data);public=data.public if internal(user) else True;row.version+=1
    if public and internal(user) and not row.responded_at:row.responded_at=utcnow()
    event(db,row,user,'message',data.message,public);return output(db,row,user)

def authorize(db,row,data,user):
    active(row,data)
    if rma(db,row):fail(409,'rma_exists','This case already has a return authorization.')
    if row.category in ('short_delivery','late_delivery','billing'):fail(409,'return_not_applicable','This category does not authorize physical returns; investigate and resolve the service/billing issue.')
    source=own(db,sales.SalesOrder,row.order_id,user);quantities=delivered(db,source);claimed={l['id']:l for l in row.lines};lines=[]
    if len({l.order_line_id for l in data.lines})!=len(data.lines):fail(422,'duplicate_return_line','Use each order item once.')
    for val in data.lines:
        original=claimed.get(str(val.order_line_id))
        if not original or val.quantity>D(original['quantity']):fail(422,'return_case_item','Return only affected quantities recorded in this case.')
        prior=D(0)
        for other in db.scalars(select(m.Rma).where(m.Rma.company_id==user.company_id,m.Rma.status!='rejected')):
            prior+=sum((D(l['quantity']) for l in other.lines if l['order_line_id']==str(val.order_line_id)),D(0))
        if prior+val.quantity>quantities.get(str(val.order_line_id),D(0)):fail(409,'return_exceeds_delivery','Existing authorizations already use the delivered quantity. Review earlier cases.')
        product_id=val.actual_product_id or uuid.UUID(original['product_id'])
        if row.category!='wrong_item' and str(product_id)!=original['product_id']:fail(422,'return_product','Use the original SKU for this complaint category.')
        if row.category=='wrong_item' and not val.actual_product_id:fail(422,'identify_return_product','Identify the actual received SKU before authorizing a wrong-item return.')
        p=w.product(db,product_id,user,active=False);w.precision(db,p,val.quantity)
        if str(product_id)!=original['product_id'] and p.uom_id!=own(db,sales.OrderLine,val.order_line_id,user).base_uom_id:fail(422,'return_uom','Wrong-item returns require compatible base UOMs; review mixed-UOM evidence with the warehouse first.')
        lines.append({'order_line_id':str(val.order_line_id),'product_id':str(product_id),'product_code':p.code,'product_name':p.name,
            'base_uom':own(db,master.Uom,p.uom_id,user).code,'quantity':str(val.quantity),'receipts':[]})
    ret=m.Rma(company_id=user.company_id,case_id=row.id,code=allocate_number(db,user.company_id,'RMA'),created_by=user.id,reference=data.reference,lines=lines)
    db.add(ret);row.version+=1;db.flush();event(db,row,user,'return_requested','A return authorization has been requested for independent review.');return output(db,row,user)

@approval_bridge('rma')
def review(db,row,data,user):
    ret=rma(db,row)
    if not ret:fail(404,'rma_missing','Create a return authorization first.')
    check_version(ret,data.version)
    if row.status=='closed' or ret.status!='pending_approval':fail(409,'rma_review_state','Review a pending return authorization.')
    if ret.created_by==user.id:fail(403,'self_approval','Another authorized manager must review this return.')
    ret.status='approved' if data.decision=='approve' else 'rejected';ret.approved_by=user.id;ret.version+=1;row.version+=1
    if ret.status=='approved':row.status='awaiting_return'
    event(db,row,user,'return_'+ret.status,'Return authorization '+ret.status+'. '+data.reference);return output(db,row,user)

def return_state(db,row,data):
    ret=rma(db,row)
    if not ret:fail(404,'rma_missing','This case has no return authorization.')
    check_version(ret,data.version)
    if ret.status!='approved' or row.status=='closed':fail(409,'return_state','An approved, open return authorization is required.')
    return ret
def stock_op(db,row,ret,user,kind,data,product_id,cost):
    kind='supplier' if kind=='supplier_return' else kind
    op=w.operation(db,user,'customer-return-'+kind,data,reference=ret.code)
    op.data={**op.data,'case_id':str(row.id),'rma_id':str(ret.id),'product_id':str(product_id),'unit_cost':str(cost)};return op
def receive(db,row,data,user):
    ret=return_state(db,row,data);lines=c.encode(ret.lines);line=next((l for l in lines if l['order_line_id']==str(data.order_line_id)),None)
    if not line:fail(422,'return_line','Select an authorized return line.')
    if sum((D(r['quantity']) for r in line['receipts']),D(0))+data.quantity>D(line['quantity']):fail(409,'return_receipt_cap','Receipt exceeds the unreceived authorized quantity.')
    p=w.product(db,uuid.UUID(line['product_id']),user,active=False);b=w.location(db,data.bin_id,user,{'returns','hold'});w.precision(db,p,data.quantity)
    from app.finance.integration import unit_cost
    from app.finance.posting import control
    so=own(db,sales.SalesOrder,row.order_id,user)
    cost=unit_cost(db,user,so.code,p.id) if control(db,user,False) else p.standard_cost
    op=stock_op(db,row,ret,user,'receive',data,p.id,cost)
    original=own(db,sales.OrderLine,data.order_line_id,user)
    if original.product_id!=p.id:op.data={**op.data,'return_counter':'VARIANCE'}
    w.post(db,user,op,p,b,'hold',data.quantity)
    receipt={'id':str(uuid.uuid4()),'quantity':str(data.quantity),'bin_id':str(b.id),'operation_id':str(op.id),'unit_cost':str(cost),'reference':data.reference,'inspection':None,'dispositions':[]}
    line['receipts'].append(receipt);ret.lines=lines;ret.version+=1;row.version+=1
    event(db,row,user,'return_received','Returned goods have been received into warehouse hold for inspection.',data={'receipt':receipt});return output(db,row,user)
def find_receipt(ret,ident):
    lines=c.encode(ret.lines)
    for line in lines:
        for receipt in line['receipts']:
            if receipt['id']==str(ident):return lines,line,receipt
    fail(404,'receipt_unavailable','Select a receipt belonging to this RMA.')
def inspect(db,row,data,user):
    ret=return_state(db,row,data);lines,line,receipt=find_receipt(ret,data.receipt_id)
    if receipt['inspection']:fail(409,'already_inspected','This receipt already has an immutable inspection.')
    receipt['inspection']={'result':data.result,'findings':data.findings,'reference':data.reference,'actor_id':str(user.id),'at':utcnow().isoformat()}
    ret.lines=lines;ret.version+=1;row.version+=1;event(db,row,user,'return_inspected','Return inspection completed: '+data.result.replace('_',' ')+'.',data={'receipt_id':receipt['id'],'inspection':receipt['inspection']});return output(db,row,user)
def disposition(db,row,data,user):
    ret=return_state(db,row,data);lines,line,receipt=find_receipt(ret,data.receipt_id)
    if not receipt['inspection']:fail(409,'inspection_required','Inspect this receipt before selecting a disposition.')
    if data.quantity+sum((D(d['quantity']) for d in receipt['dispositions']),D(0))>D(receipt['quantity']):fail(409,'disposition_cap','Disposition exceeds the undisposed receipt quantity.')
    if data.disposition in ('scrap','supplier_return') and not (c.permitted(user,'service.approve') or c.permitted(user,'service.disposition.approve')):fail(403,'disposal_approval','An authorized service or operations manager must approve evidenced scrap or supplier dispatch.')
    if data.disposition=='restock' and receipt['inspection']['result']!='accepted':fail(409,'unsafe_restock','Only inspection-accepted goods can return to saleable stock.')
    if data.disposition=='hold':
        receipt['hold_reason']={'reference':data.reference,'note':data.note,'quantity':str(data.quantity)}
        ret.lines=lines;ret.version+=1;row.version+=1
        event(db,row,user,'return_on_hold','Returned goods remain in warehouse hold pending further investigation.',data={'receipt_id':receipt['id'],'reference':data.reference})
        return output(db,row,user)
    p=w.product(db,uuid.UUID(line['product_id']),user,active=data.disposition=='restock');source=w.location(db,uuid.UUID(receipt['bin_id']),user,{'returns','hold'});w.precision(db,p,data.quantity)
    op=stock_op(db,row,ret,user,data.disposition,data,p.id,D(receipt['unit_cost']))
    if data.disposition=='restock':
        if not data.target_bin_id:fail(422,'restock_bin','Choose a storage bin for accepted returns.')
        target=w.location(db,data.target_bin_id,user,{'storage'})
        if target.warehouse_id!=source.warehouse_id:fail(422,'restock_warehouse','Restock in this return warehouse, then use the normal warehouse transfer workflow.')
        w.shift(db,user,op,p,source,'hold',target,'available',data.quantity)
        w.refresh_requirements(db,user,target.warehouse_id,p.id)
    else:
        if data.disposition=='supplier_return':
            if not data.supplier_id:fail(422,'supplier_required','Select the supplier receiving these goods and record dispatch evidence.')
            supplier=own(db,master.Supplier,data.supplier_id,user)
            if supplier.status!='approved':fail(409,'supplier_not_approved','Select an approved supplier.')
        w.post(db,user,op,p,source,'hold',-data.quantity)
    receipt['dispositions'].append({'kind':data.disposition,'quantity':str(data.quantity),'operation_id':str(op.id),'reference':data.reference,'supplier_id':str(data.supplier_id) if data.supplier_id else None})
    ret.lines=lines;ret.version+=1;row.version+=1;event(db,row,user,'return_disposition','Return disposition recorded: '+data.disposition.replace('_',' ')+'.',data={'receipt_id':receipt['id'],'operation_id':op.id});return output(db,row,user)

def return_complete(db,row,require_all=True):
    ret=rma(db,row)
    if not ret or ret.status=='rejected':return not require_all
    if ret.status!='approved':return False
    claimed={l['id']:D(l['quantity']) for l in row.lines}
    for line in ret.lines:
        received=sum((D(r['quantity']) for r in line['receipts']),D(0))
        if received!=D(line['quantity']):return False
        if require_all and received!=claimed.get(line['order_line_id']):return False
        if any(not r['inspection'] or sum((D(d['quantity']) for d in r['dispositions']),D(0))!=D(r['quantity']) for r in line['receipts']):return False
    return not require_all or {l['order_line_id'] for l in ret.lines}==set(claimed)

def resolve(db,row,data,user):
    active(row,data)
    if row.resolution.get('kind'):fail(409,'resolution_exists','This case already has a resolution chain. Complete its linked transactions before closure.')
    if data.kind!='investigation' and row.category in ('damage','quality','wrong_item') and not return_complete(db,row):fail(409,'return_incomplete','Receive, inspect and dispose all affected goods before a financial/replacement resolution.')
    if user.id==row.created_by and data.kind!='investigation':fail(403,'resolution_independent','Another authorized manager must initiate this financial resolution.')
    resolution={**row.resolution,'kind':data.kind,'message':data.message,'reference':data.reference,'approved_by':str(user.id)}
    if data.kind!='investigation':
        from app.finance import models as fm,schemas as fs,service as fv
        if not data.invoice_id:fail(422,'invoice_required','Select the original order invoice to credit.')
        invoice=own(db,fm.Document,data.invoice_id,user)
        if invoice.customer_id!=row.customer_id or invoice.data.get('order_id')!=str(row.order_id):fail(422,'wrong_case_invoice','Select the invoice for this case order and customer.')
        credit=fv.credit_note(db,fs.CreditNote(command_id=data.command_id,invoice_id=invoice.id,reference=data.reference,note=f'{row.code}: {data.message}',
            lines=[fs.NoteLine(line_key=l['id'],base_quantity=D(l['quantity'])) for l in row.lines]),user)
        resolution.update(credit_note_id=credit['id'],credit_note_code=credit['code'])
        if data.kind=='replacement':
            # Canonical draft SO uses shared current pricing and normal credit/commercial approvals.
            # Original invoice is credited; never silently create a second free goods ledger.
            if not c.permitted(user,'sales.manage'):fail(403,'replacement_sales_authority','A sales manager must create the linked replacement order.')
            from app.sales import schemas as ss,documents
            source=own(db,sales.SalesOrder,row.order_id,user);values={k:v for k,v in source.input_data.items() if k in ss.DocumentData.model_fields}
            originals={str(l.id):l for l in db.scalars(select(sales.OrderLine).where(sales.OrderLine.order_id==source.id,sales.OrderLine.company_id==user.company_id))}
            replacement_lines=[]
            for line in row.lines:
                original=originals[line['id']]
                replacement_lines.append({'product_id':str(original.product_id),'uom_id':str(original.base_uom_id),'quantity':line['quantity']})
            values.update(source='manual',executive_id=None,opportunity_id=None,lines=replacement_lines,delivery_date=None,delivery_charge=0,notes=f'Replacement for {row.code}; original invoice credited. Current agreed prices apply.',customer_reference=row.code)
            replacement=documents.create_order(db,ss.OrderInput(**values,command_id=data.command_id,source_reference='service:'+str(row.id)),user)
            resolution.update(replacement_order_id=replacement['id'],replacement_order_code=replacement['code'],replacement_total=replacement['total_amount'] if 'total_amount' in replacement else replacement['snapshot']['total_amount'])
    row.root_cause=data.root_cause;row.resolution=c.encode(resolution);row.status='resolution_pending';row.version+=1
    if not row.responded_at:row.responded_at=utcnow()
    event(db,row,user,'resolution_proposed',data.message,data={'resolution':resolution});return output(db,row,user)

def link_refund(db,row,data,user):
    active(row,data)
    if row.resolution.get('kind')!='refund':fail(409,'refund_resolution','This case is not awaiting a refund.')
    from app.finance.models import Document
    doc=own(db,Document,data.refund_id,user)
    if doc.kind!='refund' or str(doc.parent_id)!=row.resolution.get('credit_note_id') or doc.customer_id!=row.customer_id or doc.status!='posted':fail(422,'refund_link','Link the posted refund funded by this case credit note.')
    credit=own(db,Document,doc.parent_id,user)
    from app.finance.posting import available
    if available(db,credit):fail(409,'refund_amount','Complete the refund or allocate the remaining case credit before linking and closing.')
    refunds=list(db.scalars(select(Document).where(Document.company_id==user.company_id,Document.parent_id==credit.id,Document.kind=='refund',Document.status=='posted')))
    total=sum((item.amount for item in refunds),D(0))
    row.resolution={**row.resolution,'refund_id':str(doc.id),'refund_code':', '.join(item.code for item in refunds),'refund_total':str(total)};row.version+=1
    event(db,row,user,'refund_completed','The approved customer refund has been recorded.',data={'refund_ids':[item.id for item in refunds],'refund_total':total,'credit_note_id':credit.id});return output(db,row,user)

def close(db,row,data,user):
    active(row,data)
    if not row.root_cause or not row.resolution.get('kind'):fail(409,'resolution_required','Record the root cause and resolution before closure.')
    if rma(db,row) and not return_complete(db,row,False):fail(409,'return_incomplete','Resolve all authorized return receipts and held quantities before closure.')
    from app.finance.models import Document
    if row.resolution.get('credit_note_id'):
        doc=own(db,Document,uuid.UUID(row.resolution['credit_note_id']),user)
        if doc.status!='posted':fail(409,'credit_pending','Finance must independently post the case credit note before closure.')
    if row.resolution['kind']=='refund' and not row.resolution.get('refund_id'):fail(409,'refund_pending','Record and link the approved Finance refund before closure.')
    if row.resolution.get('replacement_order_id'):
        so=own(db,sales.SalesOrder,uuid.UUID(row.resolution['replacement_order_id']),user)
        if so.status not in ('delivered','closed'):fail(409,'replacement_pending','Deliver the linked replacement Sales Order before closing this case.')
    row.status='closed';row.closed_at=utcnow();row.version+=1
    from app.work.service import resolve_integration_task
    ret=rma(db,row)
    if ret:resolve_integration_task(db,user,'rma-review:'+str(ret.id))
    event(db,row,user,'closed',data.message);return output(db,row,user)

def sla_sweep(db):
    # Advisory lock serializes escalation across workers without blocking complaint commands.
    from sqlalchemy import text
    if not db.scalar(text('SELECT pg_try_advisory_xact_lock(12012012)')):return
    from sqlalchemy import or_,and_
    now=utcnow()
    for row in db.scalars(select(m.Case).where(m.Case.status!='closed',or_(m.Case.resolution_due<now,and_(m.Case.responded_at.is_(None),m.Case.response_due<now)))):
        for kind,breached,message in (
            ('response_sla_escalated',not row.responded_at and row.response_due<now,'The first response SLA has been exceeded. Please contact the complainant.'),
            ('sla_escalated',row.resolution_due<now,'The resolution SLA has been exceeded. Please prioritize this case.')):
            if breached and not db.scalar(select(m.Event.id).where(m.Event.case_id==row.id,m.Event.kind==kind)):
                event(db,row,None,kind,message,False)


def accepted_return_handoff(db,source,user):
    ret=own(db,m.Rma,source.aggregate_id,user);row=own(db,m.Case,uuid.UUID(source.payload['case_id']),user)
    if ret.case_id!=row.id:fail(409,'rma_case_mismatch','The return belongs to another case.')
    _,line,receipt=find_receipt(ret,source.payload['receipt_id'])
    if not receipt.get('inspection'):fail(409,'return_inspection_required','Inspection evidence is required before reviewing the accepted return.')
    from app.work.service import integration_task,resolve_integration_task
    if row.status=='closed':
        resolve_integration_task(db,user,'rma-review:'+str(ret.id))
        return {'state':'case_already_closed','return_reference':ret.code,'case_reference':row.code}
    task=integration_task(db,user,'rma-review:'+str(ret.id),'Review accepted return '+ret.code,'Complete evidenced disposition and the case resolution. Credit, refund and replacement approvals remain independent.',path='/service',permission='service.warehouse')
    return {'rma_id':str(ret.id),'return_reference':ret.code,'case_id':str(row.id),'case_reference':row.code,'inspection_result':receipt['inspection']['result'],'inventory_receipt_operation_id':receipt['operation_id'],'review_task_id':str(task.id),'credit_note_id':row.resolution.get('credit_note_id'),'replacement_order_id':row.resolution.get('replacement_order_id'),'financial_approval_required':True}
