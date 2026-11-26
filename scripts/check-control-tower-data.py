"""Read-only reconciliation against the explicitly designated India demo company."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"services"/"api"))
from datetime import timedelta
from decimal import Decimal as D
from sqlalchemy import select
from app.db.session import SessionLocal
from app.db.models import User,Role
from app.migration.models import DemoRun
from app.control_tower.service import Report
from app.sales.common import today
with SessionLocal() as db:
    demo=db.scalar(select(DemoRun).where(DemoRun.dataset_version=='india-v1'))
    if not demo:raise RuntimeError('Provision the India demo before this check.')
    user=db.scalar(select(User).where(User.company_id==demo.company_id,User.roles.any(Role.code=='owner')))
    day=today(db,user);report=Report(db,user,day-timedelta(days=90),day).build()
    metrics={r['key']:r for r in report.metrics}
    for key in ('revenue','margin','stock_value','ar','ap','cash','working_capital','open_po_value','logistics_cost','credit_notes','sales_revenue'):
        value=metrics[key]['value']
        if value is not None:
            actual=sum((D(str(r['value'])) for r in report.evidence[key] if r.get('value') is not None),D(0))
            assert abs(actual-D(value))<D('.0001'),key
    for dimension in ('territory','executive','customer','product','category'):
        assert sum((r['value'] for r in report.groups if r['dimension']==dimension),D(0))==metrics['sales_revenue']['value'],dimension
    print('Demo read-only reconciliation passed:',len(report.metrics),'KPIs; five sales dimensions; accounting and source contribution totals agree.')
