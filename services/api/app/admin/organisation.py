"""Company-scoped organisation directory; positions never grant security roles."""
import uuid
from datetime import date
from typing import Literal
from fastapi import APIRouter,Depends,Request,Query
from pydantic import Field,model_validator
from sqlalchemy import select,func,or_
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.db.session import get_db
from app.db.models import User
from app.masters.schemas import Input
from app.masters.service import company_record,check_version,audit
from app.core.security import fail
from app.sales.common import encode,digest,today
from .models import OrgUnit,OrgPosition,OrgAssignment,OrgCommand
from .routes import lock_company
from app.services.access import permission_codes

router=APIRouter(prefix='/api/v1/admin/organisation',tags=['Organisation'])
KINDS=('Company','Division','Department','Team','Branch','Warehouse')
TYPES=('Head','Manager','Executive','Reviewer','Administrator','Staff')


class Command(Input):
    command_id:uuid.UUID
    version:int|None=Field(default=None,ge=1)


class UnitInput(Command):
    code:str=Field(default='',max_length=40,pattern=r'^[A-Z0-9_-]*$')
    name:str=Field(min_length=1,max_length=150)
    category:Literal['Company','Division','Department','Team','Branch','Warehouse']='Department'
    parent_id:uuid.UUID|None=None
    description:str=Field(default='',max_length=2000)
    is_active:bool=True


class PositionInput(Command):
    code:str=Field(default='',max_length=40,pattern=r'^[A-Z0-9_-]*$')
    unit_id:uuid.UUID
    name:str=Field(min_length=1,max_length=150)
    position_type:Literal['Head','Manager','Executive','Reviewer','Administrator','Staff']='Staff'
    description:str=Field(default='',max_length=2000)
    is_active:bool=True


class AssignmentInput(Command):
    position_id:uuid.UUID
    user_id:uuid.UUID
    start_date:date
    end_date:date|None=None
    notes:str=Field(default='',max_length=2000)
    is_cancelled:bool=False
    cancellation_reason:str=Field(default='',max_length=2000)

    @model_validator(mode='after')
    def valid(self):
        if self.end_date and self.end_date<self.start_date:raise ValueError('End date cannot precede start date.')
        if self.is_cancelled and len(self.cancellation_reason.strip())<5:raise ValueError('Record a meaningful cancellation reason.')
        return self


def dump(row):return encode({column.name:getattr(row,column.name) for column in row.__table__.columns})


def command(db,user,request,key,data,execute):
    lock_company(db,user)
    fingerprint=digest({'path':key,'body':data.model_dump(mode='json')})
    receipt=db.scalar(select(OrgCommand).where(OrgCommand.company_id==user.company_id,OrgCommand.actor_id==user.id,OrgCommand.command_id==data.command_id))
    if receipt:
        if receipt.fingerprint!=fingerprint:fail(409,'command_conflict','This submission identity was used with different data.')
        db.commit();return receipt.result
    result=execute()
    db.add(OrgCommand(company_id=user.company_id,actor_id=user.id,command_id=data.command_id,fingerprint=fingerprint,result=result))
    db.commit();return result


def code(db,model,user,requested,prefix,item):
    if item:
        if requested and requested!=item.code:fail(422,'immutable_code','Existing reference codes cannot change.')
        return item.code
    codes=set(db.scalars(select(model.code).where(model.company_id==user.company_id)))
    if requested:
        if requested in codes:fail(409,'org_duplicate_code','This reference code already exists.')
        return requested
    number=len(codes)+1
    while f'{prefix}-{number:03}' in codes:number+=1
    return f'{prefix}-{number:03}'


def descendants(units,ident):
    found=set();pending=[ident]
    while pending:
        current=pending.pop()
        for row in units:
            if row.parent_id==current and row.id not in found:found.add(row.id);pending.append(row.id)
    return found


def future_assignments(db,user,position_id):
    return db.scalar(select(OrgAssignment.id).where(OrgAssignment.company_id==user.company_id,OrgAssignment.position_id==position_id,~OrgAssignment.is_cancelled,or_(OrgAssignment.end_date.is_(None),OrgAssignment.end_date>=today(db,user))).limit(1))


