"""Add reviewable Step 14 work only to the approved India demo company."""
from datetime import timedelta
import uuid
from sqlalchemy import select
from app.db.models import Company, User, utcnow
from app.db.session import SessionLocal
from app.migration.models import DemoRun, Project
from app.migration.demo import NAME
from app.seed import seed_roles
from . import models as m, service as v, schemas as s

def main():
    with SessionLocal() as db:
        run=db.scalar(select(DemoRun).where(DemoRun.dataset_version=='india-v1'))
        if not run or db.get(Company,run.company_id).name!=NAME:raise ValueError('Provision the approved India demo company first.')
        project=db.get(Project,uuid.UUID(run.manifest['project_id']))
        if project.status!='completed':raise ValueError('Complete demo opening reconciliation first.')
        seed_roles(db);company=run.company_id
        owner=db.scalar(select(User).where(User.company_id==company,User.email.like('ananya.rao@%')))
        worker=db.scalar(select(User).where(User.company_id==company,User.email.like('sneha.krishnan@%')))
        if not owner or not worker:raise ValueError('Expected demo staff are unavailable.')
        v.c.lock(db,owner)
        title='Confirm Bengaluru warehouse receiving appointments'
        if not db.scalar(select(m.Task.id).where(m.Task.company_id==company,m.Task.title==title)):
            v.create(db,s.TaskInput(command_id=uuid.uuid4(),title=title,description='Confirm the morning receiving slots with packaging suppliers and update the warehouse team.',assigned_to=worker.id,due_at=utcnow()+timedelta(days=1)),owner)
        stats=v.sync(db,company);db.commit()
        print('Step 14 India demo tasks are ready. Evaluation:',stats)
        print('No stock, accounting balances, prices or approvals were changed. Email was not submitted by this script.')

if __name__=='__main__':main()
