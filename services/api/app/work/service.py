import uuid
from datetime import timedelta
from types import SimpleNamespace
from sqlalchemy import select
from app.core.security import fail
from app.db.models import User, Role, Company, AuditEvent, utcnow
from app.sales import common as c, models as sales
from app.services.access import permission_codes
from app.masters.service import check_version
from . import models as m
from .detectors import KINDS, detect

ACTIVE=('open','in_progress')

def allowed(user,permission):return permission in permission_codes(user)
def manager(user):return allowed(user,'work.manage')
def source_allowed(db,row,user):
    if row.source_key and row.source_key.startswith('document_expiry:managed:'):
        if db is None:return False
        from app.documents import models as dm,service as documents
        document=db.get(dm.Document,row.source_id)
        return bool(document and documents.can_view(db,document,user))
    return True

def notification_allowed(db,row,user):
    if row.event_key.startswith('commerce-order:'):
        from app.commerce import models as commerce
        try:ident=uuid.UUID(row.event_key.split(':')[1])
        except (ValueError,IndexError):return False
        order=db.get(sales.SalesOrder,ident)
        if not order or order.company_id!=user.company_id:return False
        if row.required_permission=='commerce.customer' and not db.scalar(select(commerce.CustomerAccess.id).where(commerce.CustomerAccess.company_id==user.company_id,commerce.CustomerAccess.user_id==user.id,commerce.CustomerAccess.customer_id==order.customer_id,commerce.CustomerAccess.is_active)):return False
    if row.event_key.startswith('approval:'):
        from app.approvals.models import Request
        from app.approvals.service import visible as approval_visible
        try:ident=uuid.UUID(row.event_key.split(':')[1])
        except (ValueError,IndexError):return False
        request=db.get(Request,ident)
        if not request or not approval_visible(request,user):return False
    if row.event_key.startswith('auction-participant:'):
        from app.auctions import models as am, participants as ap
        try:ident=uuid.UUID(row.event_key.split(':')[1])
        except (ValueError,IndexError):return False
        participant=db.get(am.Participant,ident)
        if not participant or participant.company_id!=user.company_id or participant.contact_id!=user.id or not ap.contact_valid(db,participant):return False
        auction=db.get(am.Auction,participant.auction_id)
        permitted_states=('scheduled','live','closed','cancelled','evaluation','awarded') if ':live:' in row.event_key else ('scheduled',)
        if not row.event_key.endswith(':revoked') and (participant.participation=='revoked' or participant.revision!=auction.revision or auction.status not in permitted_states):return False
        if not row.event_key.endswith(':revoked'):
            from app.masters.models import Supplier
            if ap.supplier_reasons(db,db.get(Supplier,participant.supplier_id)):return False
            if row.event_key.endswith(':reminder') and not ap.window(auction):return False
    task=db.get(m.Task,row.task_id) if row.task_id else None
    return allowed(user,row.required_permission) and (not task or source_allowed(db,task,user))

def visible(row,user,db=None):
    return source_allowed(db,row,user) and row.company_id==user.company_id and allowed(user,row.required_permission) and (manager(user) or row.assigned_to==user.id or row.created_by==user.id)

def users(db,company):return list(db.scalars(select(User).where(User.company_id==company,User.is_active).order_by(User.created_at,User.id)))
def eligible(user,permission):return user.is_active and allowed(user,'work.view') and allowed(user,permission)
def role_member(user,code):return any(r.code==code and r.company_id in (None,user.company_id) for r in user.roles)

def defaults(db,company):
    existing={r.kind:r for r in db.scalars(select(m.Rule).where(m.Rule.company_id==company))}
    for kind,(_,_,role,_) in KINDS.items():
        if kind not in existing:
            row=m.Rule(company_id=company,kind=kind,role=role);db.add(row);existing[kind]=row
    db.flush();return existing

def event(db,row,action,note,actor=None,data=None):
    db.add(m.Event(company_id=row.company_id,task_id=row.id,actor_id=actor.id if actor else None,action=action,note=note,data=c.encode(data or {})))

