"""Dashboard totals and exports use the same authorized reporting facts."""
from datetime import date
from decimal import Decimal as D
from sqlalchemy import select
from app.db.models import utcnow
from app.sales import common as c
from app.core.security import fail
from app.documents.sources import external
from app.reporting import service as reporting
from app.reporting.catalog import BY_KEY

MISSING=object()
VIEWS={'personal':('My operations',None),'enterprise':('Enterprise control','owner.view'),'sales':('Sales leadership','operations.sales.leadership'),'supply_chain':('Supply Chain','operations.supply_chain.leadership'),'procurement':('Purchasing','operations.procurement.leadership'),'sourcing':('SRM & Sourcing','operations.procurement.leadership'),'warehouse':('Warehouse','operations.warehouse.leadership'),'logistics':('Logistics','operations.logistics.leadership'),'finance':('Finance','operations.finance.leadership')}
DOMAINS={'sourcing':set(),'personal':set(BY_KEY),'enterprise':set(BY_KEY),'sales':{'sales-orders','quotations','invoiced-sales','prospects','visits','pipeline'},'supply_chain':{'purchase-orders','goods-receipts','stock-balances','stock-ledger','deliveries','freight'},'procurement':{'purchase-orders','goods-receipts','ap-aging'},'warehouse':{'stock-balances','stock-ledger','goods-receipts'},'logistics':{'deliveries','freight'},'finance':{'ar-aging','ap-aging','finance-journal','gst-register','stock-balances'}}

def catalog(user):
    if external(user) or not c.permitted(user,'operations.view'):fail(403,'dashboard_permission','Internal operational access is required.')
    return [{'key':key,'label':label} for key,(label,permission) in VIEWS.items() if not permission or c.permitted(user,permission)]

