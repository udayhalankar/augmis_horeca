import uuid
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.dependencies import current_user, require_permission
from app.core.security import fail
from app.db.session import get_db
from app.db.models import Role, utcnow
from app.masters.service import check_version
from . import service as v, models as m, schemas as s
from .detectors import KINDS

router=APIRouter(prefix='/api/v1/work',tags=['Tasks, notifications and exceptions'],dependencies=[Depends(require_permission('work.view'))])

def task(db,ident,user):
    row=db.get(m.Task,ident)
    if not row or not v.visible(row,user,db):fail(404,'task_missing','This task is unavailable.')
    return row

@router.get('/catalog')
def catalog(user=Depends(current_user)):
    return {'kinds':{k:r[0] for k,r in KINDS.items()},'can_manage':v.manager(user),'can_configure':v.allowed(user,'work.configure')}

@router.get('/tasks')
def tasks(view:str='mine',q:str=Query(default='',max_length=100),status:str='',kind:str='',page:int=Query(default=1,ge=1),user=Depends(current_user),db:Session=Depends(get_db)):
    stmt=select(m.Task).where(m.Task.company_id==user.company_id)
    if view=='mine':stmt=stmt.where(m.Task.assigned_to==user.id)
    if view=='exceptions':stmt=stmt.where(m.Task.source_key.is_not(None))
    if view not in ('mine','all','exceptions'):fail(422,'view_invalid','Choose a valid task view.')
    if status=='active':stmt=stmt.where(m.Task.status.in_(v.ACTIVE))
    elif status:stmt=stmt.where(m.Task.status==status)
    if kind:stmt=stmt.where(m.Task.kind==kind)
    if q:stmt=stmt.where(m.Task.title.ilike('%'+q+'%'))
    rows=[r for r in db.scalars(stmt.order_by(m.Task.due_at,m.Task.id)) if v.visible(r,user,db)]
    return {'items':[v.task_output(db,r,user) for r in rows[(page-1)*25:page*25]],'total':len(rows),'page':page,'page_size':25}

@router.get('/dashboard')
def dashboard(user=Depends(current_user),db:Session=Depends(get_db)):
    rows=[r for r in db.scalars(select(m.Task).where(m.Task.company_id==user.company_id)) if v.visible(r,user,db)]
    active=[r for r in rows if r.status in v.ACTIVE]
    return {'open':len(active),'my_tasks':sum(r.assigned_to==user.id for r in active),'overdue':sum(r.due_at<utcnow() for r in active),
        'unassigned':sum(r.assigned_to is None for r in active),'escalated':sum(r.escalated_at is not None for r in active),
        'resolved':sum(r.status in ('completed','resolved') for r in rows),'by_kind':{kind:sum(r.kind==kind for r in active) for kind in ['manual',*KINDS]}}

@router.get('/tasks/{ident}')
def detail(ident:uuid.UUID,user=Depends(current_user),db:Session=Depends(get_db)):
    return v.task_output(db,task(db,ident,user),user,True)

@router.post('/tasks')
def create(data:s.TaskInput,request:Request,user=Depends(require_permission('work.write')),db:Session=Depends(get_db)):
    return v.command(db,user,request.state.request_id,'work.create',data,lambda:v.create(db,data,user))

@router.post('/tasks/{ident}/action')
def action(ident:uuid.UUID,data:s.Action,request:Request,user=Depends(require_permission('work.write')),db:Session=Depends(get_db)):
    return v.command(db,user,request.state.request_id,'work.action.'+str(ident),data,lambda:v.act(db,task(db,ident,user),data,user))

@router.get('/lookups/users')
def people(q:str=Query(default='',max_length=100),include:str='',task_id:uuid.UUID|None=None,page:int=Query(default=1,ge=1),user=Depends(current_user),db:Session=Depends(get_db)):
    subject=task(db,task_id,user) if task_id else None
    permission=subject.required_permission if subject else 'work.view'
    rows=[{'id':str(u.id),'name':u.full_name,'code':u.email,'is_active':True} for u in v.users(db,user.company_id)
        if v.eligible(u,permission) and (not subject or v.source_allowed(db,subject,u)) and (v.manager(user) or u.id==user.id) and (not include or str(u.id)==include) and (include or q.casefold() in (u.full_name+' '+u.email).casefold())]
    return rows[(page-1)*50:page*50]

@router.get('/rules')
def rules(user=Depends(require_permission('work.configure')),db:Session=Depends(get_db)):
    # Lazy defaults are serialized with both evaluator and configuration writes.
    v.c.lock(db,user);rows=v.defaults(db,user.company_id);db.commit()
    return [v.c.encode({k:getattr(r,k) for k in ('kind','version','enabled','role','escalation_role','due_hours','escalation_hours','lead_days','email_enabled','last_run_at')}) for r in rows.values()]

