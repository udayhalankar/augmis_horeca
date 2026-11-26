"""Resolve current display names in batches; historical snapshots remain intact."""
import uuid
from collections import defaultdict
from sqlalchemy import select,or_
from app.db.models import Base,User,Permission

def present(db,events,company_id):
    actors={u.id:u.full_name for u in db.scalars(select(User).where(User.company_id==company_id,User.id.in_({e.actor_id for e in events if e.actor_id})))}
    hints=defaultdict(set)
    for table in Base.metadata.tables.values():
        for column in table.columns:
            for fk in column.foreign_keys:hints[column.name].add(fk.column.table.name)
    hints['role_ids']={'roles'};hints['permissions']={'permissions'}
    targets=defaultdict(set);permission_codes=set()
    for event in events:
        def add(target,value):
            try:targets[target].add(uuid.UUID(str(value)))
            except (ValueError,TypeError):pass
        def walk(value,key=''):
            if isinstance(value,dict):
                for k,v in value.items():walk(v,k)
            elif isinstance(value,list):
                for v in value:walk(v,key)
            elif len(hints[key])==1:
                add(next(iter(hints[key])),value)
                if key=='permissions' and isinstance(value,str):permission_codes.add(value)
        walk(event.before_data);walk(event.after_data)
        entity=(event.entity_type or '').replace('-','_')
        if entity in Base.metadata.tables:add(entity,event.entity_id)
    labels={}
    for name,ids in targets.items():
        table=Base.metadata.tables.get(name)
        if table is None or 'id' not in table.c:continue
        fields=[table.c[k] for k in ('code','name','full_name','title') if k in table.c]
        if not fields:continue
        query=select(table.c.id,*fields).where(table.c.id.in_(ids))
        if 'company_id' in table.c:
            query=query.where(or_(table.c.company_id==company_id,table.c.company_id.is_(None))) if name=='roles' else query.where(table.c.company_id==company_id)
        elif name!='permissions':continue
        for row in db.execute(query):labels[str(row[0])]=' — '.join(dict.fromkeys(str(v) for v in row[1:] if v))
    labels.update(dict(db.execute(select(Permission.code,Permission.description).where(Permission.code.in_(permission_codes))).all()))
    result=[]
    for event in events:
        result.append({'id':event.id,'actor_id':event.actor_id,'actor_name':actors.get(event.actor_id),
            'action':event.action,'entity_type':event.entity_type,'entity_id':event.entity_id,
            'before_data':event.before_data,'after_data':event.after_data,'request_id':event.request_id,
            'created_at':event.created_at,'ip_address':event.ip_address,'actor_roles':event.actor_roles,'reference_labels':labels})
    return result
