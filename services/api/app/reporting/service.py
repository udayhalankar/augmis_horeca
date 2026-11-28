"""The same authorized rows power pagination, grouping, totals and exports."""
import uuid
from collections import defaultdict
from datetime import date,datetime,time,timedelta,timezone
from decimal import Decimal as D
from zoneinfo import ZoneInfo
from sqlalchemy import select,func
from app.admin.models import CompanySettings
from app.core.security import fail
from app.db.models import User,Role,utcnow
from app.documents.sources import external
from app.sales import common as c
from app.masters import models as master
from .catalog import BY_KEY,SOURCE_PERMISSIONS

ZERO=D(0)
FILTERS=('territory','role','customer','supplier','product')

def access(user,definition):
    return not external(user) and all(c.permitted(user,p) for p in ('reports.view','reports.'+definition.module+'.view',SOURCE_PERMISSIONS[definition.module]))

def definition(user,key):
    item=BY_KEY.get(key)
    if not item:fail(404,'report_missing','Choose an available report.')
    if not access(user,item):fail(403,'report_permission','You do not have access to this report and its source module.')
    return item

class Context:
    def __init__(self,db,user,definition,start=None,end=None):
        self.db,self.user,self.definition=db,user,definition
        self.settings=db.get(CompanySettings,user.company_id)
        if not self.settings:fail(409,'company_setup_required','Configure company settings before running reports.')
        self.tz=ZoneInfo(self.settings.timezone);self.end=end or c.today(db,user)
        self.date_filters={'starts_on':start,'ends_on':end};self.all_history=start is None
        self.start=start if start is not None else min(self.earliest(),self.end)
        if self.end<self.start or self.end>c.today(db,user):fail(422,'report_period','Choose an ordered date range ending today or earlier. Blank dates include all available history through today.')
        self.lower=datetime.min.replace(tzinfo=timezone.utc) if self.start==date.min else datetime.combine(self.start,time.min,self.tz).astimezone(timezone.utc)
        self.upper=datetime.combine(self.end+timedelta(days=1),time.min,self.tz).astimezone(timezone.utc)
        self.customers={r.id:r for r in self.own(master.Customer)}
        self.suppliers={r.id:r for r in self.own(master.Supplier)}
        self.products={r.id:r for r in self.own(master.Product)}
        self.territories={r.id:r for r in self.own(master.Territory)}
        self.people={r.id:r for r in self.own(User)}
        self.uoms={r.id:r.code for r in self.own(master.Uom)}

    def earliest(self):
        """Resolve the first source date without adding an artificial history cutoff."""
        from app.sales import models as sales
        from app.crm import models as crm,service as crm_service
        from app.wms.models import Ledger,Operation
        from app.procurement import models as procurement
        from app.logistics import models as logistics
        from app.finance import models as finance
        from app.customer_service import models as care
        key=self.definition.key
        if key in ('ar-aging','ap-aging'):return self.end  # Balance history is handled by canonical aging.
        if key=='sales-orders' or (key=='invoiced-sales' and not c.all_access(self.user)):
            query=c.query(sales.SalesOrder,self.user).with_only_columns(func.min(sales.SalesOrder.created_at))
        elif key=='quotations':
            ids=c.query(sales.Quotation,self.user).with_only_columns(sales.Quotation.id)
            query=select(func.min(sales.QuotationRevision.created_at)).where(sales.QuotationRevision.company_id==self.user.company_id,sales.QuotationRevision.quotation_id.in_(ids))
        elif key in ('prospects','visits','pipeline'):
            model={'prospects':crm.Prospect,'visits':crm.Visit,'pipeline':crm.Opportunity}[key]
            column=model.started_at if key=='visits' else model.created_at
            query=crm_service.query_for(self.db,model,self.user).with_only_columns(func.min(column))
        else:
            model,column={
                'invoiced-sales':(finance.Document,finance.Document.posted_on),
                'stock-balances':(Ledger,Ledger.created_at),'stock-ledger':(Ledger,Ledger.created_at),
                'purchase-orders':(procurement.Document,procurement.Document.created_at),
                'goods-receipts':(Operation,Operation.created_at),
                'deliveries':(logistics.Delivery,logistics.Delivery.promised_date),
                'freight':(logistics.Run,logistics.Run.run_date),
                'finance-journal':(finance.Journal,finance.Journal.posted_on),
                'gst-register':(finance.Document,finance.Document.posted_on),
                'service-cases':(care.Case,care.Case.created_at),
                'return-receipts':(care.Event,care.Event.created_at),
            }[key]
            query=select(func.min(column)).where(model.company_id==self.user.company_id)
            if key=='purchase-orders':query=query.where(model.kind=='po')
            if key=='goods-receipts':query=query.where(Operation.id.in_(select(procurement.ReceiptLine.grn_id).where(procurement.ReceiptLine.company_id==self.user.company_id)))
            if key=='freight':query=query.where(logistics.Run.id.in_(select(logistics.Freight.run_id).where(logistics.Freight.company_id==self.user.company_id)))
            if key=='return-receipts':query=query.where(care.Event.kind=='return_received')
            if key in ('invoiced-sales','gst-register'):
                kinds=['customer_invoice','credit_note'] if key=='invoiced-sales' else ['customer_invoice','credit_note','supplier_invoice','debit_note','freight_expense']
                query=query.where(model.status=='posted',model.kind.in_(kinds))
        value=self.db.scalar(query.order_by(None))
        return self.local(value) if value is not None else self.end

    def own(self,model,*conditions):
        return list(self.db.scalars(select(model).where(model.company_id==self.user.company_id,*conditions)))

    def period(self,column):return (column>=self.lower,column<self.upper)
    def local(self,value):return value.astimezone(self.tz).date() if isinstance(value,datetime) else value
    def during(self,value):return value is not None and self.start<=self.local(value)<=self.end

    def row(self,row,reference,when,status='',actor=None,customer=None,supplier=None,product=None,territory=None,product_ids=None,path='',**values):
        def ident(value):return uuid.UUID(str(value)) if value else None
        actor=ident(actor);customer=ident(customer);supplier=ident(supplier);product=ident(product)
        person=self.people.get(actor);party=self.customers.get(customer);vendor=self.suppliers.get(supplier);sku=self.products.get(product)
        tid=ident(territory) or (party.territory_id if party else None);area=self.territories.get(tid)
        return dict(id=str(row.id),reference=reference,date=self.local(when),status=status,path=path,
            customer=party.name if party else 'Unassigned',supplier=vendor.name if vendor else 'Unassigned',product=sku.name if sku else (getattr(row,'data',{}) or {}).get('product_name','Unallocated'),
            territory=area.name if area else 'Unassigned',executive=person.full_name if person else 'Unassigned',
            _customer=str(customer or ''),_supplier=str(supplier or ''),_product=[str(p) for p in (product_ids or ([product] if product else []))],_territory=str(tid or ''),_role=[str(r.id) for r in person.roles] if person else [],_actor=str(actor or ''),
            **values)

    def load(self):
        from .providers import PROVIDERS
        rows=PROVIDERS[self.definition.key](self)
        return rows

