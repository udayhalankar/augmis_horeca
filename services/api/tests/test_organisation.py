import uuid
from datetime import date,timedelta
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
import pytest
from sqlalchemy import select,delete,func
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.admin import organisation as o
from app.admin.models import OrgUnit,OrgPosition,OrgAssignment,OrgCommand
from app.db.models import AuditEvent,User
from test_masters import owner
from test_foundation import header,sign_in
from test_sales import committed_sales_company

BASE='/api/v1/admin/organisation'


def write(client,auth,kind,body,ident=None,expected=200):
    schema={'units':o.UnitInput,'positions':o.PositionInput,'assignments':o.AssignmentInput}[kind]
    payload={'command_id':str(uuid.uuid4()),**{k:v for k,v in body.items() if k in schema.model_fields}}
    result=client.request('PUT' if ident else 'POST',BASE+'/'+kind+('/'+ident if ident else ''),headers=auth,json=payload)
    assert result.status_code==expected,result.text
    return result.json()


def test_units_positions_dated_history_and_security_roles_are_independent(client,accounts,owner,db):
    before=client.get('/api/v1/auth/me',headers=owner).json()
    day=date.fromisoformat(client.get(BASE,headers=owner).json()['today'])
    unit=write(client,owner,'units',{'name':'Western India Sales','category':'Division'})
    child=write(client,owner,'units',{'name':'Pune Field Sales','parent_id':unit['id']})
    head=write(client,owner,'positions',{'name':'Regional Sales Head','unit_id':child['id'],'position_type':'Head'})
    assert unit['code']=='OU-001' and head['code']=='POS-001'
    write(client,owner,'positions',{'name':'Another Head','unit_id':child['id'],'position_type':'Head'},expected=409)
    write(client,owner,'units',{**unit,'parent_id':child['id']},unit['id'],409)
    body={'position_id':head['id'],'user_id':str(accounts['owner'].id),'start_date':str(day-timedelta(days=30)),'end_date':str(day-timedelta(days=1))}
    first=write(client,owner,'assignments',body)
    write(client,owner,'assignments',{**body,'start_date':body['end_date']},expected=409)
    current=write(client,owner,'assignments',{**body,'start_date':str(day),'end_date':None})
    write(client,owner,'positions',{**head,'is_active':False},head['id'],409)
    write(client,owner,'units',{**unit,'is_active':False},unit['id'],409)
    view=client.get(BASE,headers=owner).json();assert {a['status'] for a in view['assignments']}=={'Past','Current'}
    assert len(view['assignments'])==2 and view['assignments'][1]['user_name']==accounts['owner'].full_name
    cancelled=write(client,owner,'assignments',{**current,'is_cancelled':True,'cancellation_reason':'Incorrect assignment recorded'},current['id'])
    write(client,owner,'assignments',{**cancelled,'is_cancelled':False},current['id'],409)
    ended=write(client,owner,'positions',{**head,'is_active':False},head['id'])
    assert not ended['is_active']
    write(client,owner,'positions',{**ended,'name':'Stale update','version':1},head['id'],409)
    after=client.get('/api/v1/auth/me',headers=owner).json();assert before['roles']==after['roles'] and before['permissions']==after['permissions']
    assert db.scalar(select(AuditEvent).where(AuditEvent.action=='organisation.assignments.updated')) is not None
    with pytest.raises(DBAPIError),db.begin_nested():db.execute(delete(OrgAssignment).where(OrgAssignment.id==uuid.UUID(first['id'])))