def notice(db,company,recipient,key,title,body,path='/work',permission='work.view',task=None,email=True,external=False):
    # External source-scoped mail must not grant access to internal task APIs.
    authorized=recipient.is_active and allowed(recipient,permission) and (external or allowed(recipient,'work.view'))
    if not authorized or (task and not source_allowed(db,task,recipient)):return
    if db.scalar(select(m.Notification.id).where(m.Notification.company_id==company,m.Notification.recipient_id==recipient.id,m.Notification.event_key==key)):return
    db.add(m.Notification(company_id=company,recipient_id=recipient.id,event_key=key,title=title[:240],body=body,
        source_path=path,required_permission=permission,task_id=task.id if task else None,email_status='queued' if email else 'disabled',external_recipient=external))
    db.flush()

def notify_task(db,row,action,rule=None,extra=None):
    recipients=set(extra or [])
    if row.assigned_to:recipients.add(row.assigned_to)
    if row.created_by:recipients.add(row.created_by)
    # Unassigned work must be visible to administrators, never silently discarded.
    if not recipients:
        recipients={u.id for u in users(db,row.company_id) if manager(u)}
    for ident in recipients:
        person=db.get(User,ident)
        if person and person.company_id==row.company_id:
            notice(db,row.company_id,person,f'task:{row.id}:{row.episode}:{row.version}:{action}',
                f'{action.replace("_"," ").capitalize()}: {row.title}',
                f'{row.description}\nDue: {row.due_at.isoformat()}\nOpen Tasks & Exceptions to review the source and next action.',
                permission=row.required_permission,task=row,email=rule.email_enabled if rule else True)

def owner_for(people,permission,role,preferred=None):
    candidates=[u for u in people if eligible(u,permission)]
    return next((u.id for u in candidates if u.id==preferred),None) or next((u.id for u in candidates if role_member(u,role)),None) or next((u.id for u in candidates if role_member(u,'owner')),None)

def sync(db,company,now=None):
    now=now or utcnow();c.lock(db,SimpleNamespace(company_id=company));rules=defaults(db,company);people=users(db,company)
    stats={'created':0,'reopened':0,'resolved':0,'escalated':0}
    for kind,rule in rules.items():
        if not rule.enabled:continue
        seen=set();label,permission,_,path=KINDS[kind]
        existing={r.source_key:r for r in db.scalars(select(m.Task).where(m.Task.company_id==company,m.Task.kind==kind))}
        for signal in detect(db,company,kind,rule.lead_days):
            permission=signal.get('permission',KINDS[kind][1]);path=signal.get('path',KINDS[kind][3])
            eligible_people=[u for u in people if 'eligible_ids' not in signal or str(u.id) in signal['eligible_ids']]
            seen.add(signal['key']);row=existing.get(signal['key']);action=None
            title=f'{label}: {signal["code"]}'[:240]
            description={'low_inventory':'Review stock availability and existing procurement demand before replenishing.',
                'overdue_invoice':'Contact the customer and record receipts or allocation in Finance.',
                'missed_repeat_order':'Contact the customer; review the existing repeat-order call in the sales work plan.',
                'late_po':'Contact the supplier and update inbound tracking or receiving evidence.',
                'failed_delivery':'Review the failure, reschedule delivery or arrange an evidenced warehouse return.',
                'margin_below_floor':'Revise commercial terms or request approval in the common approval inbox.',
                'credit_exceeded':'Review exposure, collections and the customer credit policy before releasing more demand.',
                'document_expiry':'Obtain renewed evidence and complete verification or supplier revalidation.',
                'unmatched_invoice':'Resolve the PO, accepted GRN and invoice discrepancy before submitting approval.'}[kind]
            if not row:
                row=m.Task(company_id=company,kind=kind,source_key=signal['key'],source_id=uuid.UUID(str(signal['id'])),
                    title=title,description=description,source_path=path,required_permission=permission,facts=signal['facts'],
                    assigned_to=owner_for(eligible_people,permission,rule.role,signal['preferred']),due_at=now+timedelta(hours=rule.due_hours),priority='high')
                db.add(row);db.flush();stats['created']+=1;action='exception_created'
            elif row.status not in ACTIVE:
                row.status='open';row.episode+=1;row.version+=1;row.resolved_at=None;row.escalated_at=None
                row.due_at=now+timedelta(hours=rule.due_hours);row.facts=signal['facts'];row.title=title
                row.assigned_to=owner_for(eligible_people,permission,rule.role,signal['preferred']);stats['reopened']+=1;action='exception_reopened'
            else:
                if c.digest(row.facts)!=c.digest(signal['facts']):row.facts=signal['facts'];row.version+=1;row.updated_at=now
                person=db.get(User,row.assigned_to) if row.assigned_to else None
                if not person or not eligible(person,permission) or person not in eligible_people:
                    assignment=owner_for(eligible_people,permission,rule.role,signal['preferred'])
                    if row.assigned_to!=assignment:row.assigned_to=assignment;row.version+=1;action='reassigned'
            if action:
                event(db,row,action,description,data={'facts':row.facts,'episode':row.episode,'assigned_to':str(row.assigned_to) if row.assigned_to else None})
                notify_task(db,row,action,rule)
        for key,row in existing.items():
            if key not in seen and row.status in ACTIVE:
                row.status='resolved';row.resolved_at=now;row.updated_at=now;row.version+=1
                event(db,row,'source_resolved','The canonical source no longer meets this exception rule.');notify_task(db,row,'source_resolved',rule);stats['resolved']+=1
        rule.last_run_at=now
    for row in db.scalars(select(m.Task).where(m.Task.company_id==company,m.Task.status.in_(ACTIVE),m.Task.escalated_at.is_(None))):
        rule=rules.get(row.kind)
        hours=rule.escalation_hours if rule else 24
        if now>=row.due_at+timedelta(hours=hours):
            escalate(db,row,rule,people,now);stats['escalated']+=1
    approval_notifications(db,company,people)
    db.flush();return stats