def save(db,user,request,kind,data,ident):
    model={'units':OrgUnit,'positions':OrgPosition,'assignments':OrgAssignment}[kind]
    item=company_record(db,model,ident,user.company_id) if ident else None
    if item:check_version(item,data.version)
    before=dump(item) if item else None
    values=data.model_dump(exclude={'command_id','version'})
    if kind!='assignments':
        values['name']=data.name.strip()
        if not values['name']:fail(422,'org_name','Enter a name.')
        values['code']=code(db,model,user,data.code,'OU' if kind=='units' else 'POS',item)
    if kind=='units':
        units=list(db.scalars(select(OrgUnit).where(OrgUnit.company_id==user.company_id)))
        if data.parent_id:
            parent=company_record(db,OrgUnit,data.parent_id,user.company_id)
            if item and (parent.id==item.id or parent.id in descendants(units,item.id)):fail(409,'org_cycle','An organisation unit cannot be its own parent or move under a descendant.')
            if data.is_active and not parent.is_active:fail(409,'org_parent_inactive','Choose an active parent unit.')
            depth=1
            while parent.parent_id:
                depth+=1;parent=company_record(db,OrgUnit,parent.parent_id,user.company_id)
                if depth>=32:fail(422,'org_depth','Organisation hierarchy is too deep.')
        parents={row.id:row.parent_id for row in units}
        if item:parents[item.id]=data.parent_id
        for start in parents:
            visited=set();cursor=start
            while cursor in parents and cursor is not None:
                if cursor in visited or len(visited)>=32:fail(409,'org_cycle','The proposed hierarchy is circular or exceeds 32 levels.')
                visited.add(cursor);cursor=parents[cursor]
        if item and not data.is_active:
            if any(row.parent_id==item.id and row.is_active for row in units) or db.scalar(select(OrgPosition.id).where(OrgPosition.unit_id==item.id,OrgPosition.is_active).limit(1)):
                fail(409,'org_unit_in_use','Deactivate active sub-units and positions first. History is retained.')
    elif kind=='positions':
        unit=company_record(db,OrgUnit,data.unit_id,user.company_id)
        if data.is_active and not unit.is_active:fail(409,'org_unit_inactive','Choose an active organisation unit.')
        if item and item.unit_id!=data.unit_id and db.scalar(select(OrgAssignment.id).where(OrgAssignment.position_id==item.id).limit(1)):
            fail(409,'org_position_history','A position with assignment history cannot move to another unit. Create a new position.')
        if data.position_type=='Head' and data.is_active and db.scalar(select(OrgPosition.id).where(OrgPosition.unit_id==data.unit_id,OrgPosition.position_type=='Head',OrgPosition.is_active,OrgPosition.id!=(item.id if item else uuid.UUID(int=0))).limit(1)):
            fail(409,'org_head_exists','Only one active Head position is allowed per unit.')
        if item and not data.is_active and future_assignments(db,user,item.id):fail(409,'org_position_occupied','End or cancel current/future assignments before deactivating this position.')
    else:
        position=company_record(db,OrgPosition,data.position_id,user.company_id)
        person=company_record(db,User,data.user_id,user.company_id)
        if person.email.endswith('@system.invalid'):fail(422,'org_service_user','Choose an organisation user, not an internal worker identity.')
        if item and (item.position_id!=data.position_id or item.user_id!=data.user_id):fail(409,'org_assignment_identity','Retain assignment identity. End/cancel it and create a new assignment for another user or position.')
        if item and item.is_cancelled and not data.is_cancelled:fail(409,'org_assignment_cancelled','Cancelled assignments cannot be reinstated. Create a new dated assignment.')
        if not data.is_cancelled:
            if not item and (not position.is_active or not person.is_active):fail(409,'org_inactive','Choose an active position and user.')
            if not position.is_active and (not data.end_date or data.end_date>=today(db,user)):fail(409,'org_inactive','An inactive position cannot receive current or future assignments.')
            if item and not person.is_active and (data.start_date<item.start_date or (data.end_date or date.max)>(item.end_date or date.max)):fail(409,'org_inactive','An inactive user assignment may be shortened or cancelled, not extended.')
            overlap=select(OrgAssignment.id).where(OrgAssignment.company_id==user.company_id,OrgAssignment.position_id==data.position_id,~OrgAssignment.is_cancelled,OrgAssignment.start_date<=(data.end_date or date.max),or_(OrgAssignment.end_date.is_(None),OrgAssignment.end_date>=data.start_date),OrgAssignment.id!=(item.id if item else uuid.UUID(int=0)))
            if db.scalar(overlap.limit(1)):fail(409,'org_assignment_overlap','This position is occupied during those dates. End the existing assignment before the new start date.')
    if not item:item=model(company_id=user.company_id,version=1);db.add(item)
    else:item.version+=1
    for key,value in values.items():setattr(item,key,value)
    db.flush();result=dump(item)
    audit(db,user,request.state.request_id,'organisation.'+kind+('.updated' if ident else '.created'),model.__tablename__,item.id,before,result)
    return result


