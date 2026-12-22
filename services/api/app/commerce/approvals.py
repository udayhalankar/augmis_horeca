"""Product approvals: drafts (for example from a catalogue import) wait here until an approver lets them into the catalogue.

A configurable product is approved or rejected as one listing, with all its variants."""
import uuid
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.models import User
from app.db.session import get_db
from app.masters import models as master
from app.masters import service as masters
from app.masters.schemas import Input
from app.sales import common as c
from .catalog import configurable_families, family_web, images_for, one_transaction

router = APIRouter(prefix='/api/v1', tags=['Storefront catalogue'])
view = require_permission('masters.products.view')
approve = require_permission('masters.products.approve')
PAGE = 25
SORTS = ('updated_at', 'name', 'brand', 'category', 'hsn', 'unit', 'price', 'supplier', 'checks')


class Pick(Input):
    kind: Literal['simple', 'configurable']
    id: uuid.UUID


class Decision(Input):
    action: Literal['approve', 'reject']
    items: list[Pick] = Field(min_length=1, max_length=200)
    reason: str = Field(default='', max_length=500)
    publish: bool = Field(default=True, description='When approving, also publish sellable stock items to the storefront.')


def _names(db, model, ids):
    ids = {i for i in ids if i}
    return {r.id: r for r in db.scalars(select(model).where(model.id.in_(ids)))} if ids else {}


def pending(db, company_id, status='draft', q='', page=1, sort='updated_at', direction='desc'):
    P = master.Product
    where = [P.company_id == company_id, P.catalogue_status == status, P.is_active.is_(True)]
    if q:
        family_ids = select(master.ProductFamily.id).where(master.ProductFamily.company_id == company_id, master.ProductFamily.name.icontains(q, autoescape=True))
        where.append(or_(P.name.icontains(q, autoescape=True), P.code.icontains(q, autoescape=True), P.brand.icontains(q, autoescape=True), P.family_id.in_(family_ids)))
    rows = list(db.scalars(select(P).where(*where).order_by(P.updated_at.desc(), P.code)))
    families = configurable_families(db, company_id)
    groups: dict = {}
    order: list = []
    for r in rows:
        key = ('configurable', r.family_id) if r.family_id in families else ('simple', r.id)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(r)
    total = len(order)
    shown = rows
    cats = _names(db, master.ProductCategory, {r.category_id for r in shown} | {r.subcategory_id for r in shown})
    sups = _names(db, master.Supplier, {r.preferred_supplier_id for r in shown})
    uoms = _names(db, master.Uom, {r.sales_uom_id for r in shown})
    images = images_for(db, company_id, {r.id for r in shown})
    items = []
    for kind, ident in order:
        kids = sorted(groups[(kind, ident)], key=lambda r: r.code)
        first = kids[0]
        family = families.get(ident) if kind == 'configurable' else None
        prices = [r.standard_selling_price for r in kids]
        warnings = []
        if not first.category_id: warnings.append('No category')
        if not any(p > 0 for p in prices): warnings.append('No selling price')
        if not first.hsn_sac: warnings.append('No HSN code')
        if not any(images.get(r.id) for r in kids): warnings.append('No image')
        image = next(((r.id, images[r.id][0]) for r in kids if images.get(r.id)), (None, None))
        options = family_web(family)['attributes'] if family else []
        items.append({
            'kind': kind, 'id': ident, 'code': family.code if family else first.code, 'name': family.name if family else first.name,
            'brand': first.brand, 'category': cats[first.category_id].name if first.category_id in cats else '',
            'subcategory': cats[first.subcategory_id].name if first.subcategory_id in cats else '', 'hsn_sac': first.hsn_sac, 'gst_rate': first.gst_rate,
            'uom': uoms[first.sales_uom_id].code if first.sales_uom_id in uoms else '', 'description': (family.description if family else first.description)[:300],
            'preferred_supplier': sups[first.preferred_supplier_id].name if first.preferred_supplier_id in sups else '',
            'options': [{'name': a['name'], 'values': a['values']} for a in options],
            'variants': [{'id': r.id, 'code': r.code, 'label': r.variant_description or r.name, 'price': r.standard_selling_price, 'cost': r.standard_cost} for r in kids],
            'price_from': min(prices) if prices else Decimal(0), 'price_to': max(prices) if prices else Decimal(0),
            'image_id': image[1], 'image_product_id': image[0], 'warnings': warnings, 'updated_at': max(r.updated_at for r in kids)})
    # Every listing is built before paging so any column can be sorted; blanks always go last.
    def value(item):
        return {'updated_at': item['updated_at'], 'name': item['name'].lower(), 'brand': item['brand'].lower(), 'category': f"{item['category']} {item['subcategory']}".lower(),
                'hsn': item['hsn_sac'], 'unit': item['uom'].lower(), 'price': item['price_from'], 'supplier': item['preferred_supplier'].lower(),
                'checks': len(item['warnings'])}[sort]
    filled, blank = [], []
    for i in items:
        (blank if value(i) in ('', None) else filled).append(i)
    filled.sort(key=lambda i: (value(i), i['name'].lower()), reverse=direction == 'desc')
    items = (filled + blank)[(page - 1) * PAGE:page * PAGE]
    counts = {s: len({(r.family_id if r.family_id in families else r.id) for r in db.scalars(select(P).where(P.company_id == company_id, P.catalogue_status == s, P.is_active.is_(True)))})
              for s in ('draft', 'blocked')}
    return c.encode({'items': items, 'total': total, 'page': page, 'page_size': PAGE, 'counts': counts})


def decide(db, user, request_id, data: Decision):
    company = user.company_id
    target = 'approved' if data.action == 'approve' else 'blocked'
    if data.action == 'reject' and not data.reason.strip():
        fail(422, 'reason_required', 'Give a reason so the person who listed the product knows what to fix.')
    done = 0
    with one_transaction(db):
        for pick in data.items:
            P = master.Product
            if pick.kind == 'configurable':
                rows = list(db.scalars(select(P).where(P.company_id == company, P.family_id == pick.id).with_for_update()))
            else:
                rows = list(db.scalars(select(P).where(P.company_id == company, P.id == pick.id).with_for_update()))
            rows = [r for r in rows if r.catalogue_status != target and r.catalogue_status in ('draft', 'blocked')]
            for r in rows:
                before = r.catalogue_status
                r.catalogue_status = target
                if target == 'approved' and data.publish and r.in_catalogue and r.sales_eligible and r.item_type == 'stock_goods':
                    r.publish_to_ecommerce = True
                if target == 'blocked':
                    r.publish_to_ecommerce = False
                r.version += 1
                masters.audit(db, user, request_id, f'products.catalogue_{data.action}d', 'products', r.id,
                              before={'catalogue_status': before}, after={'catalogue_status': target, 'reason': data.reason.strip()})
            done += 1 if rows else 0
    return {'action': data.action, 'listings': done}


@router.get('/commerce/admin/catalog/approvals')
def list_pending(status: Literal['draft', 'blocked'] = 'draft', q: str = Query(default='', max_length=100), page: int = Query(default=1, ge=1, le=10000),
                 sort: Literal[SORTS] = 'updated_at', direction: Literal['asc', 'desc'] = 'desc',  # type: ignore[valid-type]
                 user: User = Depends(view), db: Session = Depends(get_db)):
    return pending(db, user.company_id, status, q.strip(), page, sort, direction)


@router.post('/commerce/admin/catalog/approvals')
def approve_or_reject(data: Decision, request: Request, user: User = Depends(approve), db: Session = Depends(get_db)):
    return decide(db, user, request.state.request_id, data)
