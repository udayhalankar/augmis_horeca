"""Approval notices use the existing transactional in-app/email outbox."""
from sqlalchemy import select
from app.db.models import User
from app.work.service import notice
from app.services.access import permission_codes

def notify(db,row,action):
    from .service import authority,visible
    recipients=[]
    for person in db.scalars(select(User).where(User.company_id==row.company_id,User.is_active)):
        if not visible(row,person):continue
        if person.id==row.requested_by or row.status=='pending' and authority(db,row,person):recipients.append(person)
    if row.status=='pending' and not any(person.id!=row.requested_by for person in recipients):
        recipients.extend(person for person in db.scalars(select(User).where(User.company_id==row.company_id,User.is_active)) if 'approvals.manage' in permission_codes(person))
    for person in {p.id:p for p in recipients}.values():
        notice(db,row.company_id,person,f'approval:{row.id}:{row.version}:{action}',
            row.code+' · '+action.replace('_',' '),
            f'{row.module} / {row.approval_type}. Status: {row.status}. Level {row.level+1}. Review the current source evidence in Approvals.',
            path='/approvals?request='+str(row.id),permission='approvals.view')
