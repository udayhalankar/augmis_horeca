import uuid
from datetime import timedelta
from decimal import Decimal as D
from functools import wraps
from types import SimpleNamespace
from sqlalchemy import select
from app.core.security import fail
from app.db.models import User,Role,utcnow
from app.services.access import permission_codes
from app.masters.service import check_version
from app.sales import common as c
from . import models as m, adapters as a

ACTIVE=('pending','clarification')
def changed_context(before,after):
    return any(D(before[k])!=D(after[k]) for k in ('amount','percentage')) or any(before.get(k)!=after.get(k) for k in ('territory_id','warehouse_id','risk','margin','source_fingerprint'))
def guard_master_change(db,item,kind,value):
    """Configured price/credit approval routes also govern direct edit screens."""
    if db.info.get('approval_execution'):return
    _,field=a.PROPOSAL_TARGETS[kind]
    if D(str(value))==getattr(item,field):return
    typ='credit_limit' if kind=='credit_limit' else 'price'
    before=getattr(item,field);pct=abs(D(str(value))-before)/before*100 if before else D(0)
    data={'module':'sales' if typ=='credit_limit' else 'pricing','approval_type':typ,'context':{'amount':str(value),'percentage':str(pct),'territory_id':str(getattr(item,'territory_id','') or '') or None}}
    if any(matches(r.rules,data) for r in db.scalars(select(m.Matrix).where(m.Matrix.company_id==item.company_id,m.Matrix.is_active))):
        fail(409,'master_approval_required','This change requires approval. Use Approval centre → Request master change.')

def scheduled_sweep():
    from app.db.session import SessionLocal
    from app.db.models import Company
    with SessionLocal() as db:
        companies=list(db.scalars(select(Company.id).where(Company.is_active)))
    for company in companies:
        with SessionLocal() as db:
            db.execute(select(Company.id).where(Company.id==company).with_for_update())
            sync(db,company);db.commit()

def event(db,row,actor,action,note='',data=None):
    db.add(m.Event(company_id=row.company_id,request_id=row.id if isinstance(row,m.Request) else None,
        actor_id=actor.id if actor else None,action=action,note=note,data=c.encode(data or {})))

def role_codes(user):return {r.code for r in user.roles if r.company_id in (None,user.company_id)}
def visible(row,user):return row.company_id==user.company_id and (row.requested_by==user.id or row.permission in permission_codes(user) or bool({'approvals.manage','platform.audit.view'} & permission_codes(user)))
def matches(rule,data):
    ctx=data['context'];amount=D(ctx['amount']);pct=D(ctx['percentage'])
    margin=ctx.get('margin')
    if rule.get('warehouse_id') and rule['warehouse_id']!=ctx.get('warehouse_id'):return False
    if rule.get('risk_levels') and ctx.get('risk','normal') not in rule['risk_levels']:return False
    for key,lower in [('minimum_margin',True),('maximum_margin',False)]:
        bound=rule.get(key)
        if bound is not None and (margin is None or (D(str(margin))<D(str(bound)) if lower else D(str(margin))>D(str(bound)))):return False
    return (rule['module'] in ('*',data['module']) and rule['approval_type'] in ('*',data['approval_type'])
        and amount>=D(rule['minimum_amount']) and (rule['maximum_amount'] is None or amount<=D(rule['maximum_amount']))
        and D(rule['minimum_percentage'])<=pct<=D(rule['maximum_percentage'])
        and (not rule['territory_id'] or rule['territory_id']==ctx['territory_id']))