def filtered(context,rows,filters):
    for name,value in filters.items():
        if value is None:continue
        if name not in context.definition.filters:fail(422,'report_filter',f'{name.title()} is not a supported filter for this report.')
        ident=str(value)
        rows=[r for r in rows if (ident in r['_'+name] if isinstance(r['_'+name],list) else r['_'+name]==ident)]
    return rows

def totals(definition,rows):
    result=[]
    for column in definition.columns:
        if not column.total:continue
        partitions=defaultdict(lambda:ZERO)
        for row in rows:
            if row.get(column.key) is None:continue
            partition=row.get('currency','') if column.kind=='money' else row.get('uom','') if column.kind=='quantity' else ''
            partitions[partition]+=D(str(row[column.key]))
        result.extend(dict(key=column.key,label=column.label,value=amount,unit=column.kind,partition=partition) for partition,amount in sorted(partitions.items()))
    return result

def present(context,rows,filters,page=1,page_size=25,group_by=''):
    definition=context.definition
    if group_by and group_by not in definition.groups:fail(422,'report_group','Choose a supported report grouping.')
    groups=[]
    if group_by:
        buckets=defaultdict(list)
        for row in rows:
            identifier=row.get('_actor' if group_by=='executive' else '_'+group_by)
            if isinstance(identifier,list):identifier='|'.join(identifier)
            label=str(row.get(group_by) or 'Unassigned')
            buckets[(str(identifier or label),label)].append(row)
        groups=[dict(id=ident,label=label,rows=len(values),totals=totals(definition,values)) for (ident,label),values in sorted(buckets.items(),key=lambda item:(item[0][1],item[0][0]))]
    public=lambda r:{**{col.key:r.get(col.key) for col in definition.columns},'id':r['id'],'path':r.get('path','')}
    return c.encode(dict(key=definition.key,title=definition.title,module=definition.module,company_name=context.user.company.name,basis=definition.basis,all_history=context.all_history,date_filters=context.date_filters,starts_on=context.start,ends_on=context.end,timezone=context.settings.timezone,currency=context.settings.currency,generated_at=utcnow(),filters={k:str(v) for k,v in filters.items() if v is not None},columns=[vars(col) for col in definition.columns],items=[public(r) for r in rows[(page-1)*page_size:page*page_size]],total=len(rows),page=page,page_size=page_size,totals=totals(definition,rows),group_by=group_by,groups=groups))
