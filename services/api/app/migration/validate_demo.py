"""Read-only verification of the provisioned demo; never replay seed transactions."""
import json
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace
import uuid
from sqlalchemy import select,func,text
import app.main  # Register the existing model metadata; do not start API workers.
from app.db.models import Company,utcnow
from app.db.session import SessionLocal
from app.masters import models as master
from app.commerce.models import ProductMedia
from app.wms.models import Balance,Ledger
from app.finance import models as finance,posting
from .models import DemoRun,Project
from .demo import NAME

ROOT=Path(__file__).resolve().parents[4]

def report(db,run):
    company=db.get(Company,run.company_id)
    if not company or company.name!=NAME or run.dataset_version!='india-v1':
        raise ValueError('Only the explicitly provisioned India demo may be checked.')
    actor=SimpleNamespace(company_id=company.id)
    project=db.get(Project,uuid.UUID(run.manifest['project_id']))
    if not project or project.company_id!=company.id:raise ValueError('Demo opening project is unavailable.')
    counts={key:db.scalar(select(func.count()).select_from(model).where(model.company_id==company.id)) for key,model in {
        'customers':master.Customer,'suppliers':master.Supplier,'products':master.Product,
        'territories':master.Territory,'price_lists':master.PriceList,'product_images':ProductMedia}.items()}
    totals={}
    for row in db.execute(select(Ledger.product_id,Ledger.bin_id,Ledger.bucket,func.sum(Ledger.quantity_in-Ledger.quantity_out),func.sum(Ledger.reserved_delta)).where(Ledger.company_id==company.id).group_by(Ledger.product_id,Ledger.bin_id,Ledger.bucket)):
        totals[tuple(row[:3])]=(row[3],row[4])
    balances={(row.product_id,row.bin_id,row.bucket):(row.quantity,row.reserved) for row in db.scalars(select(Balance).where(Balance.company_id==company.id))}
    stock_ok=all(totals.get(key,(D(0),D(0)))==balances.get(key,(D(0),D(0))) for key in totals.keys()|balances.keys())
    costs={row.id:row.standard_cost for row in db.scalars(select(master.Product).where(master.Product.company_id==company.id))}
    stock_value=sum(((quantity*costs[key[0]]).quantize(D('.01')) for key,(quantity,_) in balances.items() if key[2]!='transit'),D(0))
    stock_difference=posting.balance(db,actor,'STOCK')-stock_value
    trial_difference=db.scalar(select(func.coalesce(func.sum(finance.Entry.debit-finance.Entry.credit),0)).where(finance.Entry.company_id==company.id))
    differences=project.report.get('differences',{})
    expected=project.report.get('expected',{})
    posted=project.report.get('posted',{})
    checks={
        'demo_completed':run.status=='completed',
        'opening_cutover_completed':project.status=='completed',
        'opening_controls_reconciled':set(differences)=={'stock_quantity','stock_value','ar','ap'} and all(D(str(value))==0 for value in differences.values()),
        'posted_openings_match_controls':all(key in posted and key in expected and D(str(posted[key]))==D(str(expected[key])) for key in ('stock_value','ar','ap')),
        'inventory_and_reservations_match_ledger':stock_ok,
        'stock_value_matches_finance':stock_difference==0,
        'trial_balance_balanced':trial_difference==0,
        'sample_master_counts_present':all(counts[key]>=minimum for key,minimum in {'customers':100,'suppliers':20,'products':200,'product_images':200,'territories':5,'price_lists':4}.items()),
    }
    return {'checked_at':utcnow().isoformat(),'company':company.name,'read_only':True,'checks':checks,'passed':all(checks.values()),'counts':counts,
        'approved_opening_controls':expected,'opening_differences':differences,
        'current_trial_balance_difference':str(trial_difference),'current_stock_finance_difference':str(stock_difference)}

def main():
    with SessionLocal() as db:
        db.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
        run=db.scalar(select(DemoRun).where(DemoRun.dataset_version=='india-v1'))
        if not run:raise SystemExit('The separate India demo has not been provisioned.')
        result=report(db,run)
    path=ROOT/'artifacts/step20-current-validation.json';path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(result,indent=2),encoding='utf-8')
    if not result['passed']:raise SystemExit('Demo validation found differences; review artifacts/step20-current-validation.json. No data was changed.')
    print('Read-only demo validation passed: master counts, approved opening controls, inventory/reservations, stock valuation and trial balance reconcile.')

if __name__=='__main__':main()