def escalate(db,row,rule=None,people=None,now=None,actor=None,note='Task remains overdue beyond the escalation grace period.'):
    if row.escalated_at:return
    people=people or users(db,row.company_id)
    role=rule.escalation_role if rule else 'owner'
    recipients=[u.id for u in people if eligible(u,row.required_permission) and source_allowed(db,row,u) and role_member(u,role)]
    if not recipients:recipients=[u.id for u in people if eligible(u,row.required_permission) and source_allowed(db,row,u) and manager(u)]
    row.escalated_at=now or utcnow();row.version+=1;row.updated_at=now or utcnow()
    event(db,row,'escalated',note,actor,{'role':role,'recipients':list(map(str,recipients))})
    notify_task(db,row,'escalated',rule,recipients)

def approval_notifications(db,company,people):
    from app.approvals import models as am, service as av
    for request in db.scalars(select(am.Request).where(am.Request.company_id==company)):
        requester=db.get(User,request.requested_by) if request.requested_by else None
        if requester and request.status not in ('pending',):
            notice(db,company,requester,f'approval-update:{request.id}:{request.version}:{request.status}',
                f'Approval update: {request.code}',f'Your request is {request.status.replace("_"," ")}. Open the approval centre for details.',
                '/approvals')
        if request.status not in ('pending','clarification'):continue
        for person in people:
            if not allowed(person,'approvals.view'):continue
            if av.visible(request,person):
                actions=av.output(db,request,person).get('actions',[])
                if any(a in actions for a in ('approve','respond')):
                    notice(db,company,person,f'approval:{request.id}:{request.version}:{request.level}:{request.status}:{request.escalated}',
                        f'Approval action required: {request.code}','An approval or clarification is waiting in your common approval inbox.',
                        '/approvals','work.view' if request.requested_by==person.id else request.permission)

def command(db,user,request_id,key,data,execute):
    c.lock(db,user);fingerprint=c.digest({'path':key,'body':data.model_dump(mode='json')})
    prior=db.scalar(select(sales.SalesCommandReceipt).where(sales.SalesCommandReceipt.company_id==user.company_id,sales.SalesCommandReceipt.actor_id==user.id,sales.SalesCommandReceipt.command_id==data.command_id))
    if prior:
        if prior.fingerprint!=fingerprint:fail(409,'command_conflict','This command ID was already used for different data.')
        if key.startswith(('documents.upload.','documents.metadata.')) and prior.result.get('id'):
            # A receipt is not an authorization snapshot: classification, sharing
            # and related-record access may have changed since the upload.
            from app.documents.service import get as document_access
            document_access(db,uuid.UUID(prior.result['id']),user,True)
        if key.startswith('work.action.'):
            row=db.get(m.Task,uuid.UUID(key.rsplit('.',1)[-1]))
            if not row or not visible(row,user,db):fail(404,'task_missing','This task is unavailable.')
        return prior.result
    result=c.encode(execute())
    db.add(sales.SalesCommandReceipt(company_id=user.company_id,actor_id=user.id,command_id=data.command_id,fingerprint=fingerprint,result=result))
    db.add(AuditEvent(company_id=user.company_id,actor_id=user.id,action=key,entity_type='documents' if key.startswith('documents.') else 'work',entity_id=result.get('id'),after_data={'version':result.get('version')},request_id=request_id))
    db.commit();return result