def ensure(db,source,row,data=None):
    data=data or a.describe(db,source,row)
    old=list(db.scalars(select(m.Request).where(m.Request.company_id==row.company_id,m.Request.source==source,m.Request.source_id==row.id).order_by(m.Request.created_at.desc(),m.Request.id)))
    current=next((r for r in old if r.source_version==row.version),None)
    if current and current.status in ACTIVE and data and changed_context(current.context,data['context']):
        # Live credit exposure or stock valuation can change without editing this document.
        # A new source version invalidates every earlier level before rerouting.
        row.version+=1;current=None
    for item in old:
        if item.status in ACTIVE and (not data or item.source_version!=row.version):
            item.status='superseded';item.version+=1;event(db,item,None,'superseded','The source document changed; previous approvals no longer apply.')
    db.flush()
    if not data or current:return current
    matrices=list(db.scalars(select(m.Matrix).where(m.Matrix.company_id==row.company_id,m.Matrix.is_active).order_by(m.Matrix.priority,m.Matrix.created_at,m.Matrix.id)))
    matched=[r for r in matrices if matches(r.rules,data)]
    steps=matched[0].rules['steps'] if matched else [{'role':'','hours':24,'escalation_role':''}]
    context={**data['context'],'matrix_id':str(matched[0].id) if matched else None,'matrix_version':matched[0].version if matched else None}
    item=m.Request(company_id=row.company_id,source=source,source_id=row.id,source_version=row.version,
        **{k:v for k,v in data.items() if k!='context'},context=context,steps=steps,
        due_at=utcnow()+timedelta(hours=steps[0]['hours']))
    db.add(item);db.flush();event(db,item,None,'submitted','Approval route frozen for this source version.',{'steps':steps,'matrix_id':context['matrix_id']})
    from .notifications import notify
    notify(db,item,'submitted')
    return item

def sync(db,company):
    seen=set()
    for source,row,data in a.pending(db,company):
        seen.add((source,row.id));ensure(db,source,row,data)
    for request in db.scalars(select(m.Request).where(m.Request.company_id==company,m.Request.status.in_(ACTIVE))):
        if (request.source,request.source_id) not in seen:
            request.status='superseded';request.version+=1;event(db,request,None,'superseded','Source is no longer awaiting review.')
        elif request.status=='pending' and request.due_at<=utcnow() and not request.escalated:
            request.escalated=True;request.version+=1;event(db,request,None,'escalated','Approval deadline passed; escalation role may now review this level.')
            from .notifications import notify
            notify(db,request,'escalated')
    db.flush()

def already_reviewed(db,row):
    cache=db.info.setdefault('approval_reviewed',{});key=(row.id,row.version)
    if key not in cache:
        events=list(db.scalars(select(m.Event).where(m.Event.request_id==row.id,m.Event.action=='level_approved')))
        cache[key]={str(e.actor_id) for e in events}|{str(e.data.get('on_behalf_of','')) for e in events}
    return cache[key]

def eligible(db,row,user,delegated=False):
    if not user or not user.is_active or user.company_id!=row.company_id or row.permission not in permission_codes(user):return False
    if str(user.id) in set(row.excluded)|already_reviewed(db,row):return False
    step=row.steps[row.level];roles=role_codes(user)
    return not step['role'] or step['role'] in roles or (row.escalated and bool(step['escalation_role']) and step['escalation_role'] in roles)

def authority(db,row,user):
    if eligible(db,row,user):return user
    # Delegates must retain the source business authority, and cannot inherit another delegation.
    if not user.is_active or user.company_id!=row.company_id or row.permission not in permission_codes(user) or str(user.id) in set(row.excluded)|already_reviewed(db,row):return None
    for grant in db.scalars(select(m.Delegation).where(m.Delegation.company_id==row.company_id,m.Delegation.delegate_id==user.id,m.Delegation.is_active,m.Delegation.starts_at<=utcnow(),m.Delegation.ends_at>utcnow(),m.Delegation.approval_type.in_(['*',row.approval_type]))):
        principal=db.get(User,grant.delegator_id)
        if eligible(db,row,principal):return principal
    return None

