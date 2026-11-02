"""Verify an unchanged demo rerun creates no additional business transactions."""
import json
from sqlalchemy import select,func
from app.db.models import Base,User
from app.db.session import SessionLocal
from .models import DemoRun
from .scenarios import main
from .demo import ROOT
TABLES=['customers','suppliers','products','sales_orders','inventory_ledger','finance_documents','finance_journals','procurement_documents','logistics_deliveries']
def snapshot():
    with SessionLocal() as db:
        run=db.scalar(select(DemoRun).where(DemoRun.dataset_version=='india-v1'))
        if not run:raise ValueError('Provision the isolated demo first.')
        return {name:db.scalar(select(func.count()).select_from(Base.metadata.tables[name]).where(Base.metadata.tables[name].c.company_id==run.company_id)) for name in TABLES}
def verify():
    before=snapshot();main();after=snapshot()
    if before!=after:raise ValueError('The unchanged demo rerun created additional business records.')
    with SessionLocal() as db:
        run=db.scalar(select(DemoRun).where(DemoRun.dataset_version=='india-v1'));creator=db.get(User,run.created_by)
        from app.finance.models import Control
        if db.get(Control,creator.company_id):raise ValueError('The provisioning company has Finance active; confirm its independent setup.')
    result={'unchanged_rerun_preserved_business_counts':True,'business_counts':after,'provisioning_company_finance_inactive':True}
    (ROOT/'artifacts/step20-demo-rerun.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print('Demo rerun preserved all business counts; provisioning company Finance remains inactive.')
if __name__=='__main__':verify()
