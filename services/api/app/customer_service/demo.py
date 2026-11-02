"""Explicit Step 12 samples inside the already provisioned India demo company only."""
import uuid
from decimal import Decimal as D
from sqlalchemy import select
from app.db.session import SessionLocal
from app.db.models import AuthSession,utcnow
import jwt
from app.core.config import get_settings
from app.sales.models import SalesOrder
from app.masters.models import Bin
from app.migration.scenarios import Runner

def main():
    r=Runner();r.prefix='service12-'
    try:
        with SessionLocal() as db:
            orders=list(db.scalars(select(SalesOrder).where(SalesOrder.company_id==r.company,SalesOrder.status.in_(['delivered','closed'])).order_by(SalesOrder.code)))
        if not orders:raise ValueError('Complete the demo sales and delivery scenarios first.')
        stories=[
            ('damage','Cups crushed during delivery','The outer carton was compressed during delivery and the rims of several cups are damaged.','Crushed cup rims; unsuitable for restaurant service.'),
            ('quality','Lids do not seal consistently','The takeaway container lids do not seal consistently during our kitchen quality check.','Lids loosen when the containers are stacked.'),
            ('wrong_item','Different packaging size received','Our kitchen received a different packaging size from the item shown on the order confirmation.','Received a different size; please inspect the packing label.'),
            ('short_delivery','One pack missing at kitchen receipt','Our receiving team found one pack missing when reconciling the cartons with the delivery document.','One pack was missing during the kitchen count.'),
            ('billing','Clarification of invoice tax breakup','Our accounts team requested clarification of the GST breakup on this order invoice.','Please explain the tax breakup for this item.'),
            ('late_delivery','Delivery missed breakfast service window','Delivery arrived after the agreed breakfast preparation window. Please review the route planning.','The kitchen received supplies after the service window.')]
        for index,(category,subject,description,issue) in enumerate(stories):
            order=orders[index%len(orders)]
            context=r.client.get('/api/v1/service/orders/'+str(order.id),headers=r.headers('ananya.rao')).json()
            items=[l for l in context['lines'] if D(l['delivered'])>=1]
            if not items:continue
            line=items[0]
            row=r.call('case-'+category,'service/cases',order_id=str(order.id),category=category,priority='high' if category=='quality' else 'normal',
                subject=subject,description=description,complainant='Priya Desai',email='purchase.'+str(index+1)+'@demo.nexahoreca.example.com',phone='+919800001234',
                lines=[{'order_line_id':line['id'],'quantity':'1','issue':issue,'received_description':'Different packaging size shown on the carton label' if category=='wrong_item' else ''}])
            row=r.action('assign-'+category,'service/cases',row,'update',assigned_to=r.users['kavya.reddy'],status='in_progress',message='Our customer service team is reviewing the delivery and invoice evidence.',public=True)
            if category=='billing':
                row=r.action('resolve-'+category,'service/cases',row,'resolve',kind='investigation',reference='DEMO GST clarification',root_cause='Customer required clarification of the taxable value and GST breakup.',message='The invoice tax breakup has been explained and confirmed correct with the accounts contact.')
                r.action('close-'+category,'service/cases',row,'close',message='The accounts contact accepted the explanation and confirmed closure.')
            if category not in ('damage','quality'):continue
            row=r.action('rma-'+category,'service/cases',row,'authorize-return',reference='DEMO approved kitchen return request',lines=[{'order_line_id':line['id'],'quantity':'1'}])
            if category=='quality':continue
            row=r.call('rma-review-'+category,'service/cases/'+row['id']+'/review-return','vikram.menon',version=row['rma']['version'],decision='approve',reference='DEMO independent return review')
            with SessionLocal() as db:
                returns=db.scalar(select(Bin).where(Bin.company_id==r.company,Bin.area_type.in_(['returns','hold']),Bin.is_active).order_by(Bin.code))
                storage=db.scalar(select(Bin).where(Bin.company_id==r.company,Bin.warehouse_id==returns.warehouse_id,Bin.area_type=='storage',Bin.is_active).order_by(Bin.code))
                return_id=str(returns.id);storage_id=str(storage.id)
            row=r.call('receive-'+category,'service/cases/'+row['id']+'/receive','aditya.joshi',version=row['rma']['version'],order_line_id=line['id'],quantity='1',bin_id=return_id,reference='DEMO physical return receipt')
            receipt=row['rma']['lines'][0]['receipts'][0]
            row=r.call('inspect-'+category,'service/cases/'+row['id']+'/inspect','aditya.joshi',version=row['rma']['version'],receipt_id=receipt['id'],result='damaged',findings='The returned cup rims are crushed; the material cannot be used for food service.',reference='DEMO warehouse inspection')
            row=r.call('scrap-'+category,'service/cases/'+row['id']+'/disposition','vikram.menon',version=row['rma']['version'],receipt_id=receipt['id'],disposition='scrap',quantity='1',reference='DEMO independently authorized damaged goods disposal')
            invoices=[i for i in context['invoices'] if i['status']=='posted']
            if invoices:
                row=r.action('resolve-'+category,'service/cases',row,'resolve','vikram.menon',kind='credit_note',invoice_id=invoices[0]['id'],reference='DEMO return credit',root_cause='Carton compression during route handling damaged the cup rims.',message='A credit for the affected goods has been approved after warehouse inspection.')
                credit=r.client.get('/api/v1/finance/documents/'+row['resolution']['credit_note_id'],headers=r.headers('ananya.rao')).json()
                r.action('credit-review-'+category,'finance/documents',credit,'review',decision='approve',reference='DEMO independently checked case credit',note='Verified original invoice, RMA receipt and disposal.')
                r.action('close-'+category,'service/cases',row,'close',message='The damaged goods were inspected and disposed, and the approved credit has been issued.')
        print('Step 12 sample cases are ready in NexaHORECA India Demo only.')
    finally:
        with SessionLocal() as db:
            settings=get_settings()
            for token in r.tokens.values():
                # Cleanup remains possible after a machine sleep expires the access token.
                claims=jwt.decode(token,settings.jwt_secret,algorithms=['HS256'],audience=settings.jwt_audience,issuer=settings.jwt_issuer,options={'verify_exp':False})
                session=db.get(AuthSession,uuid.UUID(claims['sid']))
                if session:session.revoked_at=utcnow()
            db.commit()
        r.client.close()
if __name__=='__main__':main()
