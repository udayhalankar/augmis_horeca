"""No posting, synchronization or KPI constants: every contribution has a source row.

Flow periods use company-local dates. Physical commitments are explicitly current;
historical financial balances use journal posting dates and dated allocations.
"""
from collections import defaultdict, deque
from datetime import timedelta
from decimal import Decimal as D
from zoneinfo import ZoneInfo
from sqlalchemy import select, func
from app.core.security import fail
from app.db.models import User, utcnow
from app.admin.models import CompanySettings
from app.masters import models as master
from app.sales import models as sales, common as c
from app.finance import models as fin, posting as f, reports
from app.wms import models as stock
from app.procurement import models as buy
from app.logistics import models as logistics
from app.customer_service import models as care
from app.work import models as work, service as tasks

ZERO = D(0)
SECTIONS = {'commercial':'Commercial', 'sales':'Sales performance', 'inventory':'Inventory',
            'procurement':'Procurement', 'logistics':'Logistics', 'finance':'Finance',
            'service':'Customer service', 'exceptions':'Executive exceptions'}


def percent(a, b):
    return round(D(a)*100/D(b), 2) if b else None


class Report:
    def __init__(self, db, user, start, end):
        self.db, self.user, self.start, self.end = db, user, start, end
        self.settings = db.get(CompanySettings, user.company_id)
        if not self.settings:fail(409,'company_setup_required','Configure company settings before opening the Control Tower.')
        self.tz = ZoneInfo(self.settings.timezone)
        self.today = c.today(db,user)
        if end < start or (end-start).days > 366 or end > self.today:
            fail(422,'control_period','Choose an ordered period of at most 367 days ending today or earlier.')
        self.metrics = []
        self.evidence = {}
        self.groups = []

    def local(self, dt):
        return dt.astimezone(self.tz).date()

    def in_period(self, dt):
        return dt and self.start <= self.local(dt) <= self.end

    def all(self, model, *conditions):
        return list(self.db.scalars(select(model).where(model.company_id == self.user.company_id,*conditions)))

    def metric(self, section, key, label, value, unit, basis, rows=None):
        self.metrics.append(dict(section=section,key=key,label=label,value=value,unit=unit,basis=basis))
        self.evidence[key] = rows or []

    def row(self, row, label, value=None, status=None, path='', **extra):
        if extra.get('uom_id'):extra['uom']=self.uoms.get(str(extra['uom_id']),'')
        customer=self.customers.get(str(extra.get('customer_id') or getattr(row,'customer_id','')))
        supplier=self.suppliers.get(str(extra.get('supplier_id') or getattr(row,'supplier_id','')))
        if customer:extra.setdefault('customer',customer.name)
        if supplier:extra.setdefault('supplier',supplier.name)
        return dict(id=str(row.id),label=label,value=value,status=status or getattr(row,'status',''),path=path,**extra)

    def build(self):
        self.customers = {str(r.id):r for r in self.all(master.Customer)}
        self.suppliers = {str(r.id):r for r in self.all(master.Supplier)}
        self.uoms = {str(r.id):r.code for r in self.all(master.Uom)}
        self.products = {str(r.id):r for r in self.all(master.Product)}
        self.orders = {str(r.id):r for r in self.all(sales.SalesOrder)}
        self.finance()
        self.commercial()
        self.inventory()
        self.procurement()
        self.logistics()
        self.service()
        active = [r for r in self.all(work.Task,work.Task.source_key.is_not(None),work.Task.status.in_(tasks.ACTIVE)) if tasks.visible(r,self.user,self.db)]
        evidence=[self.row(r,r.title,status=r.priority,path='/work',due_at=r.due_at,kind=r.kind) for r in sorted(active,key=lambda r:r.due_at)]
        self.metric('exceptions','exceptions','Active exceptions',len(active),'count','Current accessible automatic tasks from the common Exception Centre. Evaluation remains with its scheduler.',evidence)
        self.metric('exceptions','exceptions_overdue','Overdue exceptions',sum(r.due_at<utcnow() for r in active),'count','Current active exception tasks past due.',[e for r,e in zip(sorted(active,key=lambda r:r.due_at),evidence) if r.due_at<utcnow()])
        return self

    def finance(self):
        self.active = self.db.get(fin.Control,self.user.company_id) is not None
        self.journals = self.all(fin.Journal,fin.Journal.posted_on<=self.end) if self.active else []
        self.entries = self.all(fin.Entry) if self.active else []
        journals={r.id:r for r in self.journals}
        document_codes={r.id:r.code for r in self.all(fin.Document)} if self.active else {}
        self.account_rows=defaultdict(list)
        self.balances=defaultdict(lambda:ZERO)
        self.flows=defaultdict(lambda:ZERO)
        for entry in self.entries:
            journal=journals.get(entry.journal_id)
            if not journal:continue
            value=entry.debit-entry.credit
            self.balances[entry.account_code]+=value
            self.account_rows[entry.account_code].append(self.row(entry,document_codes.get(journal.document_id) or journal.reference or ('Posted '+entry.account_code),value,path='/finance',posted_on=journal.posted_on,account=entry.account_code,journal_id=journal.id,document_id=journal.document_id,source_key=journal.source_key))
            if journal.posted_on>=self.start:self.flows[entry.account_code]+=value
        mapping=[('ar','Accounts receivable','AR',1),('ap','Accounts payable','AP',-1),('cash','Cash and bank','BANK',1)]
        for key,label,account,sign in mapping:
            self.metric('finance',key,label,self.balances[account]*sign if self.active else None,'money','Posted control-account balance as of period end; includes opening balances and unallocated credits.',[dict(r,value=D(r['value'])*sign) for r in self.account_rows[account]])
        wc_accounts=['AR','AP','BANK','STOCK','TRANSIT','SUPPLIER_RETURN']
        self.metric('finance','working_capital','Working capital',sum((self.balances[a] for a in wc_accounts),ZERO) if self.active else None,'money','AR − AP + warehouse stock + transit + bank + supplier returns pending settlement, as of period end.',[r for a in wc_accounts for r in self.account_rows[a]])
        for side in ('ar','ap'):
            data=reports.aging(self.db,self.user,side,self.end)['items'] if self.active else []
            overdue=[r for r in data if r['days_overdue']>0]
            self.metric('finance','overdue_'+side,'Overdue '+side.upper(),sum((D(r['outstanding']) for r in overdue),ZERO) if self.active else None,'money','Unallocated posted debit documents past due at period end; allocations counted only through that date.',[dict(id=r['id'],label=r['code'],value=r['outstanding'],status=r['bucket'],path='/finance',party=r['party_name']) for r in overdue])

    def commercial(self):
        territories={str(r.id):r.name for r in self.all(master.Territory)}
        people={str(r.id):r.full_name for r in self.all(User)}
        orders=sorted((r for r in self.orders.values() if r.confirmed_at and self.in_period(r.confirmed_at) and r.status!='cancelled' and r.currency==self.settings.currency),key=lambda r:(r.confirmed_at,str(r.id)),reverse=True)
        rows=[self.row(r,r.code,r.total_amount,path='/sales',customer_id=str(r.customer_id),territory_id=str(self.customers[str(r.customer_id)].territory_id or ''),executive_id=str(r.executive_id),customer=self.customers[str(r.customer_id)].name,territory=territories.get(str(self.customers[str(r.customer_id)].territory_id),'Unassigned'),executive=people.get(str(r.executive_id),'Unassigned'),confirmed_at=r.confirmed_at,currency=r.currency,lines=[{k:(str(D(line['net_amount'])+D(line['tax_amount'])) if k=='total_amount' else line.get(k)) for k in ('product_code','product_name','quantity','uom_code','net_amount','tax_amount','total_amount')} for line in r.snapshot.get('pricing',{}).get('lines',[])]) for r in orders]
        self.metric('commercial','orders','Confirmed orders',len(orders),'count','Confirmed in the selected period and currently not cancelled, in company currency; order demand is distinct from revenue.',rows)
        self.metric('commercial','order_value','Order value',sum((r.total_amount for r in orders),ZERO),'money','Confirmed demand including tax and delivery; excludes drafts, cancelled orders and other currencies.',rows)
        self.metric('commercial','customers','Ordering customers',len({r.customer_id for r in orders}),'count','Distinct customers on the confirmed orders above.',rows)
        revenue=-self.flows['SALES'] if self.active else None
        cogs=self.flows['COGS'] if self.active else None
        flow_rows=lambda account:[dict(r,value=-D(r['value']) if account=='SALES' else r['value']) for r in self.account_rows[account] if self.start<=r['posted_on']<=self.end]
        self.metric('commercial','revenue','Net revenue',revenue,'money','Posted SALES credits less debits in the period, excluding GST; credit notes reduce revenue. Finance activation is required.',flow_rows('SALES'))
        margin=revenue-cogs if self.active else None
        self.metric('commercial','margin','Gross margin',margin,'money','Posted net revenue less actual posted COGS, including reversals. This is accounting margin, not current product standard cost.',flow_rows('SALES')+[dict(r,value=-D(r['value'])) for r in flow_rows('COGS')])
        self.metric('commercial','margin_percent','Gross margin %',percent(margin,revenue) if revenue and revenue>0 else None,'percent','Accounting gross margin / positive posted net revenue. No denominator means unavailable.',self.evidence['margin'])
        from .facts import invoiced_sales
        self.sales_rows=invoiced_sales(self.db,self.user,self.start,self.end) if self.active else []
        self.metric('sales','sales_revenue','Invoiced net sales',sum((r['value'] for r in self.sales_rows),ZERO) if self.active else None,'money','Posted invoice and credit-note lines. Territory/category use current masters; executive uses original order. Delivery/unattributed amounts remain visible. May differ from SALES ledger if direct journals exist.',self.sales_rows)
        for dimension in ('territory','executive','customer','product','category'):
            groups={}
            for row in self.sales_rows:
                key=row[dimension+'_id']
                if key not in groups:groups[key]=dict(id=key,label=row[dimension],value=ZERO,documents=set())
                groups[key]['value']+=row['value'];groups[key]['documents'].add(row['label'])
            self.groups.extend(dict(dimension=dimension,id=r['id'],label=r['label'],value=r['value'],documents=len(r['documents'])) for r in groups.values())

    def inventory(self):
        # Current physical balances deliberately do not pretend to be historical snapshots.
        balances=self.all(stock.Balance)
        warehouses={r.id:r.name for r in self.all(master.Warehouse,master.Warehouse.is_active.is_(True))}
        from app.wms.service import eligible
        eligible_bins={r.bin_id:eligible(self.db,r.bin_id,self.user.company_id) for r in balances}
        available=defaultdict(lambda:ZERO)
        evidence=[]
        for row in balances:
            product=self.products.get(str(row.product_id))
            if row.bucket=='available' and eligible_bins[row.bin_id]:available[(row.product_id,row.warehouse_id)]+=row.quantity-row.reserved
            evidence.append(self.row(row,product.name if product else str(row.product_id),row.quantity,status=row.bucket,path='/wms',warehouse=warehouses.get(row.warehouse_id,''),reserved=row.reserved,uom_id=row.uom_id))
        self.metric('inventory','stock_value','Warehouse stock value',self.balances['STOCK'] if self.active else None,'money','Finance STOCK account as of period end; actual posted valuation. Physical tables below show current stock.',self.account_rows['STOCK'])
        shortages=[]
        for product in self.products.values():
            if not product.is_active or product.reorder_level<=0:continue
            for warehouse in warehouses:
                free=available[(product.id,warehouse)]
                if free<product.reorder_level:shortages.append(dict(id=str(product.id)+':'+str(warehouse),label=product.code+' · '+product.name,value=max(product.reorder_level,product.safety_stock)-free,status='below_reorder',path='/wms',warehouse=warehouses[warehouse],available=free,reorder_level=product.reorder_level,uom_id=product.uom_id,uom=self.uoms.get(str(product.uom_id),'')))
        self.metric('inventory','shortages','Product / warehouse shortages',len(shortages),'count','Current available bucket quantity less reservations below product reorder level, by warehouse; quantity in product base UOM.',shortages)
        self.metric('inventory','stock_locations','Occupied stock records',sum(r.quantity>0 for r in balances),'count','Current nonzero product/bin/bucket balances; quantities have separate UOMs and are not summed across products.',[r for b,r in zip(balances,evidence) if b.quantity>0])
        # Daily closing balance mean, reconciled from dated inventory journals.
        opening=f.balance(self.db,self.user,'STOCK',as_of=self.start-timedelta(days=1)) if self.active else ZERO
        changes=defaultdict(lambda:ZERO)
        for row in self.account_rows['STOCK']:
            if row['posted_on']>=self.start:changes[row['posted_on']]+=D(row['value'])
        total=ZERO;running=opening;day=self.start
        while day<=self.end:
            running+=changes[day];total+=running;day+=timedelta(days=1)
        days=(self.end-self.start).days+1;cogs=self.flows['COGS']
        self.metric('inventory','inventory_days','Inventory days',round(total/cogs,2) if self.active and cogs>0 else None,'days','Mean daily closing warehouse STOCK / period COGS × calendar days. No positive COGS means unavailable.',self.account_rows['STOCK'])
        # Net operation movements cancel internal bin, bucket and warehouse transfers.
        movements=self.db.execute(select(stock.Ledger.product_id,stock.Ledger.operation_id,func.min(stock.Ledger.created_at),func.sum(stock.Ledger.quantity_in-stock.Ledger.quantity_out)).where(stock.Ledger.company_id==self.user.company_id).group_by(stock.Ledger.product_id,stock.Ledger.operation_id).order_by(func.min(stock.Ledger.created_at),stock.Ledger.operation_id)).all()
        operations={r.id:r for r in self.all(stock.Operation)}
        layers=defaultdict(deque);last_out={}
        for pid,op_id,when,qty in movements:
            op=operations[op_id]
            if qty>0:layers[pid].append([qty,when,op])
            elif qty<0:
                last_out[pid]=when;left=-qty
                while left and layers[pid]:
                    layer=layers[pid][0];take=min(left,layer[0]);layer[0]-=take;left-=take
                    if not layer[0]:layers[pid].popleft()
        age_rows=[];slow=[]
        for pid,cohorts in layers.items():
            product=self.products.get(str(pid))
            for qty,when,op in cohorts:
                unknown='opening' in op.kind or 'opening' in (op.reference+' '+op.note).lower()
                age=(self.today-self.local(when)).days
                bucket='Opening age unknown' if unknown else '0–30 days' if age<=30 else '31–60 days' if age<=60 else '61–90 days' if age<=90 else '90+ days'
                age_rows.append(self.row(op,(product.code+' · '+product.name) if product else str(pid),qty,status=bucket,path='/wms',age_days=None if unknown else age,uom_id=product.uom_id if product else '',received_on=self.local(when)))
            last=last_out.get(pid)
            if cohorts and (not last or (self.today-self.local(last)).days>=90):slow.append(dict(id=str(pid),label=product.name if product else str(pid),value=sum((r[0] for r in cohorts),ZERO),status='No net stock issue in last 90 days',path='/wms',uom_id=product.uom_id if product else '',last_issue=self.local(last) if last else None))
        self.metric('inventory','aging_layers','Remaining stock cohorts',len(age_rows),'count','Current indicative FIFO cohorts from net company-wide operation movements, not batch expiry or physical FIFO. Internal transfers net to zero; opening purchase age is unknown. Quantities retain base UOM.',age_rows)
        self.metric('inventory','slow_moving','Slow-moving products',len(slow),'count','Current remaining stock with no net company-wide stock issue in the last 90 calendar days. Internal transfers are excluded.',slow)

    def procurement(self):
        docs=self.all(buy.Document)
        pos=[r for r in docs if r.kind=='po' and r.status in ('approved','acknowledged','in_transit','part_received') and r.currency==self.settings.currency]
        lines=self.all(buy.Line)
        receipt_lines=self.all(buy.ReceiptLine)
        accepted=defaultdict(lambda:ZERO)
        for r in receipt_lines:accepted[r.po_line_id]+=r.accepted
        rows=[]
        for po in pos:
            remaining=sum(((line.net_amount+line.tax_amount)*max(ZERO,line.base_quantity-accepted[line.id])/line.base_quantity for line in lines if line.document_id==po.id),ZERO)
            unaccepted=sum(line.base_quantity>accepted[line.id] for line in lines if line.document_id==po.id)
            rows.append(self.row(po,po.code,remaining,path='/procurement',due_on=po.due_on,supplier_id=po.supplier_id,unaccepted_lines=unaccepted))
        self.metric('procurement','open_po','Open purchase orders',len(pos),'count','Current approved / acknowledged / in-transit / partly received POs in company currency.',rows)
        self.metric('procurement','open_po_value','Open PO goods value',sum((r['value'] for r in rows),ZERO),'money','Current unaccepted PO line quantities × contracted line value including line tax; excludes header freight and charges.',rows)
        late=[r for po,r in zip(pos,rows) if po.due_on and po.due_on<self.today and r['unaccepted_lines']>0]
        self.metric('procurement','late_po','Late open purchase orders',len(late),'count','Current open POs past due with unaccepted goods value.',late)
        # Actual closed inspections in the period, grouped by supplier; no mixed-UOM quantities.
        operations={r.id:r for r in self.all(stock.Operation)}
        po_lines={r.id:r for r in lines};documents={r.id:r for r in docs}
        suppliers={r.id:r for r in self.all(master.Supplier)}
        inspections=[]
        for r in receipt_lines:
            op=operations.get(r.grn_id);line=po_lines.get(r.po_line_id)
            po=documents.get(line.document_id) if line else None
            if not op or not po or not self.in_period(op.created_at) or r.received<=0:continue
            complete=not r.hold and r.received==r.accepted+r.rejected+r.damaged
            inspections.append(self.row(r,(suppliers[po.supplier_id].name if po.supplier_id in suppliers else '')+' · '+op.code,D(1) if r.accepted==r.received else ZERO,status='inspected' if complete else 'pending',path='/procurement',supplier_id=po.supplier_id,accepted=r.accepted,rejected=r.rejected+r.damaged,received=r.received))
        done=[r for r in inspections if r['status']=='inspected']
        self.metric('procurement','supplier_quality','Supplier receipt pass %',percent(sum(r['value'] for r in done),len(done)),'percent','Fully accepted receipt lines / fully inspected receipt lines, for GRNs created in the selected period. Pending QC excluded; quantities retain their line UOM.',inspections)
        completed=[r for r in docs if r.kind=='po' and r.status=='received' and r.currency==self.settings.currency]
        delivery_rows=[]
        for po in completed:
            ids={r.id for r in lines if r.document_id==po.id}
            times=[operations[r.grn_id].created_at for r in receipt_lines if r.po_line_id in ids and r.accepted>0 and r.grn_id in operations]
            last=max(times,default=None)
            if last and po.due_on and self.in_period(last):delivery_rows.append(self.row(po,po.code,D(self.local(last)<=po.due_on),path='/procurement',due_on=po.due_on,received_on=self.local(last),supplier_id=po.supplier_id))
        self.metric('procurement','supplier_on_time','Supplier on-time receipt %',percent(sum(r['value'] for r in delivery_rows),len(delivery_rows)),'percent','Currently fully received POs whose final accepted GRN was created in the period and by contracted due date / all such POs.',delivery_rows)
        # Conservative measurable savings: awarded quote against the lowest comparable
        # alternative submitted before the award. A more expensive award is negative.
        savings=[]
        def signature(doc):
            return sorted((str(r.product_id),str(r.uom_id),r.quantity,r.factor) for r in lines if r.document_id==doc.id)
        for award in docs:
            if award.kind!='award' or award.status not in ('approved','ordered') or not self.in_period(award.created_at):continue
            quote=documents.get(__import__('uuid').UUID(award.data['quotation_id'])) if award.data.get('quotation_id') else None
            if not quote or quote.currency!=self.settings.currency:continue
            alternatives=[r for r in docs if r.kind=='quotation' and r.parent_id==quote.parent_id and r.id!=quote.id and r.status in ('submitted','recommended','awarded') and r.currency==quote.currency and r.created_at<=award.created_at and r.updated_at<=award.created_at and r.data.get('valid_until','')>=self.local(award.created_at).isoformat() and signature(r)==signature(quote)]
            if alternatives:
                baseline=min(alternatives,key=lambda r:r.total_amount)
                savings.append(self.row(award,award.code,baseline.total_amount-award.total_amount,path='/procurement',baseline_code=baseline.code,baseline=baseline.total_amount,awarded=award.total_amount))
        self.metric('procurement','savings','Comparable award savings',sum((r['value'] for r in savings),ZERO) if savings else None,'money','Awarded total against lowest alternative quote with identical product, purchase UOM, quantity, conversion and currency, submitted before award and valid then. Includes tax/charges; excludes awards without a comparable offer. Negative means premium paid.',savings)

    def logistics(self):
        from app.logistics.service import kpis, quantities
        data=kpis(self.db,self.user,self.start,self.end)
        deliveries=self.all(logistics.Delivery,logistics.Delivery.promised_date>=self.start,logistics.Delivery.promised_date<=self.end,logistics.Delivery.status!='cancelled')
        rows=[self.row(r,r.code,status=r.status,path='/logistics',order_code=r.data.get('order_code',''),promised_date=r.promised_date,completed_at=r.completed_at,lines=quantities(self.db,r)) for r in deliveries]
        self.metric('logistics','otif','OTIF',data['otif_percent'],'percent',data['basis'],rows)
        self.metric('logistics','fill_rate','Fill rate',data['fill_rate_percent'],'percent','Mean cumulative delivered fraction per planned delivery line, avoiding sums of mixed UOMs; cohort uses original promised date.',rows)
        attempts=[r for r in self.all(logistics.Attempt,logistics.Attempt.outcome=='failed') if self.in_period(r.created_at)]
        self.metric('logistics','failed_deliveries','Failed delivery attempts',len(attempts),'count','Failed POD attempts recorded in the selected period, including failures later rescheduled.',[self.row(r,str(r.delivery_id),path='/logistics',recorded_at=r.created_at) for r in attempts])
        runs={r.id:r for r in self.all(logistics.Run,logistics.Run.run_date>=self.start,logistics.Run.run_date<=self.end)}
        freight=self.all(logistics.Freight,logistics.Freight.status=='approved',logistics.Freight.run_id.in_(runs))
        self.metric('logistics','logistics_cost','Approved freight',data['approved_freight'],'money','Approved freight including tax for runs dated in the period; own-fleet unposted costs are not included.',[self.row(r,runs[r.run_id].code,r.amount+r.tax,path='/logistics') for r in freight])
        self.metric('logistics','cost_per_delivery','Cost per successful stop',data['cost_per_delivery'],'money',data['basis'],self.evidence['logistics_cost'])

    def service(self):
        cases=[r for r in self.all(care.Case) if self.in_period(r.created_at)]
        rows=[self.row(r,r.code,status=r.category,path='/service',customer_id=r.customer_id,order_id=r.order_id,response_due=r.response_due,resolution_due=r.resolution_due,responded_at=r.responded_at,closed_at=r.closed_at) for r in cases]
        self.metric('service','complaints','Complaints received',len(cases),'count','Cases created in the selected period; one case can contain multiple complaint lines.',rows)
        # Cohort definition prevents comparing old-order complaints to unrelated new deliveries.
        delivered={r.id for r in self.orders.values() if self.in_period(r.delivered_at)}
        complained={r.order_id for r in self.all(care.Case) if r.order_id in delivered}
        self.metric('service','complaint_rate','Delivered-order complaint rate',percent(len(complained),len(delivered)),'percent','Orders delivered in period with at least one case recorded to date / orders delivered in period. Deduplicated order cohort; may change as complaints arrive.',[self.row(self.orders[str(ident)],self.orders[str(ident)].code,D(ident in complained),path='/service') for ident in sorted(delivered,key=str)])
        closed=[r for r in self.all(care.Case) if self.in_period(r.closed_at)]
        self.metric('service','sla_resolution','Resolution within SLA',percent(sum(r.closed_at<=r.resolution_due for r in closed),len(closed)),'percent','Cases closed in period by their resolution deadline / all cases closed in period.',[self.row(r,r.code,D(r.closed_at<=r.resolution_due),path='/service',closed_at=r.closed_at,resolution_due=r.resolution_due) for r in closed])
        responses=[r for r in self.all(care.Case) if self.in_period(r.responded_at)]
        self.metric('service','sla_response','First response within SLA',percent(sum(r.responded_at<=r.response_due for r in responses),len(responses)),'percent','Cases first answered in period by their response deadline / all first responses in period.',[self.row(r,r.code,D(r.responded_at<=r.response_due),path='/service',responded_at=r.responded_at,response_due=r.response_due) for r in responses])
        breached=[r for r in self.all(care.Case) if r.status!='closed' and (r.resolution_due<utcnow() or (not r.responded_at and r.response_due<utcnow()))]
        self.metric('service','sla_overdue','Open SLA breaches',len(breached),'count','Current open cases past response or resolution deadline; one case counted once.',[self.row(r,r.code,path='/service',response_due=r.response_due,resolution_due=r.resolution_due) for r in breached])
        # Stock return receipts are operation-linked, not requested RMA quantities.
        return_events=[r for r in self.all(care.Event,care.Event.kind=='return_received') if self.in_period(r.created_at)]
        self.metric('service','returns','Return receipts',len(return_events),'count','Actual warehouse return receipt events in period, not requested or approved RMA quantities.',[self.row(r,str(r.case_id),path='/service',recorded_at=r.created_at,receipt=r.data.get('receipt',{})) for r in return_events])
        notes=self.all(fin.Document,fin.Document.kind=='credit_note',fin.Document.status=='posted',fin.Document.posted_on>=self.start,fin.Document.posted_on<=self.end) if self.active else []
        self.metric('service','credit_notes','Posted credit notes',sum((r.amount for r in notes),ZERO) if self.active else None,'money','Posted customer credit notes including GST in period, across all credit reasons.',[self.row(r,r.code,r.amount,path='/finance',posted_on=r.posted_on) for r in notes])

    def output(self):
        return c.encode(dict(starts_on=self.start,ends_on=self.end,current_as_of=self.today,generated_at=utcnow(),timezone=self.settings.timezone,currency=self.settings.currency,finance_active=self.active,sections=SECTIONS,metrics=self.metrics,groups=self.groups))