@router.get('/lookups/roles')
def roles(user=Depends(require_permission('work.configure')),db:Session=Depends(get_db)):
    return [{'id':r.code,'name':r.name,'code':r.code,'is_active':True} for r in db.scalars(select(Role).where((Role.company_id==user.company_id)|(Role.company_id.is_(None))).order_by(Role.name))]

@router.post('/rules/{kind}')
def configure(kind:str,data:s.RuleInput,request:Request,user=Depends(require_permission('work.configure')),db:Session=Depends(get_db)):
    def execute():
        if kind not in KINDS:fail(404,'rule_missing','Unknown exception rule.')
        row=v.defaults(db,user.company_id)[kind];check_version(row,data.version)
        for code in (data.role,data.escalation_role):
            if not db.scalar(select(Role.id).where(Role.code==code,(Role.company_id==user.company_id)|(Role.company_id.is_(None)))):fail(422,'role_invalid','Choose an existing company role.')
        for key in ('enabled','role','escalation_role','due_hours','escalation_hours','lead_days','email_enabled'):setattr(row,key,getattr(data,key))
        row.version+=1;return {'id':str(row.id),'version':row.version}
    return v.command(db,user,request.state.request_id,'work.rule.'+kind,data,execute)

@router.post('/evaluate')
def evaluate(data:s.Command,request:Request,user=Depends(require_permission('work.manage')),db:Session=Depends(get_db)):
    return v.command(db,user,request.state.request_id,'work.evaluate',data,lambda:v.sync(db,user.company_id))

@router.get('/notifications')
def notifications(unread:bool=False,page:int=Query(default=1,ge=1),user=Depends(current_user),db:Session=Depends(get_db)):
    stmt=select(m.Notification).where(m.Notification.company_id==user.company_id,m.Notification.recipient_id==user.id)
    if unread:stmt=stmt.where(m.Notification.read_at.is_(None))
    rows=[r for r in db.scalars(stmt.order_by(m.Notification.created_at.desc(),m.Notification.id)) if v.notification_allowed(db,r,user)]
    return {'items':[v.c.encode({k:getattr(r,k) for k in ('id','task_id','title','body','source_path','created_at','read_at','email_status','attempts','last_error')}) for r in rows[(page-1)*25:page*25]],'total':len(rows),'page':page,'page_size':25}

@router.get('/unread-count')
def unread_count(user=Depends(current_user),db:Session=Depends(get_db)):
    return {'count':sum(v.notification_allowed(db,r,user) for r in db.scalars(select(m.Notification).where(m.Notification.company_id==user.company_id,m.Notification.recipient_id==user.id,m.Notification.read_at.is_(None))))}

@router.post('/notifications/{ident}/read')
def read(ident:uuid.UUID,data:s.Command,request:Request,user=Depends(current_user),db:Session=Depends(get_db)):
    def execute():
        row=db.get(m.Notification,ident)
        if not row or row.company_id!=user.company_id or row.recipient_id!=user.id or not v.notification_allowed(db,row,user):fail(404,'notification_missing','This notification is unavailable.')
        row.read_at=row.read_at or utcnow();return {'id':str(row.id)}
    return v.command(db,user,request.state.request_id,'work.read.'+str(ident),data,execute)

@router.post('/notifications/{ident}/retry')
def retry(ident:uuid.UUID,data:s.Command,request:Request,user=Depends(require_permission('work.configure')),db:Session=Depends(get_db)):
    def execute():
        row=db.get(m.Notification,ident)
        if not row or row.company_id!=user.company_id or not v.notification_allowed(db,row,user):fail(404,'notification_missing','This notification is unavailable.')
        if row.email_status not in ('failed','retry','not_configured'):fail(409,'email_state','Only a failed or unconfigured email can be retried.')
        row.email_status='queued';row.next_attempt=utcnow();row.attempts=0;return {'id':str(row.id)}
    return v.command(db,user,request.state.request_id,'work.retry.'+str(ident),data,execute)

@router.get('/outbox')
def outbox(page:int=Query(default=1,ge=1),user=Depends(require_permission('work.configure')),db:Session=Depends(get_db)):
    rows=[r for r in db.scalars(select(m.Notification).where(m.Notification.company_id==user.company_id).order_by(m.Notification.created_at.desc(),m.Notification.id)) if v.notification_allowed(db,r,user)]
    return {'items':[v.c.encode({'id':r.id,'title':r.title,'recipient':db.get(v.User,r.recipient_id).full_name,'email_status':r.email_status,'attempts':r.attempts,'last_error':r.last_error,'submitted_at':r.submitted_at}) for r in rows[(page-1)*25:page*25]],'total':len(rows),'page':page,'page_size':25}