def task_output(db,row,user,detail=False):
    person=db.get(User,row.assigned_to) if row.assigned_to else None
    result={key:getattr(row,key) for key in ('id','kind','title','description','source_path','source_id','facts','assigned_to','status','priority','due_at','escalated_at','version','episode','created_at','resolved_at')}
    result.update(assignee=person.full_name if person else 'Unassigned — administrator action required',automatic=bool(row.source_key),overdue=row.status in ACTIVE and row.due_at<utcnow(),can_manage=manager(user))
    if detail:
        result['history']=[{'id':e.id,'action':e.action,'note':e.note,'data':e.data,'at':e.created_at,'actor':db.get(User,e.actor_id).full_name if e.actor_id else 'System'} for e in db.scalars(select(m.Event).where(m.Event.company_id==user.company_id,m.Event.task_id==row.id).order_by(m.Event.created_at,m.Event.id))]
    return c.encode(result)

def target(db,ident,user,permission='work.view'):
    person=db.get(User,ident) if ident else None
    if not person or person.company_id!=user.company_id or not eligible(person,permission):fail(422,'assignee_invalid','Select an active colleague authorized for this work.')
    return person

def create(db,data,user):
    if data.due_at<=utcnow():fail(422,'due_date','Choose a future due date.')
    if data.assigned_to!=user.id and not manager(user):fail(403,'assignment_permission','Only a work manager can assign another colleague.')
    target(db,data.assigned_to,user)
    row=m.Task(company_id=user.company_id,kind='manual',title=data.title.strip(),description=data.description.strip(),assigned_to=data.assigned_to,
        created_by=user.id,due_at=data.due_at,priority=data.priority)
    db.add(row);db.flush();event(db,row,'created',data.description,user);notify_task(db,row,'assigned');return task_output(db,row,user,True)

def act(db,row,data,user):
    check_version(row,data.version);action=data.action
    if action in ('assign','reschedule','cancel','escalate') and not manager(user):fail(403,'task_manager','Task management permission is required.')
    if row.source_key and action in ('complete','cancel','reopen'):
        fail(409,'source_action_required','Resolve this exception in its source workspace. The next evaluation closes the task automatically.')
    if action=='start':
        if row.status!='open':fail(409,'task_state','Only an open task can be started.')
        row.status='in_progress'
    elif action in ('complete','cancel'):
        if row.status not in ACTIVE:fail(409,'task_state','This task is already closed.')
        row.status='completed' if action=='complete' else 'cancelled';row.resolved_at=utcnow()
    elif action=='reopen':
        if row.status in ACTIVE:fail(409,'task_state','This task is already active.')
        if not data.due_at or data.due_at<=utcnow():fail(422,'due_date','Choose a future due date when reopening.')
        row.status='open';row.resolved_at=None;row.episode+=1;row.escalated_at=None;row.due_at=data.due_at
    elif action in ('assign','reschedule','escalate'):
        if row.status not in ACTIVE:fail(409,'task_state','Reopen the task before changing it.')
        if action=='assign':
            person=target(db,data.assigned_to,user,row.required_permission)
            if not source_allowed(db,row,person):fail(422,'assignee_invalid','Choose a colleague authorized for the related document.')
            row.assigned_to=person.id
        elif action=='reschedule':
            if not data.due_at or data.due_at<=utcnow():fail(422,'due_date','Choose a future due date.')
            row.due_at=data.due_at;row.escalated_at=None
        else:
            if row.escalated_at:fail(409,'already_escalated','This task is already escalated.')
            rule=db.scalar(select(m.Rule).where(m.Rule.company_id==user.company_id,m.Rule.kind==row.kind))
            escalate(db,row,rule,actor=user,note=data.note);return task_output(db,row,user,True)
    row.version+=1;row.updated_at=utcnow();event(db,row,action,data.note,user,{'assigned_to':str(row.assigned_to),'due_at':row.due_at.isoformat()})
    rule=db.scalar(select(m.Rule).where(m.Rule.company_id==user.company_id,m.Rule.kind==row.kind))
    notify_task(db,row,action,rule);return task_output(db,row,user,True)