def output(db,row,user,detail=False):
    principal=authority(db,row,user) if row.status=='pending' else None
    actions=['approve','reject','clarify'] if principal else []
    if row.status=='clarification' and row.requested_by==user.id:actions=['respond']
    if row.status=='pending' and row.due_at<=utcnow() and not row.escalated and visible(row,user):actions+=['escalate']
    requester=db.get(User,row.requested_by) if row.requested_by else None
    result=c.encode({key:getattr(row,key) for key in ('id','source','source_id','source_version','code','approval_type','module','context','steps','level','status','version','due_at','escalated','created_at')})
    result.update({'requested_by':requester.full_name if requester else 'External supplier','actions':actions,'delegated':bool(principal and principal.id!=user.id)})
    result['process']=row.approval_type
    result['current_role']=row.steps[row.level]['role'] or 'Authorized source approver'
    if detail:
        result['eligible_approvers']=[person.full_name for person in db.scalars(select(User).where(User.company_id==row.company_id,User.is_active)) if row.status=='pending' and authority(db,row,person)]
        def actor_label(e):
            actor=db.get(User,e.actor_id) if e.actor_id else None
            label=actor.full_name if actor else 'System'
            principal=e.data.get('on_behalf_of')
            if principal and actor and principal!=str(actor.id):
                person=db.get(User,uuid.UUID(principal))
                if person and person.company_id==row.company_id:label+=' (on behalf of '+person.full_name+')'
            return label
        result['history']=[c.encode({'id':e.id,'action':e.action,'note':e.note,'data':e.data,'created_at':e.created_at,'actor':actor_label(e)}) for e in db.scalars(select(m.Event).where(m.Event.request_id==row.id).order_by(m.Event.created_at,m.Event.id))]
        result['source_path']={'quotation':'/sales','commercial':'/sales','credit':'/sales','procurement':'/procurement','finance':'/finance','stock':'/wms','expense':'/crm','supplier':'/onboarding','rma':'/service','cod':'/logistics','freight':'/logistics','proposal':'/masters','auction':'/auctions','auction_award':'/auctions','migration':'/migration','agreement':'/procurement/sourcing','auto_sourcing_policy':'/auctions?tab=auto-sourcing'}[row.source]
    return result

def decide(db,row,data,user):
    check_version(row,data.version)
    if not visible(row,user):fail(404,'approval_missing','This approval is unavailable.')
    source=a.load(db,row.source,row.source_id,user.company_id)
    live=a.describe(db,row.source,source)
    if source.version!=row.source_version or not live or changed_context(row.context,live['context']):fail(409,'approval_stale','The source or exposure changed. Refresh the inbox and review the current version.')
    if data.action=='respond':
        if row.status!='clarification' or row.requested_by!=user.id:fail(403,'clarification_owner','Only the requester may respond to a returned request.')
        row.status='pending';row.escalated=False;row.due_at=utcnow()+timedelta(hours=row.steps[row.level]['hours'])
        event(db,row,user,'clarification_response',data.note)
    elif data.action=='escalate':
        if row.status!='pending' or row.due_at>utcnow() or row.escalated:fail(409,'escalation_not_due','This approval is not due for escalation.')
        row.escalated=True;event(db,row,user,'escalated',data.note)
    else:
        if str(user.id) in row.excluded:fail(403,'self_approval','A different independent reviewer must review this request.')
        principal=authority(db,row,user)
        if row.status!='pending' or not principal:fail(403,'approval_authority','An independent approver with the current level role and source permission is required.')
        if data.action=='clarify':
            row.status='clarification';event(db,row,user,'clarification_requested',data.note)
        elif data.action=='approve' and row.level+1<len(row.steps):
            event(db,row,user,'level_approved',data.note,{'level':row.level+1,'on_behalf_of':str(principal.id)})
            row.level+=1;row.escalated=False;row.due_at=utcnow()+timedelta(hours=row.steps[row.level]['hours'])
        else:
            # The existing module performs final validation and posting inside this same transaction.
            previous=db.info.get('approval_execution')
            db.info['approval_execution']=True
            try:a.execute(db,row,user,data)
            finally:db.info['approval_execution']=previous
            row.status='approved' if data.action=='approve' else 'rejected'
            event(db,row,user,row.status,data.note,{'level':row.level+1,'on_behalf_of':str(principal.id),'reference':data.reference})
    row.version+=1;row.updated_at=utcnow();db.flush()
    from .notifications import notify
    notify(db,row,data.action)
    return output(db,row,user,True)

