"""Security controls are authorized independently of the administration UI."""
import uuid
from datetime import timedelta
from fastapi import APIRouter,Depends,Request
from pydantic import BaseModel,ConfigDict,Field
from sqlalchemy import select, text
from app.api.dependencies import current_user,require_permission
from app.core.config import get_settings
from app.core.security import fail,password_hasher,password_rule,validate_password
from app.db.models import AuthSession,User,utcnow
from app.db.session import get_db
from app.masters.service import audit
from app.services.access import permission_codes

router=APIRouter(prefix='/api/v1/security',tags=['Security'])

class PasswordInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    current_password: str=Field(min_length=1,max_length=256)
    new_password: str=Field(min_length=9,max_length=128)

@router.get('/policy')
def policy(user=Depends(current_user)):
    settings=get_settings()
    return dict(password_min_length=settings.password_min_length,password_max_length=128,password_rule=password_rule(),
        idle_minutes=settings.session_idle_minutes,absolute_days=settings.refresh_token_days,
        access_minutes=settings.access_token_minutes,refresh_rotation=True,backend_authorization=True)

@router.get('/sessions')
def sessions(user_id: uuid.UUID|None=None,user=Depends(current_user),db=Depends(get_db)):
    target=user_id or user.id
    if target!=user.id:
        if 'platform.users.manage' not in permission_codes(user):fail(403,'permission_denied','You cannot manage another user’s sessions.')
        subject=db.get(User,target)
        if not subject or subject.company_id!=user.company_id:fail(404,'user_missing','User not found.')
        if any(r.code=='owner' and r.company_id is None for r in subject.roles) and 'platform.owner.manage' not in permission_codes(user):fail(403,'owner_protected','Only an owner may manage an owner’s sessions.')
    now=utcnow();cutoff=now-timedelta(minutes=get_settings().session_idle_minutes)
    return [dict(id=str(s.id),client_name=s.client_name,created_at=s.created_at,last_seen_at=s.last_seen_at,expires_at=s.expires_at)
        for s in db.scalars(select(AuthSession).where(AuthSession.user_id==target,AuthSession.revoked_at.is_(None),AuthSession.expires_at>now,AuthSession.last_seen_at>cutoff).order_by(AuthSession.created_at.desc()).limit(100))]

@router.post('/sessions/{ident}/revoke')
def revoke(ident:uuid.UUID,request:Request,user=Depends(current_user),db=Depends(get_db)):
    item=db.scalar(select(AuthSession).join(User).where(AuthSession.id==ident,User.company_id==user.company_id).with_for_update())
    if not item:fail(404,'session_missing','Session not found.')
    if item.user_id!=user.id:
        # Reuse the exact same company/owner authorization as listing.
        sessions(item.user_id,user,db)
    item.revoked_at=utcnow()
    audit(db,user,request.state.request_id,'security.session_revoked','auth_sessions',ident)
    db.commit();return {'revoked':True}

@router.post('/password')
def password(data:PasswordInput,request:Request,user=Depends(current_user),db=Depends(get_db)):
    user=db.scalar(select(User).where(User.id==user.id).with_for_update(of=User).execution_options(populate_existing=True))
    if not password_hasher.verify(data.current_password,user.password_hash):fail(400,'current_password','Current password is incorrect.')
    validate_password(data.new_password)
    if password_hasher.verify(data.new_password,user.password_hash):fail(422,'password_reused','Choose a different password.')
    user.password_hash=password_hasher.hash(data.new_password);user.version+=1
    for item in db.scalars(select(AuthSession).where(AuthSession.user_id==user.id,AuthSession.revoked_at.is_(None)).with_for_update()):item.revoked_at=utcnow()
    audit(db,user,request.state.request_id,'security.password_changed','users',user.id)
    db.commit();return {'reauthenticate':True}

@router.get('/controls')
def controls(user=Depends(require_permission('platform.audit.view')),db=Depends(get_db)):
    rows=db.execute(text("SELECT event_object_table,trigger_name FROM information_schema.triggers WHERE trigger_schema='public' AND trigger_name IN ('nexa_changes','nexa_retain','nexa_audit_immutable') GROUP BY event_object_table,trigger_name ORDER BY event_object_table,trigger_name")).all()
    from .backup import latest_backup
    latest=latest_backup()
    from datetime import datetime,timezone
    return dict(latest_backup_at=datetime.fromtimestamp(latest,timezone.utc).isoformat() if latest else None,backup_scheduler_enabled=get_settings().backup_scheduler_enabled,audited_tables=[r[0] for r in rows if r[1]=='nexa_changes'],retained_tables=[r[0] for r in rows if r[1]=='nexa_retain'],audit_immutable=any(r[1]=='nexa_audit_immutable' for r in rows))