def scheduled_sweep():
    from app.db.session import SessionLocal
    import logging
    with SessionLocal() as db:companies=list(db.scalars(select(Company.id).where(Company.is_active)))
    for company in companies:
        try:
            with SessionLocal() as db:
                sync(db,company)
                from app.auctions.participants import reminders
                reminders(db,company)
                from app.procurement.replenishment import sweep_company
                actor=next((person for person in users(db,company) if allowed(person,'srm.write')),None)
                if actor:sweep_company(db,actor)
                db.commit()
        except Exception:logging.getLogger('nexahoreca').warning('Exception rules will retry for company %s.',company)


def integration_task(db,user,key,title,message,path='/events',permission='events.view'):
    row=db.scalar(select(m.Task).where(m.Task.company_id==user.company_id,m.Task.source_key==key))
    if not row:
        people=users(db,user.company_id);assigned=owner_for(people,permission,'owner')
        row=m.Task(company_id=user.company_id,source_key=key,kind='manual',title=title,description=message,source_path=path,
            assigned_to=assigned,created_by=user.id,required_permission=permission,due_at=utcnow()+timedelta(hours=24),facts={})
        db.add(row);db.flush();event(db,row,'created',message,user);notify_task(db,row,'created')
    elif row.status in ('resolved','completed'):
        row.status='open';row.resolved_at=None;row.description=message;row.episode+=1;row.version+=1
        event(db,row,'reopened',message,user);notify_task(db,row,'reopened')
    elif row.status in ACTIVE and row.description!=message:
        row.description=message;row.version+=1;event(db,row,'updated',message,user)
    return row


def resolve_integration_task(db,user,key):
    row=db.scalar(select(m.Task).where(m.Task.company_id==user.company_id,m.Task.source_key==key))
    if row and row.status in ACTIVE:
        row.status='resolved';row.resolved_at=utcnow();row.version+=1;event(db,row,'resolved','The business handoff completed.',user)


def supplier_purchase_order_notice(db,user,po,event_id):
    from app.procurement import models as pm
    from app.masters.service import company_record
    from app.masters.models import Supplier
    supplier=company_record(db,Supplier,po.supplier_id,user.company_id)
    if not supplier.is_active or supplier.status!='approved':
        from app.business_events.service import Blocked
        raise Blocked('supplier_not_approved','The supplier must remain approved before a PO notice is delivered.')
    key='po-approved:'+str(po.id)+':'+str(event_id);channels=[]
    people=list(db.scalars(select(User).join(pm.SupplierAccess,pm.SupplierAccess.user_id==User.id).where(User.company_id==user.company_id,User.is_active,pm.SupplierAccess.company_id==user.company_id,pm.SupplierAccess.supplier_id==supplier.id,pm.SupplierAccess.is_active)))
    for person in people:
        if not eligible(person,'srm.portal'):continue
        notice(db,user.company_id,person,key,'Purchase Order '+po.code+' approved','An approved purchase order is available in your supplier portal. Review and acknowledge it.',path='/supplier',permission='srm.portal',email=person.email.casefold()!=supplier.email.casefold())
        channels.append('supplier_portal')
    if supplier.email:
        row=db.scalar(select(m.SupplierNotice).where(m.SupplierNotice.company_id==user.company_id,m.SupplierNotice.event_key==key))
        if not row:
            row=m.SupplierNotice(company_id=user.company_id,event_key=key,supplier_id=supplier.id,purchase_order_id=po.id,title='Purchase Order '+po.code+' approved',body='Purchase Order '+po.code+' has been approved. Review the purchase order in the NexaHORECA supplier portal and acknowledge the delivery commitment.')
            db.add(row);db.flush()
        channels.append('supplier_email_queued')
    if not channels:
        from app.business_events.service import Blocked
        raise Blocked('supplier_contact_required','Add a supplier email or link an active supplier portal login to send the approved PO notice.')
    return {'purchase_order_id':str(po.id),'channels':list(set(channels)),'email_delivery':'Email submission is tracked separately; queuing does not confirm inbox delivery.'}