class Dashboard:
    def __init__(self,db,user,view,filters):
        if view not in {r['key'] for r in catalog(user)}:fail(403,'dashboard_scope','This leadership view is not granted to your role.')
        self.db,self.user,self.view,self.filters=db,user,view,filters;self.metrics=[];self.evidence={};self.warnings=[]
    def add(self,key,label,rows,value=MISSING,unit='count',basis=''):
        self.metrics.append({'key':key,'label':label,'value':len(rows) if value is MISSING else value,'unit':unit,'basis':basis or 'Authorized source records in the selected reporting period.'});self.evidence[key]=rows
    def source(self,key):
        definition=BY_KEY[key]
        if definition.module=='finance' or key=='invoiced-sales':
            from app.finance.models import Control
            if self.db.get(Control,self.user.company_id) is None:
                if reporting.access(self.user,definition):self.warnings.append(definition.title+' is unavailable until Finance is activated.')
                return None
        if not reporting.access(self.user,definition):return None
        context=reporting.Context(self.db,self.user,definition,self.filters.starts_on,self.filters.ends_on)
        values={name:getattr(self.filters,name+'_id',None) for name in reporting.FILTERS}
        unsupported=[name for name,value in values.items() if value and name not in definition.filters]
        if unsupported:
            self.warnings.append(definition.title+' is unavailable for '+', '.join(unsupported)+' filtering.');return None
        rows=reporting.filtered(context,context.load(),values)
        if self.view=='personal':
            if 'role' not in definition.filters:return None
            rows=[r for r in rows if r['_actor']==str(self.user.id)]
        if self.filters.executive_id:rows=[r for r in rows if r['_actor']==str(self.filters.executive_id)]
        if self.filters.warehouse_id:
            if key in ('stock-balances','stock-ledger','purchase-orders','goods-receipts','deliveries'):
                rows=[r for r in rows if r.get('_warehouse')==str(self.filters.warehouse_id)]
            else:
                self.warnings.append(definition.title+' has no warehouse attribution in this report; use Daily Workload or order progress.');return None
        return rows
    def build(self):
        for key in sorted(DOMAINS[self.view]):
            rows=self.source(key)
            if rows is None:continue
            definition=BY_KEY[key]
            self.add(key,definition.title,rows,basis=definition.basis)
            for column in definition.columns:
                if not column.total or column.kind not in ('money','quantity'):continue
                partitions={r.get('currency','') if column.kind=='money' else r.get('uom','') for r in rows}
                for partition in sorted(partitions):
                    subset=[r for r in rows if (r.get('currency','') if column.kind=='money' else r.get('uom',''))==partition]
                    amount=sum((D(str(r.get(column.key) or 0)) for r in subset),D(0))
                    self.add(key+':'+column.key+':'+partition,definition.title+' · '+column.label+' ('+partition+')',subset,amount,column.kind,definition.basis)
            statuses={r['status'] for r in rows}
            if key=='deliveries':
                eligible=[r for r in rows if r['status']!='cancelled']
                ratios=[D(str(r['fill_percent'])) for r in eligible if r.get('fill_percent') is not None]
                self.add('delivery:line_fill','Delivery line fill rate',eligible,round(sum(ratios,D(0))/len(ratios),2) if ratios else None,'percent','Mean delivered fraction per planned line; no mixed-UOM quantity total.')
            if key=='goods-receipts':
                done=[r for r in rows if D(str(r['received']))>0 and D(str(r['accepted']))+D(str(r['rejected']))==D(str(r['received']))]
                self.add('supplier:quality','Fully accepted inspected receipt lines',done,round(D(sum(D(str(r['accepted']))==D(str(r['received'])) for r in done))*100/len(done),2) if done else None,'percent','Fully accepted lines / fully inspected receipt lines. Pending QC and hold are excluded.')
            for status in sorted(statuses):self.add(key+':status:'+status,definition.title+' · '+status.replace('_',' '),[r for r in rows if r['status']==status],basis='Source lifecycle status; independent from payment and delivery completion.')
        # Reuse the established accounting/valuation/OTIF formulas. Entity-
        # filtered facts above remain available; company-wide KPIs are omitted
        # whenever they cannot truthfully support the selected attribution.
        if not any(getattr(self.filters,k) for k in type(self.filters).model_fields if k not in ('starts_on','ends_on')):
            from app.reporting.executive import Report
            from app.masters import models as master
            from app.sales.models import SalesOrder
            end=self.filters.ends_on or c.today(self.db,self.user);start=self.filters.starts_on or end.replace(day=1)
            if (end-start).days<=366 and self.view!='personal':
                report=Report(self.db,self.user,start,end)
                report.customers={str(r.id):r for r in report.all(master.Customer)}
                report.suppliers={str(r.id):r for r in report.all(master.Supplier)}
                report.products={str(r.id):r for r in report.all(master.Product)}
                report.uoms={str(r.id):r.code for r in report.all(master.Uom)}
                report.orders={str(r.id):r for r in report.all(SalesOrder)}
                if self.view=='enterprise':report.build();sections={'commercial','sales','inventory','procurement','logistics','finance','service','exceptions'}
                else:
                    sections=set();report.finance()
                    if self.view=='sales' and c.permitted(self.user,'sales.all.view'):report.commercial();sections|={'commercial','sales'}
                    if self.view in ('warehouse','supply_chain') and c.permitted(self.user,'wms.view'):report.inventory();sections.add('inventory')
                    if self.view in ('procurement','supply_chain') and c.permitted(self.user,'srm.view'):report.procurement();sections.add('procurement')
                    if self.view in ('logistics','supply_chain') and c.permitted(self.user,'logistics.all.view'):report.logistics();sections.add('logistics')
                    if self.view=='finance' and c.permitted(self.user,'finance.view'):sections.add('finance')
                for metric in report.metrics:
                    if metric['section'] not in sections:continue
                    self.metrics.append({**metric,'key':'executive:'+metric['key'],'basis':metric['basis']+' Period '+str(start)+' to '+str(end)+'.'})
                    self.evidence['executive:'+metric['key']]=report.evidence[metric['key']]
                if self.filters.starts_on is None:self.warnings.append('Additional executive KPIs use the current month; balance metrics are as of today. Tabular source metrics above include all accessible history when dates are blank.')
            elif (end-start).days>366:self.warnings.append('Use a period of at most 367 days for executive valuation and ratio KPIs. Source reporting still includes the full selected history.')
        from .supplements import build
        build(self)
        return self
    def output(self):
        return {'view':self.view,'as_of':utcnow(),'filters':self.filters.model_dump(),'metrics':self.metrics,'warnings':self.warnings,'refresh_basis':'Read-only current transaction projection. No synchronization or posting occurs on dashboard reads.','scope':'Company leadership' if self.view!='personal' else 'Existing source-module record permissions; personal Sales/CRM scope is enforced by their source queries.'}