def bridge(source):
    """Existing review endpoints use the same engine; they cannot bypass a matrix."""
    def decorate(fn):
        @wraps(fn)
        def wrapped(db,row,data,user):
            if db.info.get('approval_execution'):return fn(db,row,data,user)
            actual=row
            if source=='rma':
                from app.customer_service.service import rma
                actual=rma(db,row)
            check_version(actual,data.version)
            request=ensure(db,source,actual)
            check_version(actual,data.version)
            if not request or request.status not in ACTIVE:fail(409,'approval_state','This document is not awaiting review.')
            if str(user.id) in request.excluded:return fn(db,row,data,user)
            choice=getattr(data,'decision','approve')
            decision=SimpleNamespace(version=request.version,action=choice,note=getattr(data,'note','') or getattr(data,'reference','') or 'Reviewed in source module',reference=getattr(data,'reference',''),valid_until=getattr(data,'valid_until',None),command_id=getattr(data,'command_id',uuid.uuid4()))
            decide(db,request,decision,user)
            return a.legacy_output(db,source,actual,user)
        return wrapped
    return decorate

def expense_bridge(fn):
    @wraps(fn)
    def wrapped(db,user,ident,data):
        if data.action=='submit' or db.info.get('approval_execution'):return fn(db,user,ident,data)
        row=a.load(db,'expense',ident,user.company_id);check_version(row,data.version)
        request=ensure(db,'expense',row)
        if not request or request.status not in ACTIVE:fail(409,'approval_state','Submit the expense before review.')
        decide(db,request,SimpleNamespace(version=request.version,action=data.action,note=data.note or 'Expense reviewed',reference='',valid_until=None,command_id=getattr(data,'command_id',uuid.uuid4())),user)
        return a.legacy_output(db,'expense',row,user)
    return wrapped

def save_matrix(db,data,user,ident=None):
    rule=data.model_dump(mode='json',exclude={'command_id','version','name','is_active','priority'})
    if rule['module'] not in ['*',*a.MODULES] or rule['approval_type'] not in ['*',*a.TYPES]:fail(422,'matrix_scope','Choose a known module and approval type.')
    if data.warehouse_id:
        from app.masters.models import Warehouse
        from app.masters.service import company_record
        company_record(db,Warehouse,data.warehouse_id,user.company_id)
    if data.territory_id:
        from app.masters.models import Territory
        territory=db.get(Territory,data.territory_id)
        if not territory or territory.company_id!=user.company_id:fail(422,'territory_scope','Choose a territory in this company.')
    for step in data.steps:
        for code in (step.role,step.escalation_role):
            if code and not db.scalar(select(Role.id).where(Role.code==code,(Role.company_id==user.company_id)|(Role.company_id.is_(None)))):fail(422,'matrix_role','Choose an existing company or system role.')
    row=db.get(m.Matrix,ident) if ident else None
    if ident:
        if not row or row.company_id!=user.company_id:fail(404,'matrix_missing','This matrix is unavailable.')
        check_version(row,data.version);row.version+=1
    else:
        row=m.Matrix(company_id=user.company_id,created_by=user.id);db.add(row)
    row.name=data.name;row.priority=data.priority;row.is_active=data.is_active;row.rules=rule
    db.flush();event(db,row,user,'matrix_saved',data.name,{'matrix_id':str(row.id),'version':row.version,'rules':rule})
    return c.encode({'id':row.id,'version':row.version})
