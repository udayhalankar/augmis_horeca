"""Explicit, isolated demo-company loader. Never modifies an existing business company."""
import json,secrets,uuid
from pathlib import Path
from datetime import date
from sqlalchemy import select
from app.db.models import Company,User
from app.db.session import SessionLocal
from app.seed import seed_roles
from app.core.security import password_hasher,fail
from app.masters import service as ms
from app.admin.models import CompanySettings,FinancialYear
from app.sales import common as c
from . import dataset,models as m,service as v,schemas as s

ROOT=Path(__file__).resolve().parents[4]
NAME='NexaHORECA India Demo'

def prepare(db,creator):
    # Serialize demo creation across users without locking or touching their companies.
    from sqlalchemy import text
    db.execute(text("SELECT pg_advisory_xact_lock(20261031,20)"))
    run=db.scalar(select(m.DemoRun).where(m.DemoRun.dataset_version=='india-v1'))
    if run:
        if run.created_by!=creator.id:fail(409,'demo_owned','The project demo company is already managed by another administrator.')
        return run
    if db.scalar(select(Company.id).where(Company.name==NAME)):fail(409,'demo_name_exists','A company with the demo name already exists without this dataset. Review it before creating sample data.')
    company=Company(name=NAME);db.add(company);db.flush();roles=seed_roles(db);ms.seed_company(db,company.id)
    day=date.today();data,images,manifest=dataset.build(day);credentials=[]
    for spec in data['users']:
        password=secrets.token_urlsafe(18)
        person=User(company_id=company.id,email=spec['email'],full_name=spec['full_name'],password_hash=password_hasher.hash(password),roles=[roles[spec['role_codes']]])
        db.add(person);credentials.append({'name':person.full_name,'email':person.email,'password':password,'role':spec['role_codes']})
    db.flush();owner=db.scalar(select(User).where(User.company_id==company.id,User.email==data['users'][0]['email']))
    setting=db.get(CompanySettings,company.id);setting.legal_name=NAME+' (Fictional)';setting.gstin='29ABCDE1234F1Z5';setting.state_code='29';setting.address=dataset.address(dataset.CITIES[0],82)
    start=day.year if day.month>=4 else day.year-1;year=FinancialYear(company_id=company.id,name=f'FY {start}-{start+1}',start_date=date(start,4,1),end_date=date(start+1,3,31));db.add(year);db.flush();setting.current_financial_year_id=year.id
    project=v.create_project(db,s.CreateProject(command_id=uuid.uuid4(),name='India demo opening cutover',reference='DEMO-INDIA-V1',cutover_on=day,expected=manifest['expected']),owner)
    run=m.DemoRun(company_id=company.id,dataset_version='india-v1',created_by=creator.id,manifest={**manifest,'project_id':project['id'],'company_name':NAME},credentials_encrypted=ms.cipher().encrypt(json.dumps(credentials).encode()).decode())
    db.add(run);db.flush();ms.audit(db,creator,'demo-setup','migration.demo.created','demo-company',company.id,after={'dataset_version':'india-v1','company_name':NAME});return run

def load(db,run,progress=print):
    day=date.fromisoformat(run.manifest['cutover_on']);data,images,manifest=dataset.build(day)
    owner=db.scalar(select(User).where(User.company_id==run.company_id,User.email==data['users'][0]['email']));reviewer=db.scalar(select(User).where(User.company_id==run.company_id,User.email==data['users'][1]['email']))
    project=db.get(m.Project,uuid.UUID(run.manifest['project_id']))
    if project.status!='completed':
        for resource,rows in data.items():
            if project.status!='draft':break
            if resource=='users':continue # Demo-only private credential provisioning above; CSV user import remains available.
            batch=v.preview(db,project,resource,dataset.csv_bytes(rows),resource+'.csv',owner,'demo-india-v1')
            if batch['status']=='preview':
                if batch['report']['errors']:
                    errors=[{k:r.get(k) for k in ('line','message','source_key')} for r in batch['rows'] if r['status']=='error']
                    raise ValueError(resource+': '+json.dumps(errors[:5]))
                v.commit_batch(db,db.get(m.Batch,uuid.UUID(batch['id'])),s.Commit(command_id=uuid.uuid4(),version=batch['version']),owner,'demo-india-v1')
            db.commit();progress(resource+': '+str(len(rows)))
        if project.status=='draft':v.submit(db,project,s.Decision(command_id=uuid.uuid4(),version=project.version,reference='Independent dataset control totals'),owner);db.commit()
        if project.status=='in_review':v.cutover(db,project,s.Decision(command_id=uuid.uuid4(),version=project.version,reference='DEMO independent opening reconciliation'),reviewer);db.commit()
    run.manifest={**run.manifest,'opening_report':project.report};db.commit()
    folder=ROOT/'var'/'demo-india-v1';folder.mkdir(parents=True,exist_ok=True)
    for resource,rows in data.items():(folder/(resource+'.csv')).write_bytes(dataset.csv_bytes(rows))
    (folder/'images.json').write_text(json.dumps(images,ensure_ascii=False,indent=2),encoding='utf-8')
    (folder/'manifest.json').write_text(json.dumps(run.manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    credentials=ms.cipher().decrypt(run.credentials_encrypted.encode()).decode()
    (folder/'private-logins.json').write_text(credentials,encoding='utf-8')
    progress('Opening data reconciled. Private login file: var/demo-india-v1/private-logins.json')

def main():
    with SessionLocal() as db:
        creator=db.scalar(select(User).join(User.roles).where(User.is_active, __import__('app.db.models',fromlist=['Role']).Role.code=='owner').order_by(User.created_at).limit(1))
        if not creator:raise SystemExit('Seed an owner first.')
        run=prepare(db,creator);db.commit();load(db,run)

if __name__=='__main__':main()
