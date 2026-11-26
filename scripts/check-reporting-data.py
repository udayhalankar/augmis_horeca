"""Read-only checks across the explicitly designated India demo company."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'services'/'api'))
from datetime import timedelta
from decimal import Decimal as D
from sqlalchemy import select
from app.db.session import SessionLocal
from app.db.models import User,Role
from app.migration.models import DemoRun
from app.sales.common import today
from app.reporting.catalog import REPORTS
from app.reporting.service import Context,filtered,present,totals
from app.reporting.exports import csv_bytes,xlsx_bytes
from app.reporting.executive import Report
import csv,io,zipfile,json
from xml.etree import ElementTree as ET
result={}
with SessionLocal() as db:
    demo=db.scalar(select(DemoRun).where(DemoRun.dataset_version=='india-v1'))
    if not demo:raise RuntimeError('Provision the designated India demo first.')
    user=db.scalar(select(User).where(User.company_id==demo.company_id,User.roles.any(Role.code=='owner')))
    day=today(db,user);start=day-timedelta(days=90)
    tower=Report(db,user,start,day).build()
    for definition in REPORTS:
        context=Context(db,user,definition,start,day)
        rows=context.load();data=present(context,rows,{})
        encoded=csv_bytes(definition,rows)
        assert len(list(csv.reader(io.StringIO(encoded.decode('utf-8-sig')))))==len(rows)+1
        book=xlsx_bytes(definition,rows,data)
        with zipfile.ZipFile(io.BytesIO(book)) as archive:
            for name in archive.namelist():ET.fromstring(archive.read(name))
        if definition.key=='invoiced-sales':
            assert sum((D(row['net']) for row in rows),D(0))==next(m['value'] for m in tower.metrics if m['key']=='sales_revenue')
        result[definition.key]={'rows':len(rows),'csv_xlsx_verified':True}
Path(__file__).resolve().parents[1].joinpath('artifacts/step17-demo-reconciliation.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print('Read-only India demo: all',len(result),'report providers and CSV/XLSX exports verified; invoiced sales agrees with Control Tower.')
