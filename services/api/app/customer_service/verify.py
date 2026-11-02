"""Check isolated sample cases and reconcile inventory/accounting without changing data."""
import json
from decimal import Decimal as D
from sqlalchemy import select,func
from app.db.session import SessionLocal
from app.db.models import Company,User
from app.migration.models import DemoRun
from app.masters.models import Product
from app.wms.models import Balance,Ledger
from app.finance import posting as f
from app.finance.models import Control
from app.core.config import ROOT
from .models import Case,Rma

def main():
    with SessionLocal() as db:
        run=db.scalar(select(DemoRun).where(DemoRun.dataset_version=='india-v1'))
        if not run or db.get(Company,run.company_id).name!='NexaHORECA India Demo':raise ValueError('Provision the isolated India demo first.')
        actor=db.scalar(select(User).where(User.company_id==run.company_id,User.email.like('ananya.rao@%')))
        rows=list(db.scalars(select(Case).where(Case.company_id==run.company_id)))
        categories={key:sum(r.category==key for r in rows) for key in ('wrong_item','short_delivery','damage','quality','billing','late_delivery')}
        if not all(categories.values()):raise ValueError('The demo does not yet cover every complaint category.')
        expected={}
        for row in db.scalars(select(Ledger).where(Ledger.company_id==run.company_id)):
            key=(row.product_id,row.bin_id,row.bucket);expected[key]=expected.get(key,D(0))+row.quantity_in-row.quantity_out
        actual={(r.product_id,r.bin_id,r.bucket):r.quantity for r in db.scalars(select(Balance).where(Balance.company_id==run.company_id))}
        if any(actual.get(key,D(0))!=expected.get(key,D(0)) for key in actual.keys()|expected.keys()):raise ValueError('Inventory ledger and balances do not reconcile.')
        costs={p.id:p.standard_cost for p in db.scalars(select(Product).where(Product.company_id==run.company_id))}
        stock_value=sum(((qty*costs[key[0]]).quantize(D('.01')) for key,qty in actual.items() if key[2]!='transit'),D(0))
        stock_difference=f.balance(db,actor,'STOCK')-stock_value
        difference=sum((f.balance(db,actor,code) for code in f.NAMES),D(0))
        if difference or stock_difference:raise ValueError('Demo Finance and stock value do not reconcile.')
        creator=db.get(User,run.created_by)
        if db.get(Control,creator.company_id):raise ValueError('The provisioning company Finance activation changed.')
        result={'company':'NexaHORECA India Demo','cases':len(rows),'categories':categories,'closed':sum(r.status=='closed' for r in rows),
            'rmas':db.scalar(select(func.count(Rma.id)).where(Rma.company_id==run.company_id)),
            'inventory_ledger_matches_balances':True,'stock_finance_difference':str(stock_difference),'trial_balance_difference':str(difference),
            'provisioning_company_finance_inactive':True}
    (ROOT/'artifacts/step12-demo-verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print('Six complaint categories verified; demo inventory and Finance reconcile. Provisioning company Finance remains inactive.')
if __name__=='__main__':main()
