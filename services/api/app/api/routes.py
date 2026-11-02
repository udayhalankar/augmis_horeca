import hashlib
import json
import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.api.dependencies import current_user, require_permission
from app.api.schemas import (LoginInput, ModuleInfo, PlatformOverview, RefreshInput,
                             SyncedNote, SyncInput, SyncResult, TokenPair, UserInfo)
from app.core.security import fail
from app.db.models import AuditEvent, Role, SyncOperation, User, utcnow
from app.db.session import get_db
from app.services import auth
from app.services.access import MODULES, permission_codes, user_info

router = APIRouter(prefix='/api/v1')


@router.get('/health', tags=['Health'])
def health() -> dict[str, str]:
    return {'status': 'ok', 'service': 'nexahoreca-api'}


@router.get('/ready', tags=['Health'])
def ready(db: Session = Depends(get_db)) -> dict[str, str]:
    db.execute(text('SELECT version_num FROM alembic_version')).scalar_one()
    db.execute(select(User.id).limit(1))
    return {'status': 'ready', 'database': 'connected'}


@router.post('/auth/login', response_model=TokenPair, tags=['Authentication'])
def login(data: LoginInput, request: Request, response: Response, db: Session = Depends(get_db)):
    response.headers['Cache-Control'] = 'no-store'
    return auth.login(db, data, request.client.host if request.client else 'unknown', request.state.request_id)


@router.post('/auth/refresh', response_model=TokenPair, tags=['Authentication'])
def refresh(data: RefreshInput, request: Request, response: Response, db: Session = Depends(get_db)):
    response.headers['Cache-Control'] = 'no-store'
    return auth.refresh(db, data.refresh_token, request.state.request_id)


@router.post('/auth/logout', status_code=204, tags=['Authentication'])
def logout(data: RefreshInput, request: Request, db: Session = Depends(get_db)) -> None:
    auth.logout(db, data.refresh_token, request.state.request_id)


@router.get('/auth/me', response_model=UserInfo, tags=['Authentication'])
def me(user: User = Depends(current_user)):
    return user_info(user)


@router.get('/platform/overview', response_model=PlatformOverview, tags=['Platform'])
def overview(user: User = Depends(require_permission('platform.dashboard.view')), db: Session = Depends(get_db)):
    permissions = permission_codes(user)
    count = db.scalar(select(func.count()).select_from(SyncOperation).where(
        SyncOperation.company_id == user.company_id, SyncOperation.user_id == user.id))
    return PlatformOverview(company_name=user.company.name,
                            modules=[ModuleInfo(**module) for module in MODULES if module['permission'] in permissions],
                            sync_note_count=count, foundation_status='ready')


@router.get('/platform/modules/{module_id}', response_model=ModuleInfo, tags=['Platform'])
def module(module_id: str, user: User = Depends(current_user)):
    item = next((module for module in MODULES if module['id'] == module_id), None)
    if not item:
        fail(404, 'module_not_found', 'This module does not exist.')
    if item['permission'] not in permission_codes(user):
        fail(403, 'permission_denied', 'You do not have permission to access this module.')
    return item


@router.get('/platform/users', tags=['Administration'])
def users(user: User = Depends(require_permission('platform.users.view')), db: Session = Depends(get_db)) -> list[UserInfo]:
    return [user_info(item) for item in db.scalars(select(User).where(User.company_id == user.company_id).order_by(User.full_name))]


@router.get('/platform/roles', tags=['Administration'])
def roles(user: User = Depends(require_permission('platform.roles.view')), db: Session = Depends(get_db)) -> list[dict[str, str | list[str]]]:
    return [{'code': role.code, 'name': role.name, 'permissions': sorted(p.code for p in role.permissions)}
            for role in db.scalars(select(Role).where((Role.company_id.is_(None)) | (Role.company_id == user.company_id)).order_by(Role.name))]


@router.get('/platform/audit', tags=['Administration'])
def audit(user: User = Depends(require_permission('platform.audit.view')), db: Session = Depends(get_db)) -> list[dict[str, str | None]]:
    events = db.scalars(select(AuditEvent).where(AuditEvent.company_id == user.company_id)
                        .order_by(AuditEvent.created_at.desc()).limit(100))
    return [{'id': str(event.id), 'action': event.action, 'actor_id': str(event.actor_id) if event.actor_id else None,
             'request_id': event.request_id, 'created_at': event.created_at.isoformat()} for event in events]


@router.post('/sync/operations', response_model=SyncResult, tags=['Synchronization'])
def synchronize(data: SyncInput, request: Request,
                user: User = Depends(require_permission('platform.sync.write')), db: Session = Depends(get_db)):
    if data.user_id != user.id or data.company_id != user.company_id:
        fail(409, 'sync_account_changed', 'This queued operation belongs to another account. Sign in with its original account.')
    # A foundation note exercises transport; commercial commands get their own services later.
    fingerprint = hashlib.sha256(json.dumps(data.model_dump(mode='json'), sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    operation_id = uuid.uuid4()
    result = db.execute(insert(SyncOperation).values(
        id=operation_id, company_id=user.company_id, user_id=user.id, client_id=data.client_id,
        operation_type=data.operation_type, payload=data.payload.model_dump(), payload_hash=fingerprint,
        client_created_at=data.client_created_at, created_at=utcnow(),
    ).on_conflict_do_nothing(constraint='uq_sync_actor_client').returning(SyncOperation.id)).scalar_one_or_none()
    operation = db.scalar(select(SyncOperation).where(SyncOperation.company_id == user.company_id,
                           SyncOperation.user_id == user.id, SyncOperation.client_id == data.client_id))
    if operation.payload_hash != fingerprint:
        fail(409, 'idempotency_conflict', 'This operation ID was already used with different content.')
    if result:
        auth.record_audit(db, user, 'sync.note_accepted', request.state.request_id)
    db.commit()
    return SyncResult(id=operation.id, client_id=data.client_id,
                      status='accepted' if result else 'duplicate', created_at=operation.created_at)


@router.get('/sync/notes', response_model=list[SyncedNote], tags=['Synchronization'])
def notes(user: User = Depends(require_permission('platform.sync.write')), db: Session = Depends(get_db)):
    operations = db.scalars(select(SyncOperation).where(SyncOperation.company_id == user.company_id,
                            SyncOperation.user_id == user.id).order_by(SyncOperation.created_at.desc()).limit(50))
    return [SyncedNote(id=operation.id, client_id=operation.client_id,
                       text=operation.payload['text'], created_at=operation.created_at) for operation in operations]
