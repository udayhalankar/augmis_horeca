"""Idempotent approval examples in the explicitly provisioned India demo company."""
import uuid
import jwt
from decimal import Decimal as D
from sqlalchemy import select
from app.core.config import get_settings
from app.db.models import AuthSession,utcnow
from app.db.session import SessionLocal
from app.migration.scenarios import Runner
from .models import Request

def main():
    runner=Runner();runner.prefix='approval13-'
    try:
        runner.call('expense-matrix','approvals/matrices',name='India demo · travel claims ₹5,000–₹7,000',module='crm',approval_type='expense',priority=10,
            minimum_amount='5000',maximum_amount='7000',steps=[{'role':'owner','hours':24,'escalation_role':'system_admin'},{'role':'owner','hours':24,'escalation_role':'system_admin'}])
        today=runner.client.get('/api/v1/sales/overview',headers=runner.headers('ananya.rao')).json()['today']
        expense=runner.call('travel-expense','crm/expenses',executive_id=runner.users['kavya.reddy'],expense_date=today,category='travel',amount='6200',description='DEMO: intercity restaurant account review trip; supporting travel statement to be checked by two independent managers.')
        expense=runner.call('expense-submit','crm/expenses/'+expense['id']+'/decision','kavya.reddy',version=expense['values']['version'],action='submit',note='DEMO travel claim submitted with visit evidence.')
        runner.call('refresh','approvals/refresh')
        with SessionLocal() as db:
            request=db.scalar(select(Request).where(Request.company_id==runner.company,Request.source=='expense',Request.source_id==uuid.UUID(expense['id'])).order_by(Request.created_at.desc()))
            ident=str(request.id);version=request.version
        runner.call('expense-level-one','approvals/requests/'+ident+'/decision',version=version,action='approve',note='DEMO: first manager checked visit purpose, itinerary and claim total. Await independent final owner review.')
        product=next(p for p in runner.products if p.is_active)
        runner.call('price-proposal','approvals/proposals',kind='price',target_id=str(product.id),target_version=product.version,
            value=str((product.standard_selling_price*D('1.04')).quantize(D('.01'))),reason='DEMO: supplier paper-cost increase; proposed 4% standard-price change awaits independent review.')
        customer=runner.customers[5]
        proposal=runner.call('credit-proposal','approvals/proposals',kind='credit_limit',target_id=str(customer.id),target_version=customer.version,value=str(customer.credit_limit+D('5000')),reason='DEMO: restaurant requests increased monthly packaging credit; trading references need verification.')
        runner.call('credit-clarification','approvals/requests/'+proposal['id']+'/decision','meera.iyer',version=proposal['version'],action='clarify',note='DEMO: provide current trading references and confirm the restaurant purchase forecast before credit review.')
        customer=runner.customers[6]
        proposal=runner.call('declined-proposal','approvals/proposals',kind='credit_limit',target_id=str(customer.id),target_version=customer.version,value=str(customer.credit_limit+D('10000')),reason='DEMO: requested seasonal credit increase for banquet packaging.')
        runner.call('credit-rejection','approvals/requests/'+proposal['id']+'/decision','meera.iyer',version=proposal['version'],action='reject',note='DEMO: current evidence does not support the proposed seasonal exposure. Existing credit limit is retained.')
        print('Step 13 approval examples are ready in NexaHORECA India Demo only. No balances or product prices were changed.')
    finally:
        settings=get_settings()
        with SessionLocal() as db:
            for token in runner.tokens.values():
                claims=jwt.decode(token,settings.jwt_secret,algorithms=['HS256'],issuer=settings.jwt_issuer,audience=settings.jwt_audience,options={'verify_exp':False})
                session=db.get(AuthSession,uuid.UUID(claims['sid']))
                if session:session.revoked_at=utcnow()
            db.commit()
        runner.client.close()

if __name__=='__main__':main()
