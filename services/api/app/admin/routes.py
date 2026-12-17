import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.api.dependencies import require_permission
from app.core.security import fail, password_hasher
from app.db.models import AuditEvent, AuthSession, Company, Permission, Role, User, utcnow
from app.db.session import get_db
from app.masters.service import audit, check_version, company_record, seed_company
from app.services.access import permission_codes, ROLE_DEFINITIONS
from .models import CompanySettings, DocumentSequence, FinancialYear
from .schemas import FinancialYearInput, RoleInput, SequenceInput, SettingsInput, UserInput

router = APIRouter(prefix='/api/v1/admin', tags=['Administration'])


@router.get('/catalog')
def admin_catalog(actor: User = Depends(require_permission('platform.dashboard.view'))):
    grants = permission_codes(actor)
    definitions = [('users', 'Company users', 'users', UserInput), ('roles', 'Roles & permissions', 'roles', RoleInput),
        ('settings', 'Company & tax settings', 'settings', SettingsInput),
        ('financial-years', 'Financial years', 'settings', FinancialYearInput), ('sequences', 'Numbering sequences', 'sequences', SequenceInput)]
    result = []
    for key, title, permission, schema_model in definitions:
        if f'platform.{permission}.view' not in grants:
            continue
        schema = schema_model.model_json_schema()
        if key == 'users':
            schema['properties']['role_ids']['reference'] = 'roles'
            schema['properties']['role_ids']['multiple'] = True
        if key == 'roles':
            schema['properties']['permissions']['reference'] = 'permissions'
            schema['properties']['permissions']['multiple'] = True
        if key == 'settings':
            schema['properties']['current_financial_year_id']['reference'] = 'financial-years'
        result.append({'key': key, 'title': title, 'group': 'administration', 'schema': schema,
                       'can_manage': f'platform.{permission}.manage' in grants})
    return result


def dump(item, fields):
    return jsonable_encoder({field: getattr(item, field) for field in fields})


def role_info(role):
    return {**dump(role, ('id', 'code', 'name', 'version')), 'system': role.company_id is None,
            'permissions': sorted(p.code for p in role.permissions)}


RECLAIM_PORTAL_ROLES = ('reclaim_requester', 'reclaim_provider')


def user_record(user):
    return {**dump(user, ('id', 'email', 'full_name', 'is_active', 'version', 'created_at')),
            'role_ids': [str(r.id) for r in user.roles], 'roles': [r.name for r in user.roles]}


def available_roles(db, company_id):
    return select(Role).where(or_(Role.company_id.is_(None), Role.company_id == company_id))


def lock_company(db, user):
    return db.scalar(select(Company).where(Company.id == user.company_id).with_for_update())


@router.get('/permissions')
def permissions(user: User = Depends(require_permission('platform.roles.view')), db: Session = Depends(get_db)):
    return [dump(p, ('code', 'description')) for p in db.scalars(select(Permission).order_by(Permission.code))]


@router.get('/roles')
def roles(user: User = Depends(require_permission('platform.roles.view')), db: Session = Depends(get_db)):
    return [role_info(r) for r in db.scalars(available_roles(db, user.company_id).order_by(Role.name))]


def save_role(db, data, actor, request, role_id=None):
    role = company_record(db, Role, role_id, actor.company_id, lock=True) if role_id else None
    before = role_info(role) if role else None
    if role:
        check_version(role, data.version)
        if role.code != data.code:
            fail(422, 'immutable_code', 'Role codes cannot change.')
    if data.code in ROLE_DEFINITIONS:
        fail(422, 'reserved_role', 'This role code is reserved.')
    grants = set(data.permissions)
    if not grants <= permission_codes(actor) or 'platform.owner.manage' in grants:
        fail(403, 'permission_escalation', 'You may grant only permissions you hold. Owner authority is reserved for the Owner role.')
    permissions = list(db.scalars(select(Permission).where(Permission.code.in_(grants))))
    if len(permissions) != len(grants):
        fail(422, 'unknown_permission', 'One or more permissions do not exist.')
    if not role:
        role = Role(company_id=actor.company_id, code=data.code, name=data.name, version=1)
        db.add(role)
    else:
        role.version += 1
    role.name, role.permissions = data.name, permissions
    db.flush()
    audit(db, actor, request.state.request_id, 'roles.updated' if role_id else 'roles.created', 'roles', role.id, before, role_info(role))
    db.commit()
    return role_info(role)


