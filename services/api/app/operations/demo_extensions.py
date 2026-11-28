"""Explicit, replayable examples confined to the existing fictional India demo."""
import json,uuid,time,jwt
from datetime import timedelta
from decimal import Decimal as D
from sqlalchemy import select
from app.db.session import SessionLocal
from app.db.models import Company,User
from app.masters import models as master,service as masters
from app.migration.models import DemoRun
from app.migration.scenarios import Runner,ROOT

class ExtensionRunner(Runner):
    def headers(self,actor):
        token=self.tokens.get(actor)
        # Only schedule re-authentication here; every API still verifies the JWT.
        if token and jwt.decode(token,options={'verify_signature':False}).get('exp',0)<time.time()+60:
            self.tokens.pop(actor,None)
        return super().headers(actor)

def main():
    runner=ExtensionRunner();runner.prefix='es11-20-'
    try:
        with SessionLocal() as db:
            company=db.get(Company,runner.company)
            if company.name!='NexaHORECA India Demo':raise ValueError('Only the explicitly provisioned fictional India demo may be extended.')
        runner.user('es11.supply.head','Dev Malhotra · Supply Chain Head','supply_chain_head')
        product=next(p for p in runner.products if 'Single Wall Hot Cup' in p.name and '250 ml' in p.name)
        supplier=next(s for s in runner.suppliers if s.is_active and s.status=='approved')
        warehouse=runner.wh['BLR'];base=runner.bins['BLR-STORAGE']
        current=runner.client.get('/api/v1/masters/products/'+str(product.id),headers=runner.headers('ananya.rao')).json()
        runner.call('cup-measures','masters/products/'+str(product.id),method='PUT',**{**current['values'],'storage_profile':{'weight_kg':'0.005'},'commerce_policy':{'out_of_stock':'allow_backorder','backorder_lead_days':7}})
        zone=runner.call('zone','masters/zones',code='ES11-BLR',name='DEMO Bengaluru capacity acceptance zone',warehouse_id=warehouse,area_type='storage')
        rack=runner.call('rack','masters/racks',code='ES11-BLR-A',name='DEMO cup storage rack',zone_id=zone['id'])
        bins={}
        for index,(key,capacity,blocked) in enumerate([('FULL','0.5',False),('PARTIAL','1',False),('VACANT','1',False),('BLOCKED','1',True),('UNKNOWN',None,False)]):
            cfg={'layout_configured':True,'x':index,'y':0,'width':1,'height':1,'capacity_basis':'weight_kg' if capacity else 'unknown','capacity':capacity,'blocked':blocked}
            bins[key]=runner.call('bin-'+key,'masters/bins',code='ES11-'+key,name='DEMO '+key.title()+' capacity example',warehouse_id=warehouse,zone_id=zone['id'],rack_id=rack['id'],area_type='storage',storage=cfg)
        for key,qty in [('FULL',100),('PARTIAL',50)]:
            runner.call('stock-'+key,'wms/bin-transfer',product_id=str(product.id),source_bin_id=base,target_bin_id=bins[key]['id'],quantity=qty,note='DEMO: relocate existing cup stock; 5g fictional planning weight per cup, no added stock or financial value.')
        pin=runner.call('area-pin','locations/confirm',address='DEMO Indiranagar Bengaluru business discovery centre',latitude=12.9784,longitude=77.6408,source='map_pin',reason='DEMO planning area only; not physical attendance evidence')
        territory_id=runner.territories['BLR']
        policy=runner.client.get('/api/v1/crm/discovery/policy',headers=runner.headers('ananya.rao')).json()
        runner.call('discovery-policy','crm/discovery/policy',method='PUT',version=policy['version'],enabled=False,provider_terms_acknowledged=False,maximum_radius_metres=1000,areas=[{'territory_id':territory_id,'location_id':pin['id'],'radius_metres':5000}],reason='DEMO configured territory; manager must review provider terms and enable before external searches.')
        start=runner.today;end=str(runner.day+timedelta(days=90));due=str(runner.day+timedelta(days=10))
        def source(key,name):
            return runner.call(key,'srm/agreements','rohan.kulkarni',name=name,supplier_id=str(supplier.id),product_id=str(product.id),warehouse_id=warehouse,payment_term_id=runner.term,starts_on=start,ends_on=end,maximum_quantity=500,unit_price=str(product.standard_cost),tax_rate=str(product.gst_rate),note='DEMO fixed base-unit price, terms and maximum quantity; synthetic commercial agreement requires independent review.')
        agreement=source('source-approved','DEMO Bengaluru café cup repeat-purchase source')
        approvals=runner.client.get('/api/v1/approvals/requests?view=all&approval_type=approved_source',headers=runner.headers('ananya.rao')).json()['items']
        review=next(r for r in approvals if r['source_id']==agreement['id'])
        runner.call('source-review','approvals/requests/'+review['id']+'/decision','nisha.nair',version=review['version'],action='approve',note='DEMO independent procurement head checked fixed terms, supplier eligibility, validity and 500-base-unit ceiling.')
        source('source-pending','DEMO supplier source awaiting independent review')
        req=runner.call('manual-demand','srm/requirements','rohan.kulkarni',product_id=str(product.id),warehouse_id=warehouse,quantity=100,needed_on=due,purpose_reference='ES11-DEMO-APPROVED-SOURCE',note='DEMO approved catalogue exception for a café launch; use the existing supplier source.')
        pr=runner.call('requisition','srm/requisitions','rohan.kulkarni',needed_on=due,lines=[{'requirement_id':req['id'],'quantity':100}])
        pr=runner.action('requisition-submit','srm/documents',pr,'submit','rohan.kulkarni',note='DEMO independently reviewed purchase demand')
        pr=runner.action('requisition-review','srm/documents',pr,'review','nisha.nair',decision='approve',note='DEMO independent buyer demand and cost review')
        po=runner.call('call-off','srm/agreements/call-off','rohan.kulkarni',agreement_id=agreement['id'],requisition_id=pr['id'],requisition_version=pr['version'],note='DEMO repeat purchase under approved source without a fresh RFQ.')
        po=runner.action('po-submit','srm/documents',po,'submit','rohan.kulkarni',note='DEMO standard PO submitted for independent approval')
        po=runner.action('po-review','srm/documents',po,'review','nisha.nair',decision='approve',note='DEMO independent PO approval; supplier acknowledgement remains outstanding.')
        store=runner.client.get('/api/v1/commerce/admin/settings',headers=runner.headers('ananya.rao')).json()
        runner.call('store-policy','commerce/admin/settings',method='PUT',**{k:store[k] for k in ('slug','title','introduction','is_enabled','version')},fulfilment={'out_of_stock':'allow_backorder','warehouse_ids':[warehouse],'disclose_quantity':False,'fulfilment_policy':'wait_complete'})
        for index,policy_name in enumerate(['hide','show_unavailable']):
            candidate=runner.products[-1-index];current=runner.client.get('/api/v1/masters/products/'+str(candidate.id),headers=runner.headers('ananya.rao')).json()
            runner.call('item-policy-'+policy_name,'masters/products/'+str(candidate.id),method='PUT',**{**current['values'],'commerce_policy':{'out_of_stock':policy_name}})
        runner.call('replenishment-policy','masters/replenishment-policies',code='ES11-CUP-BLR',name='DEMO Bengaluru café cup uncovered demand',product_id=str(product.id),warehouse_id=warehouse,auto_replenish=True,reorder_level=50,safety_stock=20,target_stock=250,purchase_pack=1,minimum_purchase=1,lead_time_days=7,buyer_id=runner.users['rohan.kulkarni'],preferred_supplier_id=str(supplier.id),supplier_required=True)
        customer=next(c for c in reversed(runner.customers) if str(c.territory_id)==territory_id and c.is_active and c.status=='active' and c.credit_limit>=100000)
        login=runner.user('es11.restaurant.buyer','Pranav Deshpande · Café Purchasing','customer')
        runner.call('customer-access','commerce/admin/access',user_id=login,customer_id=str(customer.id),is_active=True)
        if 'es11-20-backorder-checkout' not in runner.state:
            from app.commerce.fulfilment import availability
            with SessionLocal() as db:
                state=availability(db,db.get(master.Product,product.id))
                quantity=str(D(state['available_quantity'])+D(100))
            cart=runner.client.get('/api/v1/portal/cart',headers=runner.headers('es11.restaurant.buyer')).json()
            runner.call('backorder-cart','portal/cart','es11.restaurant.buyer',method='PUT',version=cart['version'],lines=[{'product_id':str(product.id),'quantity':quantity,'uom_id':str(product.sales_uom_id)}])
            offer=runner.client.post('/api/v1/portal/cart/quote',headers=runner.headers('es11.restaurant.buyer')).json()
            if 'quote_token' not in offer:raise ValueError('Demo backorder quotation needs pricing/account review; no checkout was attempted.')
            runner.call('backorder-checkout','portal/checkout','es11.restaurant.buyer',version=offer['cart']['version'],quote_token=offer['quote_token'],customer_reference='DEMO-ES11-CAFÉ-WAIT',accept_backorder=True,notes='DEMO explicitly acknowledged shortage and unknown dispatch date. Standard stock, credit, PR and approval controls remain applicable.')
        with SessionLocal() as db:
            run=db.get(DemoRun,runner.ident)
            run.manifest={**run.manifest,'extended_es11_20':{'capacity_bins':{key:value['id'] for key,value in bins.items()},'source_agreement':agreement['id'],'purchase_order':po['id'],'backorder':runner.state.get('es11-20-backorder-checkout',{}).get('id'),'discovery_policy':'configured_disabled_pending_provider_review','stock_change':'Existing stock relocated only; SKU/customer/supplier counts preserved.'}}
            private=masters.cipher().decrypt(run.credentials_encrypted.encode()).decode()
            (ROOT/'var/demo-india-v1/private-logins.json').write_text(private,encoding='utf-8')
            db.commit()
        print('Isolated India demo extended: five capacity states, location policy, leadership login, approved/pending repeat sources and standard PR/PO chain. Existing master counts preserved.')
    finally:runner.client.close()

if __name__=='__main__':main()
