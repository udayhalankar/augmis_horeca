import uuid
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.models import User
from app.db.session import get_db
from app.masters.service import company_record
from app.services.access import permission_codes
from . import engine, schemas as s
from .configuration import REFERENCES, policy_values, record, save_policy, save_rule
from .models import CommercialPolicy
from .registry import RESOURCES

router = APIRouter(prefix='/api/v1/pricing', tags=['Pricing & commercial engine'])
channel_router = APIRouter(prefix='/api/v1', tags=['Shared channel pricing'])


@router.get('/catalog')
def catalog(user: User = Depends(require_permission('pricing.view'))):
    manage = 'pricing.manage' in permission_codes(user)
    return [{'key': r.key, 'title': r.title, 'group': 'pricing', 'can_manage': manage,
             'schema': r.schema.model_json_schema()} for r in RESOURCES] + [
        {'key': 'policy', 'title': 'Commercial rules', 'group': 'pricing', 'can_manage': manage, 'schema': s.PolicyInput.model_json_schema()}]


@router.get('/calculator-schema')
def calculator_schema(user: User = Depends(require_permission('pricing.view'))):
    schema = s.BasketInput.model_json_schema()
    if not ({'pricing.manage', 'pricing.simulate'} & permission_codes(user)):
        for key in ('pricing_date', 'price_list_id'):
            schema['properties'].pop(key, None)
    return schema


@router.get('/policy', response_model=s.PolicyInput)
def policy(user: User = Depends(require_permission('pricing.view')), db: Session = Depends(get_db)):
    item = db.get(CommercialPolicy, user.company_id)
    if not item:
        fail(409, 'pricing_not_configured', 'Initialize the company’s pricing configuration first.')
    return policy_values(item)


@router.put('/policy', response_model=s.PolicyInput)
def update_policy(data: s.PolicyInput, request: Request,
                  user: User = Depends(require_permission('pricing.manage')), db: Session = Depends(get_db)):
    return save_policy(db, data, user, request.state.request_id)


@router.post('/calculate', response_model=s.PriceResult)
def calculate(data: s.PricingInput, user: User = Depends(require_permission('pricing.view')), db: Session = Depends(get_db)):
    return engine.calculate(db, data, user)


@router.post('/basket', response_model=s.BasketResult)
def basket(data: s.BasketInput, user: User = Depends(require_permission('pricing.view')), db: Session = Depends(get_db)):
    return engine.calculate_basket(db, data, user)


def register(resource):
    model = resource.model

    def listing(q: str = Query(default='', max_length=100), page: int = Query(default=1, ge=1),
                page_size: int = Query(default=25, ge=1, le=100), active: bool | None = None,
                user: User = Depends(require_permission('pricing.view')), db: Session = Depends(get_db)):
        query = select(model).where(model.company_id == user.company_id)
        if active is not None:
            query = query.where(model.is_active == active)
        if q:
            columns = [model.name] if hasattr(model, 'name') else []
            for key, reference in REFERENCES.items():
                if hasattr(model, key):
                    query = query.outerjoin(reference, (getattr(model, key) == reference.id) & (reference.company_id == user.company_id))
                    columns.extend([reference.code, reference.name])
            query = query.where(or_(*(column.icontains(q, autoescape=True) for column in columns)))
        count = db.scalar(select(func.count()).select_from(query.subquery()))
        return {'items': [record(resource, item, db, user.company_id) for item in db.scalars(
            query.order_by(model.updated_at.desc(), model.id).offset((page - 1) * page_size).limit(page_size))],
            'total': count, 'page': page, 'page_size': page_size}

    def detail(record_id: uuid.UUID, user: User = Depends(require_permission('pricing.view')), db: Session = Depends(get_db)):
        return record(resource, company_record(db, model, record_id, user.company_id), db, user.company_id)

    def create(data, request: Request, user: User = Depends(require_permission('pricing.manage')), db: Session = Depends(get_db)):
        return save_rule(db, resource, data, user, request.state.request_id)

    def update(record_id: uuid.UUID, data, request: Request,
               user: User = Depends(require_permission('pricing.manage')), db: Session = Depends(get_db)):
        return save_rule(db, resource, data, user, request.state.request_id, record_id)

    create.__annotations__['data'] = resource.schema
    update.__annotations__['data'] = resource.schema
    for suffix, handler, methods, response in [('', listing, ['GET'], s.PricingPage[resource.schema]),
        ('', create, ['POST'], s.PricingRecord[resource.schema]), ('/{record_id}', detail, ['GET'], s.PricingRecord[resource.schema]),
        ('/{record_id}', update, ['PUT'], s.PricingRecord[resource.schema])]:
        router.add_api_route('/' + resource.key + suffix, handler, methods=methods, response_model=response,
            operation_id=f'pricing_{handler.__name__}_{resource.key.replace("-", "_")}', name=f'pricing_{handler.__name__}_{resource.key}')


for resource in RESOURCES:
    register(resource)


def register_channel(prefix, channel, permission):
    def line(data: s.PricingInput, user: User = Depends(require_permission('pricing.view')), db: Session = Depends(get_db)):
        if permission not in permission_codes(user):
            fail(403, 'permission_denied', 'You cannot access pricing for this module.')
        return engine.calculate(db, data.model_copy(update={'channel': channel}), user)

    def order(data: s.BasketInput, user: User = Depends(require_permission('pricing.view')), db: Session = Depends(get_db)):
        if permission not in permission_codes(user):
            fail(403, 'permission_denied', 'You cannot access pricing for this module.')
        return engine.calculate_basket(db, data.model_copy(update={'channel': channel}), user)

    channel_router.add_api_route(f'/{prefix}/pricing', line, methods=['POST'], response_model=s.PriceResult, name=f'{channel}_price')
    channel_router.add_api_route(f'/{prefix}/pricing/basket', order, methods=['POST'], response_model=s.BasketResult, name=f'{channel}_basket')


register_channel('crm', 'crm', 'crm.view')
register_channel('sales', 'sales', 'sales.view')
register_channel('commerce', 'ecommerce', 'commerce.view')