@router.post('/roles')
def create_role(data: RoleInput, request: Request, actor: User = Depends(require_permission('platform.roles.manage')), db: Session = Depends(get_db)):
    return save_role(db, data, actor, request)


@router.put('/roles/{role_id}')
def update_role(role_id: uuid.UUID, data: RoleInput, request: Request,
                actor: User = Depends(require_permission('platform.roles.manage')), db: Session = Depends(get_db)):
    return save_role(db, data, actor, request, role_id)


@router.get('/users')
def users(q: str = Query(default='', max_length=100), page: int = Query(default=1, ge=1),
          actor: User = Depends(require_permission('platform.users.view')), db: Session = Depends(get_db)):
    # RECLAIM requesters and providers are outside businesses, managed in RECLAIM, not here.
    query = select(User).where(User.company_id == actor.company_id, ~User.roles.any(Role.code.in_(RECLAIM_PORTAL_ROLES)))
    if q:
        query = query.where(or_(User.full_name.icontains(q, autoescape=True), User.email.icontains(q, autoescape=True)))
    return {'items': [user_record(u) for u in db.scalars(query.order_by(User.full_name, User.id).offset((page - 1) * 25).limit(25))],
            'total': db.scalar(select(func.count()).select_from(query.subquery())), 'page': page, 'page_size': 25}


def save_user(db, data, actor, request, user_id=None):
    lock_company(db, actor)  # Serializes owner membership and last-owner checks.
    item = company_record(db, User, user_id, actor.company_id, lock=True) if user_id else None
    if str(data.email).endswith('@system.invalid') or (item and item.email.endswith('@system.invalid')):fail(409,'service_identity_protected','Internal worker identities cannot be provisioned or changed from user administration.')
    if item and any(r.code in RECLAIM_PORTAL_ROLES for r in item.roles):
        fail(409, 'reclaim_account', 'SevaSutra requesters and providers are managed in SevaSutra.')
    if item:
        check_version(item, data.version)
    elif not data.password:
        fail(422, 'password_required', 'Set an initial password.')
    roles = list(db.scalars(available_roles(db, actor.company_id).where(Role.id.in_(set(data.role_ids)))))
    if len(roles) != len(set(data.role_ids)):
        fail(422, 'invalid_role', 'Select roles belonging to this company.')
    owner_role = lambda role: role.company_id is None and role.code == 'owner'
    was_owner = item and any(owner_role(r) for r in item.roles)
    is_owner = any(owner_role(r) for r in roles)
    actor_grants = permission_codes(actor)
    if (was_owner or is_owner) and 'platform.owner.manage' not in actor_grants:
        fail(403, 'owner_protected', 'Only an owner may change an owner account.')
    grants = {p.code for r in roles for p in r.permissions}
    # Provisioning the built-in Customer role delegates shopping identity without
    # giving staff a customer session themselves. All other grants remain bounded.
    if "commerce.accounts.manage" in actor_grants and any(r.company_id is None and r.code == "customer" for r in roles):
        actor_grants = actor_grants | {"commerce.customer"}
    if 'srm.accounts.manage' in actor_grants and any(r.company_id is None and r.code == 'supplier' for r in roles):
        actor_grants = actor_grants | {'srm.portal','auctions.bid'}
    if not grants <= actor_grants:
        fail(403, 'permission_escalation', 'You cannot assign a role with permissions you do not hold.')
    if item and item.id == actor.id and (not data.is_active or set(data.role_ids) != {r.id for r in item.roles}):
        fail(409, 'self_lockout', 'Ask another administrator to change your roles or deactivate your account.')
    if was_owner and item.is_active and (not is_owner or not data.is_active):
        owners = list(db.scalars(select(User).where(User.company_id == actor.company_id, User.is_active)))
        if not any(u.id != item.id and any(owner_role(r) for r in u.roles) for u in owners):
            fail(409, 'last_owner', 'Keep at least one active owner.')
    before = user_record(item) if item else None
    if not item:
        item = User(company_id=actor.company_id, email=str(data.email).lower(), full_name=data.full_name, version=1)
        db.add(item)
    else:
        item.version += 1
    item.email, item.full_name, item.is_active, item.roles = str(data.email).lower(), data.full_name, data.is_active, roles
    if data.password:
        from app.core.security import validate_password
        validate_password(data.password)
        item.password_hash = password_hasher.hash(data.password)
    db.flush()
    if user_id and (data.password or not data.is_active):
        db.execute(update(AuthSession).where(AuthSession.user_id == item.id, AuthSession.revoked_at.is_(None)).values(revoked_at=utcnow()))
    audit(db, actor, request.state.request_id, 'users.updated' if user_id else 'users.created', 'users', item.id, before, user_record(item))
    if data.password:
        audit(db, actor, request.state.request_id, 'users.password_set', 'users', item.id)
    db.commit()
    return user_record(item)


