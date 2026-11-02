"""Resumable demo scenarios exercised through the application's authenticated API."""
import json,uuid,secrets
from datetime import date,timedelta,datetime,timezone
from decimal import Decimal as D
from sqlalchemy import select
from fastapi.testclient import TestClient
from app.main import app
from app.db.session import SessionLocal
from app.db.models import User,Role
from app.masters import models as master,service as ms
from app.crm.models import Prospect
from .models import DemoRun,Project
from .dataset import CITIES,PEOPLE
from .demo import ROOT,NAME

class Runner:
    def __init__(self):
        with SessionLocal() as db:
            self.run=db.scalar(select(DemoRun).where(DemoRun.dataset_version=='india-v1'))
            if not self.run or db.get(__import__('app.db.models',fromlist=['Company']).Company,self.run.company_id).name!=NAME:raise ValueError('Only the explicitly provisioned demo company may receive these scenarios.')
            if db.get(Project,uuid.UUID(self.run.manifest['project_id'])).status!='completed':raise ValueError('Reconcile opening cutover first.')
            self.company=self.run.company_id;self.ident=self.run.id;self.state=dict(self.run.manifest.get('scenario_steps',{}));self.credentials=json.loads(ms.cipher().decrypt(self.run.credentials_encrypted.encode()))
            self.products=list(db.scalars(select(master.Product).where(master.Product.company_id==self.company).order_by(master.Product.code)))
            self.customers=list(db.scalars(select(master.Customer).where(master.Customer.company_id==self.company).order_by(master.Customer.code)))
            self.suppliers=list(db.scalars(select(master.Supplier).where(master.Supplier.company_id==self.company).order_by(master.Supplier.code)))
            self.prospects=list(db.scalars(select(Prospect).where(Prospect.company_id==self.company).order_by(Prospect.email)))
            self.roles={r.code:str(r.id) for r in db.scalars(select(Role).where(Role.company_id.is_(None)))}
            self.users={u.email.split('@')[0]:str(u.id) for u in db.scalars(select(User).where(User.company_id==self.company))}
            self.bins={b.code:str(b.id) for b in db.scalars(select(master.Bin).where(master.Bin.company_id==self.company))}
            self.wh={w.code:str(w.id) for w in db.scalars(select(master.Warehouse).where(master.Warehouse.company_id==self.company))}
            self.territories={t.code:str(t.id) for t in db.scalars(select(master.Territory).where(master.Territory.company_id==self.company))}
            self.term=str(db.scalar(select(master.PaymentTerm.id).where(master.PaymentTerm.company_id==self.company,master.PaymentTerm.code=='NET30')))
        self.client=TestClient(app);self.tokens={};self.day=date.today();self.today=str(self.day)
    def checkpoint(self,key,result):
        self.state[key]=result
        with SessionLocal() as db:
            run=db.get(DemoRun,self.ident);run.manifest={**run.manifest,'scenario_steps':self.state};db.commit()
        return result
    def headers(self,actor):
        if actor not in self.tokens:
            item=next(c for c in self.credentials if c['email'].split('@')[0]==actor)
            response=self.client.post('/api/v1/auth/login',json={'email':item['email'],'password':item['password']})
            if response.status_code!=200:raise ValueError('Demo login failed for '+actor)
            result=response.json()
            if result['user']['company_id']!=str(self.company):raise ValueError('Demo identity crossed company scope.')
            self.tokens[actor]=result['access_token']
        return {'Authorization':'Bearer '+self.tokens[actor]}
    def call(self,key,path,actor='ananya.rao',method='POST',**body):
        key=getattr(self,'prefix','')+key
        if key in self.state:return self.state[key]
        headers=self.headers(actor)
        plain=path.startswith(('admin/','masters/')) or path in ('portal/cart/quote','crm/allocations','crm/targets','crm/locations','crm/work-plans','crm/opportunities','crm/samples','crm/expenses')
        if method in ('POST','PUT') and not plain:body={'command_id':str(uuid.uuid5(self.ident,key)),**body}
        response=self.client.request(method,'/api/v1/'+path,headers=headers,json=body if method!='GET' else None)
        if not response.is_success:raise ValueError(f'{key} ({response.status_code}): '+response.text[:1800])
        return self.checkpoint(key,response.json())
    def upload(self,key,path,filename,raw,actor='ananya.rao'):
        if key in self.state:return self.state[key]
        response=self.client.post('/api/v1/'+path,headers=self.headers(actor),files={'file':(filename,raw,'image/png')})
        if not response.is_success:raise ValueError(key+': '+response.text[:700])
        return self.checkpoint(key,response.json())
    def action(self,key,base,row,verb,actor='ananya.rao',**body):return self.call(key,base+'/'+row['id']+'/'+verb,actor,version=row.get('version',row.get('values',{}).get('version')),**body)
    def user(self,slug,name,role):
        if slug in self.users:return self.users[slug]
        item=next((c for c in self.credentials if c['email'].split('@')[0]==slug),None)
        if not item:
            item={'email':slug+'@demo.nexahoreca.example.com','name':name,'role':role,'password':secrets.token_urlsafe(18)};self.credentials.append(item)
            with SessionLocal() as db:
                run=db.get(DemoRun,self.ident);run.credentials_encrypted=ms.cipher().encrypt(json.dumps(self.credentials).encode()).decode();db.commit()
        result=self.call('user-'+slug,'admin/users',email=item['email'],full_name=name,password=item['password'],role_ids=[self.roles[role]])
        self.users[slug]=result['id'];return result['id']
    def images(self):
        if 'product-hsn' not in self.state:
            from app.masters.registry import BY_KEY
            from .unit import Unit
            with SessionLocal() as db:
                actor=db.get(User,uuid.UUID(self.users['ananya.rao']));resource=BY_KEY['products']
                for product in db.scalars(select(master.Product).where(master.Product.company_id==self.company)):
                    values=ms.values(resource,product,actor);values['hsn_sac']='482369' if 'Paper' in product.description or 'paper' in product.description or 'Bagasse' in product.description else '392410'
                    ms.save(Unit(db),resource,resource.schema(**values),actor,'demo-hsn',product.id)
                db.commit()
            self.checkpoint('product-hsn',{'note':'Illustrative classification only; verify material-specific HSN/GST before real trade.'})
        for n,p in enumerate(self.products):
            path=ROOT/'var/demo-india-v1/images'/(p.code+'.png')
            result=self.upload('image-'+p.code,f'masters/products/{p.id}/files',path.name,path.read_bytes())
            self.call('publish-'+p.code,'commerce/admin/media',attachment_id=result['id'],is_published=True)
        self.call('store','commerce/admin/settings',method='PUT',slug='nexahoreca-india-demo',title=NAME,introduction='Fictional India demo catalogue. Illustrative images and prices.',is_enabled=True)
        print('Published 200 product illustrations.',flush=True)
    def portals(self):
        for n in range(10):
            slug=f'customer.{n+1:02d}';ident=self.user(slug,PEOPLE[n]+' — '+self.customers[40+n].name,'customer')
            self.call('customer-access-'+slug,'commerce/admin/access',user_id=ident,customer_id=str(self.customers[40+n].id))
        for n in range(5):
            slug=f'supplier.{n+1:02d}';ident=self.user(slug,PEOPLE[n]+' — '+self.suppliers[n].name,'supplier')
            self.call('supplier-access-'+slug,'srm/access',user_id=ident,supplier_id=str(self.suppliers[n].id))
        print('Customer and supplier portal access linked.',flush=True)
    def crm(self):
        for ci,city in enumerate(CITIES):
            executive=PEOPLE[10+ci].lower().replace(' ','.');uid=self.users[executive]
            self.call(f'allocation-{ci}','crm/allocations',territory_id=self.territories[city[0]],executive_id=uid,notes='Synthetic demo territory allocation')
            self.call(f'target-{ci}','crm/targets',executive_id=uid,scope='executive',starts_on=self.today,ends_on=str(self.day+timedelta(days=30)),sales_target=650000,collection_target=500000,new_account_target=8,visit_target=60)
            pos={'latitude':city[5],'longitude':city[6],'accuracy_metres':8,'captured_at':datetime.now(timezone.utc).isoformat()}
            self.call(f'start-day-{ci}','crm/attendance/start',executive,position=pos)
            for j in range(4):
                customer=self.customers[ci*20+j];cid=str(customer.id)
                self.call(f'location-{ci}-{j}','crm/locations',customer_id=cid,latitude=city[5],longitude=city[6],notes='Synthetic demo kitchen check-in coordinates')
                plan=self.call(f'plan-{ci}-{j}','crm/work-plans',executive_id=uid,customer_id=cid,title='Packaging replenishment review — '+customer.name,work_date=self.today,route_sequence=j+1,kind=['visit','follow_up','repeat_order_call','visit'][j])
                visit=self.call(f'visit-{ci}-{j}','crm/visits/start',executive,customer_id=cid,position={**pos,'captured_at':datetime.now(timezone.utc).isoformat()})
                self.action(f'visit-finish-{ci}-{j}','crm/visits',visit,'finish',executive,notes='DEMO: reviewed weekly cup and takeaway-box usage; samples requested.',outcome='order_expected',next_action='Send replenishment quotation',follow_up_date=str(self.day+timedelta(days=2)))
                opp=self.call(f'opportunity-{ci}-{j}','crm/opportunities',executive,customer_id=cid,title='Weekly sustainable packaging supply',expected_value=24000+j*6500,probability=60,stage=['qualified','proposal','negotiation','qualified'][j],expected_close_date=str(self.day+timedelta(days=7)))
                self.call(f'sample-{ci}-{j}','crm/samples',executive,customer_id=cid,product_id=str(self.products[j*4].id),quantity=5,outcome='accepted',opportunity_id=opp['id'],notes='Synthetic presentation samples; no physical inventory issue asserted.')
            exp=self.call(f'expense-{ci}','crm/expenses',executive,expense_date=self.today,category='travel',amount=280+ci*45,description='DEMO local field route travel')
            exp=self.action(f'expense-submit-{ci}','crm/expenses',{'id':exp['id'],'version':exp['values']['version']},'decision',executive,action='submit',note='Demo travel receipt')
            self.action(f'expense-approve-{ci}','crm/expenses',{'id':exp['id'],'version':exp['values']['version']},'decision','kavya.reddy',action='approve',note='Synthetic manager review')
            self.call(f'end-day-{ci}','crm/attendance/end',executive,position={**pos,'captured_at':datetime.now(timezone.utc).isoformat()})
        print('CRM visits, plans, opportunities, sampling, expenses and targets created.',flush=True)
    def finance(self):
        bank=self.call('bank','finance/banks',code='DEMO-BANK',name='Demo operating bank',kind='bank',account_last4='1024',opening_balance=2500000,reference='DEMO independent opening bank statement')
        rows=self.call('bank-docs','finance/documents?kind=bank_opening',method='GET')['items']
        for row in rows:self.action('bank-review-'+row['id'],'finance/documents',row,'review','meera.iyer',decision='approve',reference='DEMO checked statement',note='Synthetic independent reconciliation')
        for n in range(8):
            invoice=self.call('opening-ar-list','finance/documents?kind=customer_invoice',method='GET')['items'][n]
            receipt=self.call(f'receipt-{n}','finance/receipts',customer_id=invoice['customer_id'],bank_account_id=bank['id'],amount=1000+n*100,posted_on=self.today,reference=f'DEMO-UPI-AR-{n+1:03d}')
            receipt=self.action(f'receipt-review-{n}','finance/documents',receipt,'review','meera.iyer',decision='approve',reference='DEMO bank evidence',note='Synthetic receipt review')
            self.action(f'receipt-allocation-{n}','finance/documents',receipt,'allocate',reference='DEMO invoice allocation',lines=[{'invoice_id':invoice['id'],'amount':1000+n*100}])
        for n in range(5):
            invoice=self.call('opening-ap-list','finance/documents?kind=supplier_invoice',method='GET')['items'][n]
            payment=self.call(f'opening-payment-{n}','finance/opening-payments',invoice_id=invoice['id'],bank_account_id=bank['id'],amount=2500+n*200,paid_on=self.today,reference=f'DEMO-NEFT-AP-{n+1:03d}')
            self.action(f'opening-payment-review-{n}','finance/documents',payment,'review','meera.iyer',decision='approve',reference='DEMO payment evidence',note='Synthetic independent payment review')
        print('Finance bank, receipts, allocations and opening payable settlements created.',flush=True)
        return bank
    def sales(self):
        packed=[]
        for n in range(24):
            customer=self.customers[40+n%60];products=[self.products[(n*5+j)%200] for j in range(3)];lines=[{'product_id':str(p.id),'quantity':max(25,int(p.conversion_factor)//2)} for p in products]
            if n<10:
                quote=self.call(f'quote-{n}','sales/quotations',customer_id=str(customer.id),lines=lines,delivery_method='delivery',customer_reference=f'DEMO-QUOTE-{n+1}',notes='Synthetic monthly packaging quotation')
                if n<6:
                    quote=self.action(f'quote-submit-{n}','sales/quotations',quote,'submit')
                    if quote['status']=='pending_approval':quote=self.action(f'quote-review-{n}','sales/quotations',quote,'review','vikram.menon',decision='approve',note='Synthetic commercial approval')
                if n<3:order=self.action(f'quote-convert-{n}','sales/quotations',quote,'convert')
                else:continue
            else:order=self.call(f'order-{n}','sales/orders',customer_id=str(customer.id),lines=lines,delivery_method='delivery',source='manual' if n%2 else 'crm',source_reference=f'DEMO-ORDER-{n+1}',notes='Synthetic replenishment demand')
            if n>=21:continue
            if order['status']=='draft':order=self.action(f'confirm-{n}','sales/orders',order,'confirm')
            if n==20:continue
            order=self.action(f'credit-{n}','sales/orders',order,'release-credit')
            if order['status']!='credit_approved':order=self.action(f'credit-approve-{n}','sales/orders',order,'approve-credit','meera.iyer',note='Synthetic credit review')
            if n==19:continue
            order=self.action(f'reserve-{n}','wms/orders',order,'reserve',warehouse_id=self.wh['BLR'])
            if n==18:continue
            order=self.action(f'pick-{n}','wms/orders',order,'pick',staging_bin_id=self.bins['BLR-DISPATCH'],reservation_ids=[r['id'] for r in order['reservations'] if r['status']=='reserved'])
            if n==17:continue
            order=self.action(f'pack-{n}','wms/orders',order,'pack',cartons=3,weight_kg=8,packing_reference=f'DEMO-PACK-{n+1}')
            packed.append(order)
        for n in range(3):
            actor=f'customer.{n+1:02d}';cart=self.call(f'cart-{n}','portal/cart',actor,method='PUT',lines=[{'product_id':str(self.products[n*4].id),'quantity':500}])
            if n<2:
                priced=self.call(f'cart-quote-{n}','portal/cart/quote',actor)
                self.call(f'checkout-{n}','portal/checkout',actor,version=cart['version'],quote_token=priced['quote_token'],customer_reference=f'DEMO-WEB-PO-{n+1}',delivery_method='delivery')
            enquiry=self.call(f'enquiry-{n}','portal/enquiries',actor,title='Custom branded coffee cups',branding_requirements='DEMO: one-colour cafe logo on kraft cups; provide a quotation.',quantity=10000+n*5000,unit='pieces',product_id=str(self.products[8].id))
            self.action(f'enquiry-submit-{n}','portal/enquiries',enquiry,'submit',actor)
        print('Quotations, orders, WMS reservations/picking/packing and storefront orders created.',flush=True)
        return packed
    def procurement(self,bank):
        if 'po-ack-0' in self.state:
            self.action('correct-initial-demo-po','srm/documents',self.state['po-ack-0'],'cancel',note='Demo generator corrected purchase UOM basis before any receipt. Replaced by correctly priced sourcing scenario.')
        self.prefix='proc2-'
        for n in range(5):
            product=self.products[n*4];supplier=self.suppliers[n];buyer='rohan.kulkarni';manager='nisha.nair';vendor=f'supplier.{n+1:02d}';quantity=int(product.conversion_factor)*3;due=str(self.day+timedelta(days=5));price=str(product.standard_cost)
            req=self.call(f'requirement-{n}','srm/requirements',buyer,product_id=str(product.id),warehouse_id=self.wh['BLR'],quantity=quantity,needed_on=due,note='DEMO weekly replenishment forecast')
            pr=self.call(f'requisition-{n}','srm/requisitions',buyer,needed_on=due,lines=[{'requirement_id':req['id'],'quantity':quantity}])
            pr=self.action(f'pr-submit-{n}','srm/documents',pr,'submit',buyer)
            pr=self.action(f'pr-review-{n}','srm/documents',pr,'review',manager,decision='approve',note='DEMO independent purchasing review')
            rfq=self.call(f'rfq-{n}','srm/rfqs',buyer,requisition_id=pr['id'],closes_on=self.today,supplier_ids=[str(supplier.id)],use_purchase_uom=False,terms='DEMO delivered offer per base unit, standard credit terms')
            rfq=self.action(f'rfq-distribute-{n}','srm/documents',rfq,'distribute',buyer)
            quote=self.call(f'supplier-quote-{n}','supplier/quotations',vendor,rfq_id=rfq['id'],supplier_reference=f'DEMO-OFFER-{n+1}',valid_until=str(self.day+timedelta(days=14)),delivery_on=due,lead_time_days=5,payment_term_id=self.term,freight=0,lines=[{'rfq_line_id':row['id'],'unit_price':price,'tax_rate':18} for row in rfq['lines']])
            if n==4:continue
            award=self.call(f'award-{n}','srm/awards',buyer,quotation_id=quote['id'],note='DEMO suitable delivered commercial offer')
            award=self.action(f'award-review-{n}','srm/documents',award,'review',manager,decision='approve',note='DEMO independently reviewed award')
            po=self.call(f'po-{n}','srm/purchase-orders',buyer,award_id=award['id'])
            po=self.action(f'po-submit-{n}','srm/documents',po,'submit',buyer)
            po=self.action(f'po-review-{n}','srm/documents',po,'review',manager,decision='approve',note='DEMO independently approved purchase order')
            po=self.action(f'po-ack-{n}','supplier/documents',po,'acknowledge',vendor,decision='accept',promised_delivery_on=due)
            asn=self.call(f'asn-{n}','supplier/asns',vendor,purchase_order_id=po['id'],dispatch_on=self.today,estimated_arrival=due,carrier='Demo Deccan Road Logistics',tracking_reference=f'DEMO-LR-{n+1}',lines=[{'po_line_id':po['lines'][0]['id'],'quantity':quantity}])
            if n==3:continue
            grn=self.call(f'grn-{n}','wms/receiving',purchase_order_id=po['id'],asn_id=asn['id'],supplier_id=str(supplier.id),supplier_po_reference=po['code'],delivery_reference=f'DEMO-GRN-{n+1}',bin_id=self.bins['BLR-RECEIVING'],lines=[{'product_id':str(product.id),'purchase_order_line_id':po['lines'][0]['id'],'expected_quantity':quantity,'received_quantity':quantity}])
            receipts=self.call(f'grn-lines-{n}','srm/receipts?purchase_order_id='+po['id'],buyer,method='GET');receipt=next(r for r in receipts if r['grn_id']==grn['id'])
            self.call(f'qc-{n}','wms/qc',receipt_line_id=receipt['id'],product_id=str(product.id),bin_id=self.bins['BLR-RECEIVING'],accepted_quantity=quantity,note='DEMO acceptance of synthetic inbound goods')
            self.call(f'putaway-{n}','wms/putaway',receipt_line_id=receipt['id'],product_id=str(product.id),source_bin_id=self.bins['BLR-RECEIVING'],target_bin_id=self.bins['BLR-STORAGE'],quantity=quantity)
            bill=self.call(f'supplier-bill-{n}','supplier/invoices',vendor,purchase_order_id=po['id'],supplier_invoice_number=f'DEMO-SUPINV-{n+1}',invoice_date=self.today,declared_total=str((D(quantity)*product.standard_cost*D('1.18')).quantize(D('.01'))),freight=0,lines=[{'po_line_id':po['lines'][0]['id'],'quantity':quantity,'unit_price':price,'tax_rate':18}])
            bill=self.action(f'bill-match-{n}','srm/documents',bill,'match','meera.iyer')
            bill=self.action(f'bill-submit-{n}','srm/documents',bill,'submit-invoice','meera.iyer')
            bill=self.action(f'bill-review-{n}','srm/documents',bill,'review','arjun.shah',decision='approve',note='DEMO independent three-way match review')
            if n<2:
                payment=self.call(f'supplier-payment-{n}','finance/payments',invoice_id=bill['id'],bank_account_id=bank['id'],amount=bill['total_amount'],paid_on=self.today,evidence_reference=f'DEMO-NEFT-CURRENT-{n+1}',note='Synthetic bank settlement')
                self.action(f'supplier-payment-review-{n}','finance/payments',payment,'review','meera.iyer',decision='approve',reference='DEMO checked bank proof',note='Independent synthetic settlement review')
        print('Procurement RFQ > supplier offer > PO > ASN > GRN > invoice/payment scenarios created.',flush=True)
        self.prefix=''
    def logistics(self,packed):
        carrier=self.call('carrier','masters/transporters',code='DEMO-3PL',name='Deccan Road Logistics (Demo)',address={'line1':'82, Demo Logistics Park','city':'Bengaluru','state':'Karnataka','country':'India'})
        driver=self.call('driver','masters/drivers',code='DEMO-DRIVER',name='Karthik Subramanian',user_id=self.users['karthik.subramanian'],license_number='DEMO-LICENCE-NOT-VALID',license_expiry=str(self.day+timedelta(days=365)),transporter_id=carrier['id'])
        vehicle=self.call('vehicle','masters/vehicles',code='DEMO-VAN',name='Bengaluru catering supply van',registration_number='DEMO-KA-VAN-01',vehicle_type='Light commercial vehicle',capacity_kg=1200,driver_id=driver['id'],transporter_id=carrier['id'])
        for n,order in enumerate(packed[:5]):
            delivery=self.call(f'delivery-{n}','logistics/deliveries',order_id=order['id'],planned_date=self.today,latitude=CITIES[0][5],longitude=CITIES[0][6],cod_due=100 if n==0 else 0,note='Synthetic delivery; no actual journey or customer acknowledgement.')
            run=self.call(f'run-{n}','logistics/runs',name=f'Demo Bengaluru delivery run {n+1}',run_date=self.today,warehouse_id=self.wh['BLR'],driver_id=driver['id'],vehicle_id=vehicle['id'],transporter_id=carrier['id'],delivery_ids=[delivery['id']])
            if n==4:continue
            def gps():return {'latitude':CITIES[0][5],'longitude':CITIES[0][6],'accuracy_m':8,'captured_at':datetime.now(timezone.utc).isoformat()}
            run=self.action(f'run-start-{n}','logistics/runs',run,'start','karthik.subramanian',position=gps())
            delivery=run['stops'][0]
            if n!=3:delivery=self.action(f'arrival-{n}','logistics/deliveries',delivery,'check-in','karthik.subramanian',position=gps())
            evidence=[]
            if n!=3:
                image=(ROOT/'var/demo-india-v1/images'/('NH-01-01.png')).read_bytes()
                proof=self.upload(f'pod-photo-{n}',f"logistics/deliveries/{delivery['id']}/evidence?kind=photo",'DEMO-ILLUSTRATION-NOT-REAL-POD.png',image,'karthik.subramanian');evidence=[proof['id']]
            lines=[{'order_line_id':line['order_line_id'],'quantity':0 if n==3 else str((D(line['remaining'])/2).to_integral_value(rounding='ROUND_DOWN')) if n==2 else line['remaining']} for line in delivery['lines']]
            delivery=self.action(f'pod-{n}','logistics/deliveries',delivery,'pod','karthik.subramanian',position=gps(),outcome='failed' if n==3 else 'partial' if n==2 else 'delivered',receiver='' if n==3 else 'DEMO receiver — '+PEOPLE[n],reason='DEMO simulated closed kitchen' if n==3 else 'DEMO partial refusal' if n==2 else '',lines=lines,evidence_ids=evidence,cod_received=100 if n==0 else 0,collection_reference='DEMO-CASH-001' if n==0 else '')
            self.action(f'run-complete-{n}','logistics/runs',run,'complete','karthik.subramanian')
            if n==2:self.action('partial-return','logistics/deliveries',delivery,'return',bin_id=self.bins['BLR-RETURNS'],lines=[{'order_line_id':line['order_line_id'],'quantity':line['remaining']} for line in delivery['lines']],reference='DEMO physical return simulation')
            if n==3:self.action('failed-reschedule','logistics/deliveries',delivery,'reschedule',planned_date=str(self.day+timedelta(days=1)),note='DEMO customer asks for delivery tomorrow')
            if n==0:
                collection=self.call('cod-list','logistics/collections',method='GET')['items'][0]
                self.action('cod-review','logistics/collections',collection,'review','meera.iyer',decision='approve',reference='DEMO cash deposit checked')
                freight=self.call('freight','logistics/freight',run_id=run['id'],invoice_number='DEMO-3PL-FREIGHT-001',amount=750,tax=135,reference='DEMO transporter invoice')
                self.action('freight-review','logistics/freight',freight,'review','meera.iyer',decision='approve',reference='DEMO independently checked freight')
        print('Logistics routes, simulated GPS/POD, partial returns, rescheduling, COD and freight created.',flush=True)
    def onboarding(self):
        self.call('registration-settings','onboarding/settings',slug='nexahoreca-india-demo',title='NexaHORECA India Demo supplier registration',is_enabled=True)
        with SessionLocal() as db:categories=[str(c.id) for c in db.scalars(select(master.SupplierCategory).where(master.SupplierCategory.company_id==self.company).order_by(master.SupplierCategory.code))]
        for n in range(4):
            token=uuid.uuid5(self.ident,'demo-applicant-'+str(n)).hex+uuid.uuid5(self.ident,'demo-applicant-key-'+str(n)).hex;base='/api/v1/public/suppliers/nexahoreca-india-demo'
            def public(key,path,method='POST',payload=None,files=None):
                key='onboarding-'+str(n)+'-'+key
                if key in self.state:return self.state[key]
                response=self.client.request(method,base+path,headers={'X-Onboarding-Key':token},**({'files':files} if files else {'json':payload}))
                if not response.is_success:raise ValueError(key+': '+response.text[:1200])
                return self.checkpoint(key,response.json())
            row=public('start','/start',payload={'receipt_key':token})
            details={'business_name':self.suppliers[n].name,'legal_name':self.suppliers[n].legal_name,'registration_number':f'DEMO-REG-{n+1}','pan':f'DEMOA{1000+n}A','gst_registered':False,'tax_declaration':'DEMO identity only. Illustrative non-registration declaration, not real compliance evidence.','address':{'line1':f'{n+81}, Demo Industrial Road','city':'Bengaluru','state':'Karnataka','country':'India'},'contact_name':PEOPLE[n],'email':self.suppliers[n].email,'phone':f'DEMO-{n+1:05d}','category_ids':[categories[n]],'bank_name':'DEMO BANK — NOT A REAL ACCOUNT','account_holder':self.suppliers[n].legal_name,'ifsc':'DEMO0000001','bank_account':f'DEMO-ACCOUNT-{n+1:03d}'}
            row=public('details','/application','PUT',payload={**details,'version':row['version']})
            if n==3:continue
            for kind in ('pan','registration','bank_proof','compliance'):
                proof=(ROOT/'var/demo-india-v1/images/NH-01-01.png').read_bytes()
                row=public('document-'+kind,f"/documents?kind={kind}&version={row['version']}&expires_on={self.day+timedelta(days=180)}",files={'file':('DEMO-NOT-VALID-'+kind+'.png',proof,'image/png')})
            row=public('submit','/submit',payload={'version':row['version']})
            row=self.action(f'app-link-{n}','onboarding/applications',row,'link','nisha.nair',supplier_id=str(self.suppliers[n].id),note='DEMO canonical supplier identity confirmed')
            if n==2:continue
            internal=self.call(f'app-docs-{n}','onboarding/applications/'+row['id'],method='GET')
            for doc in internal['documents']:
                row=self.action(f'app-verify-{n}-{doc["kind"]}','onboarding/documents',doc,'verify','meera.iyer' if doc['kind']=='bank_proof' else 'rohan.kulkarni',decision='verified',note='DEMO illustration only; simulated document verification, not valid evidence.')
            row=self.action(f'app-procurement-{n}','onboarding/applications',row,'procurement','nisha.nair',decision='accept',evidence_reference='DEMO independent procurement simulation',note='Synthetic supplier capability review')
            row=self.action(f'app-finance-{n}','onboarding/applications',row,'finance','arjun.shah',decision='accept',evidence_reference='DEMO bank evidence simulation',note='Synthetic finance verification; no actual bank account')
            if n==1:continue
            row=self.action('app-approval','onboarding/applications',row,'approve',valid_until=str(self.day+timedelta(days=90)),note='DEMO independent approval; fictional supplier')
            self.action('app-activation','onboarding/applications',row,'activate',note='DEMO activate canonical supplier')
        print('Supplier registration applications, illustrative documents, reviews and activation created.',flush=True)
    def commercial_followups(self,bank):
        for n in range(10):self.call(f'repeat-profile-{n}','sales/repeat-profiles',customer_id=str(self.customers[40+n].id),product_id=str(self.products[199-n].id),cycle_days=7+n%3*7,reminder_days_before=2)
        rows=self.call('current-customer-invoices','finance/documents?kind=customer_invoice',method='GET')['items']
        for n,row in enumerate(rows):
            if row['kind']=='customer_invoice' and row['status']=='pending_tax':
                state=row['data'].get('customer',{}).get('billing_address',{}).get('state','Karnataka');code={'Karnataka':'29','Telangana':'36','Tamil Nadu':'33','Maharashtra':'27'}.get(state,'29')
                rows[n]=self.action('sales-tax-review-'+row['id'],'finance/documents',row,'tax-review','meera.iyer',place_of_supply=code,itc_eligible=False,reference='DEMO reviewed illustrative tax assumptions')
        invoice=next(row for row in rows if row['kind']=='customer_invoice' and row['status']=='posted')
        note=self.call('customer-credit-note','finance/credit-notes',invoice_id=invoice['id'],reference='DEMO-GOODWILL-CREDIT',note='Synthetic commercial quality allowance; no physical stock return implied.',lines=[{'line_key':invoice['data']['lines'][0]['key'],'quantity':1}])
        self.action('customer-credit-review','finance/documents',note,'review','meera.iyer',decision='approve',reference='DEMO reviewed allowance',note='Independent synthetic commercial review')
        receipt=self.call('unallocated-customer-receipt','finance/receipts',customer_id=str(self.customers[49].id),bank_account_id=bank['id'],amount=500,posted_on=self.today,reference='DEMO-EXCESS-CUSTOMER-RECEIPT')
        receipt=self.action('excess-receipt-review','finance/documents',receipt,'review','meera.iyer',decision='approve',reference='DEMO checked receipt',note='Synthetic excess receipt')
        refund=self.call('customer-refund','finance/refunds',credit_id=receipt['id'],bank_account_id=bank['id'],amount=150,posted_on=self.today,reference='DEMO-CUSTOMER-REFUND',note='Synthetic refund of unallocated overpayment')
        self.action('customer-refund-review','finance/documents',refund,'review','meera.iyer',decision='approve',reference='DEMO bank refund evidence',note='Independent refund review')
        ap=self.call('ap-for-debit','finance/documents?kind=supplier_invoice',method='GET')['items']
        unpaid=next(row for row in ap if row['kind']=='supplier_invoice' and row['status']=='posted' and D(row['unallocated'])>100)
        debit=self.call('supplier-debit-note','finance/debit-notes',invoice_id=unpaid['id'],amount=100,tax=18,reference='DEMO-SUPPLIER-ALLOWANCE',note='Synthetic supplier commercial allowance')
        self.action('supplier-debit-review','finance/documents',debit,'review','meera.iyer',decision='approve',reference='DEMO supplier credit checked',note='Independent supplier credit review')
        for n,row in enumerate(ap):
            if row['kind']=='supplier_invoice' and row['status']=='posted':
                current=self.call('purchase-tax-source-'+row['id'],'finance/documents/'+row['id'],method='GET')
                self.action(f'purchase-tax-{n}','finance/documents',current,'tax-review','meera.iyer',place_of_supply='29',itc_eligible=True,reference='DEMO illustrative GST classification')
        book=self.call('bank-book-for-statement','finance/book-lines',method='GET');book=[row for row in book if row['bank_account_id']==bank['id']]
        statement=self.call('bank-statement','finance/bank-statements',bank_account_id=bank['id'],starts_on=self.today,ends_on=self.today,opening_balance=2500000,closing_balance=str(D(2500000)+sum(D(row['amount']) for row in book)),reference='DEMO-SYNTHETIC-BANK-STATEMENT',lines=[{'booked_on':row['posted_on'],'transaction_reference':f'DEMO-BANK-LINE-{n+1:03d}','amount':row['amount']} for n,row in enumerate(book)])
        for line in statement['lines']:
            n=int(line['reference'].rsplit('-',1)[-1])-1
            self.call('bank-match-'+str(n),'finance/match',bank_line_id=line['id'],entry_ids=[book[n]['id']],reference='DEMO reconciliation evidence')
        refreshed=self.call('bank-statement-refreshed','finance/bank-statements',method='GET');current=next(s for s in refreshed if s['id']==statement['id'])
        self.action('close-bank-statement','finance/bank-statements',current,'close','meera.iyer',reference='DEMO independent reconciliation close')
        print('Repeat profiles, credit/debit notes, refund, GST verification and bank reconciliation created.',flush=True)
    def warehouse(self):
        for city in ['BLR','HYD','BOM']:
            zone=self.call('zone-'+city,'masters/zones',code=city+'-A',name=city+' primary storage zone',warehouse_id=self.wh[city],area_type='storage')
            rack=self.call('rack-'+city,'masters/racks',code=city+'-A01',name=city+' rack A01',zone_id=zone['id'])
            bin=self.call('rack-bin-'+city,'masters/bins',code=city+'-A01-01',name=city+' rack A01 lower shelf',warehouse_id=self.wh[city],zone_id=zone['id'],rack_id=rack['id'],area_type='storage')
            if city=='BLR':
                self.call('demo-bin-transfer','wms/bin-transfer',product_id=str(self.products[199].id),source_bin_id=self.bins['BLR-STORAGE'],target_bin_id=bin['id'],quantity=10,note='DEMO rack putaway movement')
        transfer=self.call('demo-stock-transfer','wms/stock-transfer',product_id=str(self.products[198].id),source_bin_id=self.bins['BLR-STORAGE'],target_bin_id=self.bins['HYD-STORAGE'],quantity=20,note='DEMO distribution centre balancing')
        self.action('demo-stock-transfer-receive','wms/operations',transfer,'receive-transfer',note='Synthetic destination receipt')
        self.call('demo-damage','wms/disposition',product_id=str(self.products[197].id),bin_id=self.bins['BLR-STORAGE'],source_bucket='available',target_bucket='damage',quantity=3,note='DEMO torn outer packaging quarantine')
        count=self.call('demo-cycle-count','wms/cycle-count','aditya.joshi',product_id=str(self.products[196].id),bin_id=self.bins['BLR-STORAGE'],bucket='available',note='DEMO weekly physical count simulation')
        count=self.action('demo-count-submit','wms/operations',count,'submit-count','aditya.joshi',counted_quantity=str(D(count['data']['expected_quantity'])-1),note='DEMO one unit count variance')
        self.action('demo-count-review','wms/operations',count,'review','vikram.menon',decision='approve',note='DEMO independently reviewed count variance')
        print('Warehouse racks, bin/warehouse transfers, damage quarantine and reviewed cycle count created.',flush=True)
    def finish(self):
        with SessionLocal() as db:
            from sqlalchemy import func
            from app.db.models import Base
            from app.finance import posting as f
            from app.wms.models import Balance,Ledger
            counts={table.name:db.scalar(select(func.count()).select_from(table).where(table.c.company_id==self.company)) for table in Base.metadata.sorted_tables if 'company_id' in table.c}
            actor=db.get(User,uuid.UUID(self.users['ananya.rao']))
            difference=sum((f.balance(db,actor,code) for code in f.NAMES),D(0))
            quantities={}
            for ledger in db.scalars(select(Ledger).where(Ledger.company_id==self.company)):
                key=(ledger.product_id,ledger.bin_id,ledger.bucket);quantities[key]=quantities.get(key,D(0))+ledger.quantity_in-ledger.quantity_out
            balances={(b.product_id,b.bin_id,b.bucket):b.quantity for b in db.scalars(select(Balance).where(Balance.company_id==self.company))}
            stock_ok=all(quantities.get(key,D(0))==balances.get(key,D(0)) for key in quantities.keys()|balances.keys())
            costs={p.id:p.standard_cost for p in db.scalars(select(master.Product).where(master.Product.company_id==self.company))}
            stock_value=sum((quantity*costs[key[0]]).quantize(D('.01')) for key,quantity in balances.items() if key[2]!='transit')
            stock_difference=f.balance(db,actor,'STOCK')-stock_value
            if difference or stock_difference or not stock_ok or counts['customers']!=100 or counts['suppliers']!=20 or counts['products']!=200:raise ValueError('Demo validation failed; do not declare the dataset complete.')
            run=db.get(DemoRun,self.ident);run.status='completed';run.manifest={**run.manifest,'scenarios_complete':True,'actual_counts':counts,'validation':{'trial_balance_difference':str(difference),'inventory_ledger_matches_balances':stock_ok,'stock_finance_difference':str(stock_difference),'checked_at':datetime.now(timezone.utc).isoformat()}};db.commit()
            (ROOT/'var/demo-india-v1/private-logins.json').write_text(ms.cipher().decrypt(run.credentials_encrypted.encode()).decode(),encoding='utf-8')
            public={k:v for k,v in run.manifest.items() if k!='scenario_steps'};(ROOT/'var/demo-india-v1/manifest.json').write_text(json.dumps(public,indent=2),encoding='utf-8')
            (ROOT/'artifacts/step20-demo-validation.json').write_text(json.dumps(public,indent=2),encoding='utf-8')
        self.client.close()

def main():
    runner=Runner();runner.images();runner.portals();runner.crm();bank=runner.finance();packed=runner.sales();runner.procurement(bank);runner.logistics(packed);runner.onboarding();runner.commercial_followups(bank);runner.warehouse();runner.finish()
if __name__=='__main__':main()