@router.get('')
def directory(user=Depends(require_permission('platform.users.view')),db:Session=Depends(get_db)):
    day=today(db,user)
    result={'today':day,'can_manage':'platform.users.manage' in permission_codes(user),'unit_categories':KINDS,'position_types':TYPES}
    for key,model in [('units',OrgUnit),('positions',OrgPosition),('assignments',OrgAssignment)]:result[key]=[dump(row) for row in db.scalars(select(model).where(model.company_id==user.company_id).order_by(model.created_at,model.id))]
    # Historical people remain resolvable after account deactivation, with no login/security data.
    people={row.id:row for row in db.scalars(select(User).where(User.company_id==user.company_id))}
    for row in result['assignments']:
        person=people.get(uuid.UUID(row['user_id']));row['user_name']=person.full_name if person else 'Unavailable user';row['user_active']=bool(person and person.is_active)
        row['status']='Cancelled' if row['is_cancelled'] else 'Scheduled' if row['start_date']>day.isoformat() else 'Past' if row['end_date'] and row['end_date']<day.isoformat() else 'Current'
    return encode(result)


@router.get('/users')
def users(q:str=Query(default='',max_length=150),include:uuid.UUID|None=None,page:int=Query(default=1,ge=1),user=Depends(require_permission('platform.users.view')),db:Session=Depends(get_db)):
    query=select(User).where(User.company_id==user.company_id,~User.email.endswith('@system.invalid'))
    if include:query=query.where(User.id==include)
    else:query=query.where(User.is_active,or_(User.full_name.icontains(q,autoescape=True),User.email.icontains(q,autoescape=True)))
    return [{'id':str(row.id),'name':row.full_name,'code':row.email,'is_active':row.is_active} for row in db.scalars(query.order_by(User.full_name,User.id).offset((page-1)*50).limit(50))]


@router.post('/{kind}')
def create(kind:Literal['units','positions','assignments'],request:Request,body:dict,user=Depends(require_permission('platform.users.manage')),db:Session=Depends(get_db)):
    return mutate(db,user,request,kind,body,None)


@router.put('/{kind}/{ident}')
def update(kind:Literal['units','positions','assignments'],ident:uuid.UUID,request:Request,body:dict,user=Depends(require_permission('platform.users.manage')),db:Session=Depends(get_db)):
    return mutate(db,user,request,kind,body,ident)


def mutate(db,user,request,kind,body,ident):
    from pydantic import ValidationError
    from fastapi.exceptions import RequestValidationError
    try:data={'units':UnitInput,'positions':PositionInput,'assignments':AssignmentInput}[kind].model_validate(body)
    except ValidationError as exc:raise RequestValidationError(exc.errors()) from exc
    return command(db,user,request,kind+('/'+str(ident) if ident else ''),data,lambda:save(db,user,request,kind,data,ident))