def test_scope_invalid_dates_retries_and_inactive_references(client,accounts,owner,db):
    unit=write(client,owner,'units',{'name':'Distribution'})
    position=write(client,owner,'positions',{'name':'Dispatch Supervisor','unit_id':unit['id']})
    field=header(sign_in(client,accounts,'field'));other=header(sign_in(client,accounts,'other'))
    assert client.get(BASE,headers=field).status_code==403
    assert client.post(BASE+'/units',headers=field,json={'name':'Denied'}).status_code==403
    write(client,other,'positions',{'name':'Wrong company','unit_id':unit['id']},expected=404)
    write(client,owner,'assignments',{'position_id':position['id'],'user_id':str(accounts['other'].id),'start_date':'2026-01-01'},expected=404)
    write(client,owner,'assignments',{'position_id':position['id'],'user_id':str(accounts['owner'].id),'start_date':'2026-02-01','end_date':'2026-01-01'},expected=422)
    payload={'command_id':str(uuid.uuid4()),'name':'Customer Service','category':'Department'}
    first=client.post(BASE+'/units',headers=owner,json=payload);second=client.post(BASE+'/units',headers=owner,json=payload)
    assert first.status_code==second.status_code==200 and first.json()==second.json()
    assert client.post(BASE+'/units',headers=owner,json={**payload,'name':'Changed retry'}).status_code==409
    inactive=write(client,owner,'units',{'name':'Former Branch','is_active':False})
    write(client,owner,'positions',{'name':'Inactive parent','unit_id':inactive['id']},expected=409)
    assert client.get(BASE+'/users',params={'include':str(accounts['other'].id)},headers=owner).json()==[]


@pytest.mark.parametrize('duplicate',[True,False])
def test_concurrent_occupants_and_duplicate_commands_are_serialized(engine,committed_sales_company,duplicate):
    ids=committed_sales_company;request=SimpleNamespace(state=SimpleNamespace(request_id='org-concurrency'))
    with Session(engine) as db:
        actor=db.get(User,ids['actor'])
        def create(kind,body):return o.mutate(db,actor,request,kind,{'command_id':str(uuid.uuid4()),**body},None)
        unit=create('units',{'name':'Concurrency unit'});position=create('positions',{'name':'Single occupant','unit_id':unit['id']})
    def run(command_id):
        with Session(engine) as db:
            try:return o.mutate(db,db.get(User,ids['actor']),request,'assignments',{'command_id':str(command_id),'position_id':position['id'],'user_id':str(ids['actor']),'start_date':'2026-01-01'},None)
            except HTTPException as exc:db.rollback();return exc.status_code
    same=uuid.uuid4()
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,[same,same if duplicate else uuid.uuid4()]))
    if duplicate:assert results[0]==results[1] and isinstance(results[0],dict)
    else:assert sum(isinstance(r,dict) for r in results)==1 and 409 in results
    with ThreadPoolExecutor(max_workers=2) as pool:conflicts=list(pool.map(run,[uuid.uuid4(),uuid.uuid4()]))
    assert conflicts==[409,409]
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(OrgAssignment).where(OrgAssignment.position_id==uuid.UUID(position['id'])))==1


def test_database_guard_rejects_concurrent_overlaps(engine,committed_sales_company):
    from threading import Barrier
    ids=committed_sales_company;request=SimpleNamespace(state=SimpleNamespace(request_id='org-database-guard'))
    with Session(engine) as db:
        actor=db.get(User,ids['actor'])
        unit=o.mutate(db,actor,request,'units',{'command_id':str(uuid.uuid4()),'name':'Database guarded unit'},None)
        position=o.mutate(db,actor,request,'positions',{'command_id':str(uuid.uuid4()),'name':'Guarded position','unit_id':unit['id']},None)
    barrier=Barrier(2)
    def run(_):
        with Session(engine) as db:
            db.add(OrgAssignment(company_id=ids['company'],position_id=uuid.UUID(position['id']),user_id=ids['actor'],start_date=date(2026,1,1)))
            barrier.wait(timeout=10)
            try:db.commit();return 'accepted'
            except DBAPIError:db.rollback();return 'rejected'
    with ThreadPoolExecutor(max_workers=2) as pool:assert sorted(pool.map(run,range(2)))==['accepted','rejected']