@router.post('/users')
def create_user(data: UserInput, request: Request, actor: User = Depends(require_permission('platform.users.manage')), db: Session = Depends(get_db)):
    return save_user(db, data, actor, request)


@router.put('/users/{user_id}')
def update_user(user_id: uuid.UUID, data: UserInput, request: Request,
                actor: User = Depends(require_permission('platform.users.manage')), db: Session = Depends(get_db)):
    return save_user(db, data, actor, request, user_id)


SEQ_FIELDS = ('id', 'document_type', 'prefix', 'padding', 'next_value', 'is_active', 'version')


@router.get('/sequences')
def sequences(actor: User = Depends(require_permission('platform.sequences.view')), db: Session = Depends(get_db)):
    return [{**dump(s, SEQ_FIELDS), 'preview': f'{s.prefix}{s.next_value:0{s.padding}d}'} for s in db.scalars(
        select(DocumentSequence).where(DocumentSequence.company_id == actor.company_id).order_by(DocumentSequence.document_type))]


@router.put('/sequences/{sequence_id}')
def update_sequence(sequence_id: uuid.UUID, data: SequenceInput, request: Request,
                    actor: User = Depends(require_permission('platform.sequences.manage')), db: Session = Depends(get_db)):
    item = company_record(db, DocumentSequence, sequence_id, actor.company_id, lock=True)
    check_version(item, data.version)
    if data.next_value < item.next_value:
        fail(422, 'sequence_rewind', 'The next number cannot be reduced.')
    before = dump(item, SEQ_FIELDS)
    for key, value in data.model_dump(exclude={'version'}).items():
        setattr(item, key, value)
    item.version += 1
    audit(db, actor, request.state.request_id, 'sequences.updated', 'sequences', item.id, before, dump(item, SEQ_FIELDS))
    db.commit()
    return {**dump(item, SEQ_FIELDS), 'preview': f'{item.prefix}{item.next_value:0{item.padding}d}'}


FY_FIELDS = ('id', 'name', 'start_date', 'end_date', 'is_closed', 'version')


@router.get('/financial-years')
def financial_years(actor: User = Depends(require_permission('platform.settings.view')), db: Session = Depends(get_db)):
    return [dump(f, FY_FIELDS) for f in db.scalars(select(FinancialYear).where(FinancialYear.company_id == actor.company_id).order_by(FinancialYear.start_date.desc()))]


def save_year(db, data, actor, request, year_id=None):
    lock_company(db, actor)
    item = company_record(db, FinancialYear, year_id, actor.company_id, lock=True) if year_id else None
    if item:
        check_version(item, data.version)
    if item and (item.start_date!=data.start_date or item.end_date!=data.end_date):
        from app.finance.models import Journal
        if db.scalar(select(Journal.id).where(Journal.company_id==actor.company_id,Journal.financial_year_id==item.id).limit(1)):fail(409,'financial_year_history','A year containing Finance postings cannot change its date boundaries.')
    query = select(FinancialYear.id).where(FinancialYear.company_id == actor.company_id,
        FinancialYear.start_date <= data.end_date, FinancialYear.end_date >= data.start_date)
    if item:
        query = query.where(FinancialYear.id != item.id)
    if db.scalar(query.limit(1)):
        fail(422, 'overlapping_year', 'Financial year dates cannot overlap.')
    settings = db.get(CompanySettings, actor.company_id)
    if item and data.is_closed and settings and settings.current_financial_year_id == item.id:
        fail(409, 'current_year', 'Choose another current financial year before closing this one.')
    before = dump(item, FY_FIELDS) if item else None
    if not item:
        item = FinancialYear(company_id=actor.company_id, version=1)
        db.add(item)
    else:
        item.version += 1
    for key, value in data.model_dump(exclude={'version'}).items():
        setattr(item, key, value)
    db.flush()
    audit(db, actor, request.state.request_id, 'financial-years.updated' if year_id else 'financial-years.created', 'financial-years', item.id, before, dump(item, FY_FIELDS))
    db.commit()
    return dump(item, FY_FIELDS)


@router.post('/financial-years')
def create_year(data: FinancialYearInput, request: Request, actor: User = Depends(require_permission('platform.settings.manage')), db: Session = Depends(get_db)):
    return save_year(db, data, actor, request)


@router.put('/financial-years/{year_id}')
def update_year(year_id: uuid.UUID, data: FinancialYearInput, request: Request,
                actor: User = Depends(require_permission('platform.settings.manage')), db: Session = Depends(get_db)):
    return save_year(db, data, actor, request, year_id)


def settings_info(db, actor):
    item = db.get(CompanySettings, actor.company_id)
    return {**dump(item, tuple(k for k in SettingsInput.model_fields if k != 'company_name')), 'company_name': actor.company.name}


@router.get('/settings')
def settings(actor: User = Depends(require_permission('platform.settings.view')), db: Session = Depends(get_db)):
    if not db.get(CompanySettings, actor.company_id):
        seed_company(db, actor.company_id)
        db.commit()
    return settings_info(db, actor)


@router.put('/settings')
def update_settings(data: SettingsInput, request: Request,
                    actor: User = Depends(require_permission('platform.settings.manage')), db: Session = Depends(get_db)):
    company = lock_company(db, actor)
    item = db.scalar(select(CompanySettings).where(CompanySettings.company_id == actor.company_id).with_for_update().execution_options(populate_existing=True))
    if not item:
        fail(409, 'settings_missing', 'Load company settings first.')
    check_version(item, data.version)
    if item.currency != data.currency or item.tax_rounding_places != data.tax_rounding_places or item.timezone != data.timezone:
        from app.finance.models import Control
        if db.get(Control,actor.company_id):fail(409,'finance_settings_locked','Active Finance fixes company currency, monetary precision and accounting timezone.')
    if item.currency != data.currency or item.tax_rounding_places != data.tax_rounding_places:
        from app.procurement.models import Document as PurchaseDocument
        if db.scalar(select(PurchaseDocument.id).where(PurchaseDocument.company_id == actor.company_id).limit(1)):
            fail(409,'procurement_currency_history','Procurement history fixes company currency and money precision. Resolve currency migration through a dedicated finance process.')
    if data.current_financial_year_id:
        year = company_record(db, FinancialYear, data.current_financial_year_id, actor.company_id)
        if year.is_closed:
            fail(422, 'closed_year', 'The current financial year must be open.')
    before = settings_info(db, actor)
    company.name = data.company_name
    for key, value in data.model_dump(exclude={'company_name', 'version'}).items():
        setattr(item, key, value)
    item.version += 1
    audit(db, actor, request.state.request_id, 'settings.updated', 'settings', actor.company_id, before, settings_info(db, actor))
    db.commit()
    return settings_info(db, actor)


@router.get('/audit')
def audit_history(q: str = Query(default='', max_length=100), entity_type: str = Query(default='', max_length=60),
                  entity_id: str = Query(default='', max_length=60), page: int = Query(default=1, ge=1),
                  actor: User = Depends(require_permission('platform.audit.view')), db: Session = Depends(get_db)):
    query = select(AuditEvent).where(AuditEvent.company_id == actor.company_id)
    if q:
        query = query.where(AuditEvent.action.icontains(q, autoescape=True))
    if entity_type:
        query = query.where(AuditEvent.entity_type == entity_type)
    if entity_id:
        query = query.where(AuditEvent.entity_id == entity_id)
    from .audit_display import present
    events=list(db.scalars(query.order_by(AuditEvent.created_at.desc(), AuditEvent.id).offset((page-1)*25).limit(25)))
    return {'items': jsonable_encoder(present(db,events,actor.company_id)),
            'total': db.scalar(select(func.count()).select_from(query.subquery())), 'page': page, 'page_size': 25}

