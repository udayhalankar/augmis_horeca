"""Storefront merchandising over the canonical Product Master.

Products stay one master record shared with Sales, Procurement and WMS. This module adds the storefront layer:
URL keys, visibility, extra categories, related items, specifications, configurable products (a product family whose
variants each keep their own SKU), the public product page and the admin product editor. Master validations, audit and
approval guards still run through `app.masters.service.save`.
"""
import re
import uuid
from contextlib import contextmanager
from decimal import Decimal
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.models import User
from app.db.session import get_db
from app.masters import models as master, schemas as ms
from app.masters import service as masters
from app.masters.registry import BY_KEY
from app.masters.schemas import Input
from app.sales import common as c
from . import models as m

KEY = r'^[a-z0-9]+(?:-[a-z0-9]+)*$'
IMAGE_TYPES = ('image/png', 'image/jpeg', 'image/webp')
Visibility = Literal['catalog_search', 'catalog', 'search', 'none']
ATTRIBUTE_SETS = {
    'default': ('Default', []),
    'disposables': ('Disposables & packaging', ['Material', 'Capacity / size', 'Colour', 'Pack quantity', 'Compostable']),
    'equipment': ('Kitchen & bar equipment', ['Brand', 'Model', 'Power', 'Dimensions (W×D×H)', 'Weight', 'Warranty']),
    'furniture': ('Furniture & fixtures', ['Material', 'Finish', 'Dimensions (W×D×H)', 'Seating capacity', 'Warranty']),
    'textiles': ('Linen & uniforms', ['Fabric', 'Size', 'Colour', 'Care instructions']),
    'food': ('Food & beverage', ['Origin', 'Shelf life', 'Storage', 'Pack size', 'Veg / non-veg']),
    'cleaning': ('Cleaning & hygiene', ['Pack size', 'Fragrance', 'Dilution', 'Safety class']),
}


DocKind = Literal['spec_sheet', 'sds', 'manual', 'certificate', 'brochure', 'other']
DOC_TYPES = ('application/pdf', 'text/plain')


class Document(Input):
    attachment_id: uuid.UUID
    title: str = Field(min_length=1, max_length=120)
    kind: DocKind = 'spec_sheet'


class Spec(Input):
    label: str = Field(min_length=1, max_length=60)
    value: str = Field(default='', max_length=300)


class WebCommon(Input):
    url_key: str = Field(default='', max_length=120, description='Lower case words joined by hyphens. Blank generates one from the name.')
    visibility: Visibility = 'catalog_search'
    short_description: str = Field(default='', max_length=500)
    extra_category_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    related_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    attribute_set: Literal['default', 'disposables', 'equipment', 'furniture', 'textiles', 'food', 'cleaning'] = 'default'
    specs: list[Spec] = Field(default_factory=list, max_length=30)
    is_new: bool = False
    featured: bool = False
    meta_title: str = Field(default='', max_length=70)
    meta_description: str = Field(default='', max_length=160)
    documents: list[Document] = Field(default_factory=list, max_length=20)

    @model_validator(mode='after')
    def checks(self):
        if self.url_key and not re.match(KEY, self.url_key):
            raise ValueError('Use lower-case letters and numbers with hyphens between words for the URL key.')
        if len(set(self.extra_category_ids)) != len(self.extra_category_ids) or len(set(self.related_ids)) != len(self.related_ids):
            raise ValueError('List each category and related product once.')
        return self


class ProductWeb(WebCommon):
    options: dict[Annotated[str, Field(min_length=1, max_length=40)], Annotated[str, Field(min_length=1, max_length=60)]] = Field(default_factory=dict)


class Attribute(Input):
    name: str = Field(min_length=1, max_length=40)
    values: list[Annotated[str, Field(min_length=1, max_length=60)]] = Field(min_length=1, max_length=30)

    @model_validator(mode='after')
    def unique(self):
        if len({v.lower() for v in self.values}) != len(self.values): raise ValueError(f'List each {self.name} value once.')
        return self


Qty = Annotated[Decimal, Field(ge=0, le=999999, max_digits=12, decimal_places=4)]


class SetItem(Input):
    product_id: uuid.UUID
    default_qty: Qty = Decimal(1)
    qty_editable: bool = True
    is_default: bool = False


class BundleOption(Input):
    title: str = Field(min_length=1, max_length=80)
    input: Literal['radio', 'select', 'checkbox', 'multi'] = 'radio'
    required: bool = True
    items: list[SetItem] = Field(min_length=1, max_length=20)

    @model_validator(mode='after')
    def defaults(self):
        if len({i.product_id for i in self.items}) != len(self.items): raise ValueError(f'List each product once in “{self.title}”.')
        if self.input in ('radio', 'select') and sum(i.is_default for i in self.items) > 1: raise ValueError(f'“{self.title}” allows one choice, so mark at most one default.')
        return self


class FamilyWeb(WebCommon):
    configurable: bool = False
    kind: Literal['', 'configurable', 'grouped', 'bundle'] = ''
    attributes: list[Attribute] = Field(default_factory=list, max_length=3)
    category_id: uuid.UUID | None = None
    subcategory_id: uuid.UUID | None = None
    items: list[SetItem] = Field(default_factory=list, max_length=40, description='Grouped product members with suggested quantities.')
    bundle_options: list[BundleOption] = Field(default_factory=list, max_length=10)


class Variant(Input):
    id: uuid.UUID | None = None
    version: int | None = None
    code: str = Field(default='', max_length=60, pattern=r'^[A-Za-z0-9_.\-/]*$')
    options: dict[str, str] = Field(default_factory=dict)
    standard_selling_price: ms.Money = Decimal(0)
    standard_cost: ms.Money = Decimal(0)
    is_active: bool = True


class SimpleSave(Input):
    type: Literal['simple', 'virtual'] = 'simple'
    product: ms.ProductInput
    web: ProductWeb = Field(default_factory=ProductWeb)


class ConfigurableSave(Input):
    family_code: str = Field(default='', max_length=60, pattern=r'^[A-Za-z0-9_.\-/]*$')
    family_version: int | None = None
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default='', max_length=5000)
    template: ms.ProductInput = Field(description='Shared master fields copied to every variant (UOMs, category, tax, publishing).')
    web: FamilyWeb
    variants: list[Variant] = Field(min_length=1, max_length=200)

    @model_validator(mode='after')
    def combinations(self):
        names = [a.name for a in self.web.attributes]
        if not names: raise ValueError('Add at least one option such as Size or Colour.')
        if len({n.lower() for n in names}) != len(names): raise ValueError('Use each option name once.')
        seen = set()
        for variant in self.variants:
            if set(variant.options) != set(names): raise ValueError('Every variant needs a value for each option.')
            for attribute in self.web.attributes:
                if variant.options[attribute.name] not in attribute.values: raise ValueError(f'{variant.options[attribute.name]} is not a listed {attribute.name} value.')
            combo = tuple(variant.options[n] for n in names)
            if combo in seen: raise ValueError('Each option combination can only be one variant.')
            seen.add(combo)
        return self


class SetSave(Input):
    kind: Literal['grouped', 'bundle']
    family_code: str = Field(default='', max_length=60, pattern=r'^[A-Za-z0-9_.\-/]*$')
    family_version: int | None = None
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default='', max_length=5000)
    is_active: bool = True
    web: FamilyWeb

    @model_validator(mode='after')
    def members(self):
        if self.kind == 'grouped':
            if not self.web.items: raise ValueError('Add at least one product to the group.')
            if len({i.product_id for i in self.web.items}) != len(self.web.items): raise ValueError('List each product once in the group.')
        elif not self.web.bundle_options: raise ValueError('Add at least one bundle option.')
        return self


class CategoryQuick(Input):
    name: str = Field(min_length=1, max_length=200)
    parent_id: uuid.UUID | None = None


# ---------------------------------------------------------------- shared helpers

def slugify(text):
    return re.sub(r'-{2,}', '-', re.sub(r'[^a-z0-9]+', '-', text.lower())).strip('-')[:110] or 'item'


def product_web(row):
    try: return ProductWeb.model_validate(row.web or {}).model_dump(mode='json')
    except ValueError: return ProductWeb().model_dump(mode='json')


def family_web(row):
    try: return FamilyWeb.model_validate(row.web or {}).model_dump(mode='json')
    except ValueError: return FamilyWeb().model_dump(mode='json')


def url_key(row):
    return (row.web or {}).get('url_key') or row.code.lower()


def configurable_families(db, company_id):
    rows = db.scalars(select(master.ProductFamily).where(master.ProductFamily.company_id == company_id, master.ProductFamily.web['configurable'].astext == 'true'))
    return {row.id: row for row in rows}


def set_families(db, company_id):
    rows = db.scalars(select(master.ProductFamily).where(master.ProductFamily.company_id == company_id, master.ProductFamily.is_active, master.ProductFamily.web['kind'].astext.in_(['grouped', 'bundle'])))
    return list(rows)


def set_members(db, family, web=None):
    """Sellable members of a grouped product, or bundle options keeping only sellable choices. None when it cannot be bought."""
    web = web or family_web(family)
    def product(ident):
        row = db.get(master.Product, ident)
        return row if row and row.company_id == family.company_id and sellable(db, row) else None
    if web['kind'] == 'grouped':
        items = [(i, product(uuid.UUID(str(i['product_id'])))) for i in web['items']]
        items = [(i, r) for i, r in items if r]
        return {'items': items} if items else None
    options = []
    for o in web['bundle_options']:
        items = [(i, product(uuid.UUID(str(i['product_id'])))) for i in o['items']]
        items = [(i, r) for i, r in items if r]
        if o['required'] and not items: return None
        if items: options.append((o, items))
    return {'options': options} if options else None


def sellable(db, row):
    return bool(row.is_active and row.publish_to_ecommerce and row.in_catalogue and row.catalogue_status == 'approved' and row.sales_eligible
        and row.item_type == 'stock_goods' and db.get(master.Uom, row.sales_uom_id).is_active)


def visible(visibility, searching):
    return visibility == 'catalog_search' or (visibility == 'catalog' and not searching) or (visibility == 'search' and searching)


def images_for(db, company_id, product_ids):
    if not product_ids: return {}
    rows = db.execute(select(master.ProductAttachment.product_id, master.ProductAttachment.id).join(m.ProductMedia, m.ProductMedia.attachment_id == master.ProductAttachment.id).where(
        m.ProductMedia.company_id == company_id, m.ProductMedia.is_published, master.ProductAttachment.company_id == company_id,
        master.ProductAttachment.product_id.in_(list(product_ids)), master.ProductAttachment.is_active, master.ProductAttachment.content_type.in_(IMAGE_TYPES))
        .order_by(m.ProductMedia.sort_order, m.ProductMedia.created_at))
    out = {}
    for product_id, attachment_id in rows: out.setdefault(product_id, []).append(attachment_id)
    return out


def unique_key(db, company_id, wanted, own_product=None, own_family=None):
    """Keys are unique across products and configurable parents (and plain product codes) within the company."""
    def taken(key):
        product = db.scalar(select(master.Product.id).where(master.Product.company_id == company_id, or_(master.Product.web['url_key'].astext == key, func.lower(master.Product.code) == key)))
        family = db.scalar(select(master.ProductFamily.id).where(master.ProductFamily.company_id == company_id, master.ProductFamily.web['url_key'].astext == key))
        return (product and product != own_product) or (family and family != own_family)
    key, n = wanted, 2
    while taken(key): key, n = f'{wanted}-{n}', n + 1
    return key


@contextmanager
def one_transaction(db):
    """masters.save commits after each record; group several saves so a configurable product is all-or-nothing."""
    commit = db.commit
    db.commit = db.flush
    try:
        yield
    except Exception:
        db.commit = commit; db.rollback(); raise
    db.commit = commit
    db.commit()


# ---------------------------------------------------------------- public storefront

def _availability(db, row, supply):
    from .service import stock_availability
    return stock_availability(db, row, supply)


def card(db, store, row, supply, images):
    uom = db.get(master.Uom, row.sales_uom_id); web = product_web(row)
    return {'id': row.id, 'kind': 'simple', 'code': row.code, 'name': row.name, 'brand': row.brand or '', 'description': web['short_description'] or row.description,
        'category_id': row.category_id, 'subcategory_id': row.subcategory_id, 'uom_id': uom.id, 'uom_code': uom.code, 'quantity_decimal_places': uom.decimal_places,
        'images': [{'id': i, 'url': f'/public/stores/{store.slug}/images/{i}'} for i in images.get(row.id, [])],
        'availability': _availability(db, row, supply), 'url_key': url_key(row), 'is_new': web['is_new'], 'featured': web['featured'], 'options': web['options']}


def family_card(db, store, family, children, supply, images):
    web = family_web(family); first = children[0]
    pictured = next((r for r in children if images.get(r.id)), first)
    states = [_availability(db, r, supply) for r in children]
    best = next((a for a in states if a['status'] == 'in_stock'), next((a for a in states if a.get('can_order') is not False), states[0]))
    uom = db.get(master.Uom, first.sales_uom_id)
    summary = ' · '.join(f"{len(a['values'])} {a['name'].lower()}{'s' if len(a['values']) != 1 and not a['name'].endswith('s') else ''}" for a in web['attributes'])
    return {'id': family.id, 'kind': 'configurable', 'code': family.code, 'name': family.name, 'brand': next((r.brand for r in children if r.brand), ''), 'description': web['short_description'] or family.description,
        'category_id': first.category_id, 'subcategory_id': first.subcategory_id, 'uom_id': uom.id, 'uom_code': uom.code, 'quantity_decimal_places': uom.decimal_places,
        'images': [{'id': i, 'url': f'/public/stores/{store.slug}/images/{i}'} for i in images.get(pictured.id, [])],
        'availability': best, 'url_key': url_key(family), 'is_new': web['is_new'], 'featured': web['featured'], 'variant_count': len(children), 'options_summary': summary}


def set_card(db, store, family, members, supply, images):
    web = family_web(family)
    rows = [r for _, r in members['items']] if 'items' in members else [r for _, items in members['options'] for _, r in items]
    pictured = next((r for r in rows if images.get(r.id)), rows[0])
    states = [_availability(db, r, supply) for r in rows]
    if web['kind'] == 'grouped':
        best = states[0] if all(a['status'] == states[0]['status'] for a in states) else next((a for a in states if a['status'] == 'in_stock'), states[0])
        summary = f"Set of {len(rows)} item{'s' if len(rows) != 1 else ''}"
    else:
        best = next((a for a in states if a.get('can_order') is False), next((a for a in states if a['status'] != 'in_stock'), states[0]))
        summary = f"Build your own · {len(members['options'])} choice{'s' if len(members['options']) != 1 else ''}"
    uom = db.get(master.Uom, pictured.sales_uom_id)
    return {'id': family.id, 'kind': web['kind'], 'code': family.code, 'name': family.name, 'description': web['short_description'] or family.description,
        'category_id': web['category_id'], 'subcategory_id': web['subcategory_id'], 'uom_id': uom.id, 'uom_code': uom.code, 'quantity_decimal_places': uom.decimal_places,
        'images': [{'id': i, 'url': f'/public/stores/{store.slug}/images/{i}'} for i in images.get(pictured.id, [])],
        'availability': best, 'url_key': url_key(family), 'is_new': web['is_new'], 'featured': web['featured'], 'variant_count': len(rows), 'options_summary': summary}


def set_in_scope(web, ids):
    extra = {uuid.UUID(str(x)) for x in web.get('extra_category_ids', [])}
    own = {uuid.UUID(str(x)) for x in (web.get('category_id'), web.get('subcategory_id')) if x}
    return bool((own | extra) & ids)


def category_scope(db, company_id, category):
    ids = set(category) if isinstance(category, (list, tuple, set)) else {category}
    rows = list(db.scalars(select(master.ProductCategory).where(master.ProductCategory.company_id == company_id, master.ProductCategory.is_active)))
    seen = set()
    while ids - seen:
        parent = (ids - seen).pop(); seen.add(parent); ids.update(r.id for r in rows if r.parent_id == parent)
    return ids


def in_scope(row, ids):
    extra = {uuid.UUID(str(x)) for x in (row.web or {}).get('extra_category_ids', [])}
    return row.category_id in ids or row.subcategory_id in ids or bool(extra & ids)


def entries(db, store, q='', category=None, sort='name', everything=False):
    """Ordered storefront entries after eligibility, stock policy, visibility and configurable grouping."""
    from .fulfilment import availability, Supply
    supply = Supply(db, store.company_id)
    statement = select(master.Product).where(master.Product.company_id == store.company_id, master.Product.is_active, master.Product.publish_to_ecommerce,
        master.Product.in_catalogue, master.Product.catalogue_status == 'approved', master.Product.sales_eligible, master.Product.item_type == 'stock_goods')
    if q:
        families = select(master.ProductFamily.id).where(master.ProductFamily.company_id == store.company_id, master.ProductFamily.name.icontains(q, autoescape=True))
        statement = statement.where(or_(master.Product.name.icontains(q, autoescape=True), master.Product.code.icontains(q, autoescape=True),
            master.Product.description.icontains(q, autoescape=True), master.Product.family_id.in_(families)))
    order = {'code': (master.Product.code, master.Product.id), 'newest': (master.Product.created_at.desc(), master.Product.id)}.get(sort, (master.Product.name, master.Product.id))
    rows = [r for r in db.scalars(statement.order_by(*order)) if db.get(master.Uom, r.sales_uom_id).is_active]
    rows = [r for r in rows if (lambda a: a['policy'] != 'hide' or a['status'] == 'in_stock')(availability(db, r, public=True, supply=supply))]
    if category: scope = category_scope(db, store.company_id, category); rows = [r for r in rows if in_scope(r, scope)]
    families = configurable_families(db, store.company_id)
    grouped, out, seen = {}, [], set()
    for r in rows:
        if r.family_id in families: grouped.setdefault(r.family_id, []).append(r)
    searching = bool(q)
    def shows(v, searching):  # everything = every item that has its own page, for wishlists and reviews
        return v != 'none' if everything else visible(v, searching)
    for r in rows:
        if r.family_id in families:
            if r.family_id in seen: continue
            seen.add(r.family_id); family = families[r.family_id]
            if shows(family_web(family)['visibility'], searching): out.append(('family', family, grouped[r.family_id]))
        elif shows(product_web(r)['visibility'], searching):
            out.append(('product', r, None))
    scope = category_scope(db, store.company_id, category) if category else None
    sets = []
    for family in set_families(db, store.company_id):
        web = family_web(family)
        if not shows(web['visibility'], searching): continue
        if q and q.lower() not in family.name.lower() and q.lower() not in family.code.lower() and q.lower() not in family.description.lower(): continue
        if scope is not None and not set_in_scope(web, scope): continue
        members = set_members(db, family, web)
        if members: sets.append(('set', family, members))
    if sets:
        def key(entry):
            item = entry[1]
            return (item.code if sort == 'code' else -item.created_at.timestamp() if sort == 'newest' else item.name.lower(), str(item.id))
        out = sorted(out + sets, key=key)
    return out, supply


def _rows_of(kind, item, extra):
    if kind == 'product': return [item]
    if kind == 'family': return extra
    return [r for _, r in extra['items']] if 'items' in extra else [r for _, items in extra['options'] for _, r in items]


def render(db, store, chosen, supply):
    ids = {r.id for kind, item, extra in chosen for r in _rows_of(kind, item, extra)}
    images = images_for(db, store.company_id, ids)
    from .engagement import ratings
    out = [card(db, store, item, supply, images) if kind == 'product' else family_card(db, store, item, extra, supply, images) if kind == 'family' else set_card(db, store, item, extra, supply, images)
        for kind, item, extra in chosen]
    scores = ratings(db, store.company_id, [o['id'] for o in out])
    for o in out: o['rating'] = scores.get(o['id'])
    return out


DESCRIBED = {'size': 'Size', 'material': 'Material', 'colour': 'Colour', 'color': 'Colour', 'finish': 'Finish', 'brand': 'Brand', 'capacity': 'Capacity', 'specification': 'Pack size'}
DESCRIBED_RE = re.compile(r'(?:^|[.;]\s+)(Size|Material|Colou?r|Finish|Brand|Capacity|Specification)\s*:\s*([^.;\n]{1,40})(?=[.;\n]|$)', re.I)


def described(text):
    """'Size: 8 inch. Material: Areca leaf.' in a description -> {'Size': '8 inch', 'Material': 'Areca leaf'} (a short list of known labels only)."""
    return {DESCRIBED[m.group(1).lower()]: m.group(2).strip() for m in DESCRIBED_RE.finditer(text or '')}


KIND_LABELS = {'simple': 'Single products', 'configurable': 'With options (size, colour…)', 'grouped': 'Product groups', 'bundle': 'Kits & bundles'}
AVAILABILITY_LABELS = {'in_stock': 'In stock', 'backorder': 'Available to backorder'}


def entry_facts(db, store, found, supply):
    """What each storefront entry can be filtered by: availability, type, flags, rating and attribute values
    (product specifications such as Brand or Material, plus configurable options such as Size or Colour)."""
    from .engagement import ratings
    scores = ratings(db, store.company_id, [e[1].id for e in found])
    facts = []
    for kind, item, extra in found:
        rows = _rows_of(kind, item, extra)
        states = [_availability(db, r, supply) for r in rows]
        status = 'in_stock' if any(a['status'] == 'in_stock' for a in states) else 'backorder' if any(a.get('can_order') is not False for a in states) else 'unavailable'
        web = product_web(item) if kind == 'product' else family_web(item)
        attrs = {}
        for spec in web.get('specs') or []:
            label, value = str(spec.get('label') or '').strip(), str(spec.get('value') or '').strip()
            if label and value and len(value) <= 60: attrs.setdefault(label[:40], set()).add(value)
        for r in rows:
            if (r.brand or '').strip(): attrs.setdefault('Brand', set()).add(r.brand.strip()[:60])
            for k, v in described(r.description).items():
                if k not in attrs or kind != 'product': attrs.setdefault(k, set()).add(v)
            for k, v in (product_web(r).get('options') or {}).items():
                if str(k).strip() and str(v).strip(): attrs.setdefault(str(k).strip()[:40], set()).add(str(v).strip()[:60])
        facts.append({'kind': 'configurable' if kind == 'family' else web.get('kind', 'grouped') if kind == 'set' else 'simple', 'availability': status,
                      'is_new': bool(web.get('is_new')), 'featured': bool(web.get('featured')), 'rating': (scores.get(item.id) or {}).get('average', 0), 'attrs': attrs})
    return facts


def _passes(f, filters, skip=None):
    if skip != 'availability' and filters.get('availability') and f['availability'] not in filters['availability']: return False
    if skip != 'kind' and filters.get('kind') and f['kind'] not in filters['kind']: return False
    if skip != 'flags' and filters.get('flags') and not all(f[flag] for flag in filters['flags']): return False
    if skip != 'rating' and filters.get('rating') and f['rating'] < filters['rating']: return False
    for label, values in (filters.get('attrs') or {}).items():
        if skip != 'attr:' + label and not (f['attrs'].get(label, set()) & values): return False
    return True


def facets_for(facts, filters):
    """Counts per value, each counted with every *other* active filter applied (so choices within a group stay visible)."""
    def count(skip, key):
        out = {}
        for f in facts:
            if not _passes(f, filters, skip): continue
            for value in key(f): out[value] = out.get(value, 0) + 1
        return out
    availability = count('availability', lambda f: [f['availability']] if f['availability'] in AVAILABILITY_LABELS else [])
    kinds = count('kind', lambda f: [f['kind']])
    flags = count('flags', lambda f: [k for k in ('is_new', 'featured') if f[k]])
    rating = count('rating', lambda f: [str(n) for n in (4, 3) if f['rating'] >= n])
    labels = sorted({label for f in facts for label in f['attrs']}, key=lambda l: (-sum(1 for f in facts if l in f['attrs']), l.lower()))[:12]
    attributes = []
    for label in labels:
        values = count('attr:' + label, lambda f, label=label: sorted(f['attrs'].get(label, set())))
        if values: attributes.append({'label': label, 'values': [{'value': v, 'count': n} for v, n in sorted(values.items(), key=lambda kv: (-kv[1], kv[0].lower()))[:40]]})
    return {'availability': [{'value': k, 'label': AVAILABILITY_LABELS[k], 'count': availability.get(k, 0)} for k in AVAILABILITY_LABELS if availability.get(k)],
            'kind': [{'value': k, 'label': KIND_LABELS.get(k, k), 'count': n} for k, n in sorted(kinds.items(), key=lambda kv: list(KIND_LABELS).index(kv[0]) if kv[0] in KIND_LABELS else 9)],
            'flags': [{'value': k, 'label': 'New arrivals' if k == 'is_new' else 'Featured', 'count': flags[k]} for k in ('is_new', 'featured') if flags.get(k)],
            'rating': [{'value': k, 'label': f'{k}★ & up', 'count': rating[k]} for k in ('4', '3') if rating.get(k)],
            'attributes': attributes}


def parse_filters(availability=(), kind=(), flags=(), rating=None, attr=()):
    attrs = {}
    for raw in attr:
        label, _, value = raw.partition(':')
        if label.strip() and value.strip(): attrs.setdefault(label.strip(), set()).add(value.strip())
    return {'availability': set(availability), 'kind': set(kind), 'flags': [f for f in flags if f in ('is_new', 'featured')], 'rating': rating or 0, 'attrs': attrs}


def catalogue(db, store, q='', category=None, page=1, filters=None):
    from .schemas import store_config
    shelf = store_config(store.config)['catalogue']; size = shelf['page_size']
    found, supply = entries(db, store, q, category, shelf['sort'])
    filters = filters or parse_filters()
    facts = entry_facts(db, store, found, supply)
    chosen = [e for e, f in zip(found, facts) if _passes(f, filters)]
    return c.encode({'items': render(db, store, chosen[(page - 1) * size:page * size], supply), 'total': len(chosen), 'page': page, 'page_size': size,
                     'facets': facets_for(facts, filters)})


def _breadcrumb(db, company_id, category_id):
    trail, ident, guard = [], category_id, 0
    while ident and guard < 10:
        row = db.get(master.ProductCategory, ident)
        if not row or row.company_id != company_id: break
        trail.insert(0, {'id': row.id, 'name': row.name}); ident = row.parent_id; guard += 1
    return trail


def _specs(db, row, web):
    uom = db.get(master.Uom, row.sales_uom_id)
    return [{'label': 'SKU', 'value': row.code}, {'label': 'Sold per', 'value': uom.name or uom.code}, *[s for s in web['specs'] if s['value']]]


def documents_out(db, store, web, allowed_products):
    out = []
    for d in web.get('documents', []):
        f = db.get(master.ProductAttachment, uuid.UUID(str(d['attachment_id'])))
        if not f or f.company_id != store.company_id or not f.is_active or f.content_type not in DOC_TYPES or f.product_id not in allowed_products: continue
        out.append({'id': f.id, 'title': d['title'], 'kind': d['kind'], 'filename': f.filename, 'size_bytes': f.size_bytes, 'content_type': f.content_type,
            'url': f'/public/stores/{store.slug}/documents/{f.id}'})
    return out


def set_page(db, store, family):
    web = family_web(family); members = set_members(db, family, web)
    if not members: fail(404, 'product_unavailable', 'This product is not available in the storefront.')
    from .fulfilment import Supply
    supply = Supply(db, store.company_id)
    rows = _rows_of('set', family, members)
    images = images_for(db, store.company_id, [r.id for r in rows])
    out = set_card(db, store, family, members, supply, images)
    gallery = [im for r in rows for im in images.get(r.id, [])[:1]]
    out['images'] = [{'id': i, 'url': f'/public/stores/{store.slug}/images/{i}'} for i in gallery]
    def member(i, r): return {**card(db, store, r, supply, images), 'default_qty': str(i['default_qty']), 'qty_editable': i['qty_editable'], 'is_default': i['is_default']}
    detail = {'items': [member(i, r) for i, r in members['items']]} if 'items' in members else         {'options': [{'title': o['title'], 'input': o['input'], 'required': o['required'], 'items': [member(i, r) for i, r in items]} for o, items in members['options']]}
    return c.encode({**out, **detail, 'description': family.description, 'short_description': web['short_description'], 'specs': [{'label': 'Type', 'value': out['options_summary']}, *[s for s in web['specs'] if s['value']]],
        'breadcrumb': _breadcrumb(db, store.company_id, web['subcategory_id'] or web['category_id']), 'meta_title': web['meta_title'] or family.name,
        'meta_description': web['meta_description'] or web['short_description'] or family.description[:160], 'documents': documents_out(db, store, web, {r.id for r in rows}),
        'related': related(db, store, None, family.id, web['related_ids'], web['subcategory_id'] or web['category_id'], supply)})


def product_page(db, store, key):
    """Public product page by URL key (or SKU). A configurable child resolves to its parent with that variant chosen."""
    company = store.company_id; key = key.lower()
    families = configurable_families(db, company)
    family = db.scalar(select(master.ProductFamily).where(master.ProductFamily.company_id == company, master.ProductFamily.web['url_key'].astext == key))
    if not family:
        family = db.scalar(select(master.ProductFamily).where(master.ProductFamily.company_id == company, func.lower(master.ProductFamily.code) == key, master.ProductFamily.web['kind'].astext.in_(['grouped', 'bundle'])))
    if family and family.is_active and family_web(family)['kind'] in ('grouped', 'bundle'):
        if family_web(family)['visibility'] == 'none': fail(404, 'product_unavailable', 'This product is not available in the storefront.')
        return set_page(db, store, family)
    if family and family.id not in families: family = None
    chosen = None
    if not family:
        row = db.scalar(select(master.Product).where(master.Product.company_id == company, or_(master.Product.web['url_key'].astext == key, func.lower(master.Product.code) == key)))
        if not row:
            family = next((f for f in families.values() if f.code.lower() == key), None)
        elif row.family_id in families:
            family, chosen = families[row.family_id], row.id
        else:
            if not sellable(db, row) or product_web(row)['visibility'] == 'none': fail(404, 'product_unavailable', 'This product is not available in the storefront.')
            from .fulfilment import Supply
            supply = Supply(db, company); images = images_for(db, company, [row.id]); web = product_web(row)
            out = card(db, store, row, supply, images)
            return c.encode({**out, 'description': row.description, 'short_description': web['short_description'], 'specs': _specs(db, row, web),
                'breadcrumb': _breadcrumb(db, company, row.subcategory_id or row.category_id), 'meta_title': web['meta_title'] or row.name,
                'meta_description': web['meta_description'] or web['short_description'] or row.description[:160], 'documents': documents_out(db, store, web, {row.id}),
                'related': related(db, store, row.id, None, web['related_ids'], row.subcategory_id or row.category_id, supply)})
    if not family: fail(404, 'product_unavailable', 'This product is not available in the storefront.')
    from .fulfilment import Supply
    supply = Supply(db, company)
    kids = [r for r in db.scalars(select(master.Product).where(master.Product.company_id == company, master.Product.family_id == family.id).order_by(master.Product.code)) if sellable(db, r)]
    if not kids: fail(404, 'product_unavailable', 'This product is not available in the storefront.')
    images = images_for(db, company, [r.id for r in kids]); web = family_web(family)
    out = family_card(db, store, family, kids, supply, images)
    variants = []
    for r in kids:
        uom = db.get(master.Uom, r.sales_uom_id)
        variants.append({'id': r.id, 'code': r.code, 'name': r.name, 'options': product_web(r)['options'], 'uom_id': uom.id, 'uom_code': uom.code,
            'quantity_decimal_places': uom.decimal_places, 'availability': _availability(db, r, supply),
            'images': [{'id': i, 'url': f'/public/stores/{store.slug}/images/{i}'} for i in images.get(r.id, [])], 'url_key': url_key(r)})
    first = kids[0]
    return c.encode({**out, 'description': family.description, 'short_description': web['short_description'], 'attributes': web['attributes'], 'variants': variants,
        'selected_id': chosen or next((v['id'] for v in variants if v['availability']['status'] == 'in_stock'), variants[0]['id']),
        'specs': [{'label': 'Options', 'value': out['options_summary']}, *[s for s in web['specs'] if s['value']]],
        'breadcrumb': _breadcrumb(db, company, first.subcategory_id or first.category_id), 'meta_title': web['meta_title'] or family.name,
        'meta_description': web['meta_description'] or web['short_description'] or family.description[:160], 'documents': documents_out(db, store, web, {r.id for r in kids}),
        'related': related(db, store, None, family.id, web['related_ids'], first.subcategory_id or first.category_id, supply)})


def related(db, store, own_product, own_family, picked, category_id, supply, limit=8):
    """Hand-picked related items first, then other items from the same category."""
    found, _ = entries(db, store)
    def ident(entry): return entry[1].id
    chosen = [e for p in picked for e in found if ident(e) == uuid.UUID(str(p))]
    if category_id:
        scope = category_scope(db, store.company_id, category_id)
        for e in found:
            if len(chosen) >= limit: break
            match = set_in_scope(family_web(e[1]), scope) if e[0] == 'set' else any(in_scope(r, scope) for r in _rows_of(*e))
            if e not in chosen and match: chosen.append(e)
    chosen = [e for e in chosen if ident(e) not in (own_product, own_family)][:limit]
    return render(db, store, chosen, supply)


# ---------------------------------------------------------------- administration

def stock_totals(db, company_id, product_ids):
    from app.wms.models import Balance
    if not product_ids: return {}
    rows = db.execute(select(Balance.product_id, func.sum(Balance.quantity), func.sum(Balance.reserved)).where(Balance.company_id == company_id, Balance.product_id.in_(list(product_ids)),
        Balance.bucket == 'available').group_by(Balance.product_id))
    return {p: {'available': float(q - r), 'on_hand': float(q)} for p, q, r in rows}


def readiness(db, row, image_count, family=None, uoms=None):
    """Why a product is or is not live in the storefront. Blocking issues hide it; advice does not.
    `uoms` (id -> is_active) saves a lookup per row when many products are checked at once."""
    issues = []
    def add(code, label, blocking=True): issues.append({'code': code, 'label': label, 'blocking': blocking})
    if not row.is_active: add('inactive', 'Product is inactive')
    if row.item_type != 'stock_goods': add('not_stock', 'Only stock goods can be sold in the storefront')
    if not row.in_catalogue: add('not_in_catalogue', 'Not in catalogue')
    if row.catalogue_status != 'approved': add('not_approved', f'Catalogue status is {row.catalogue_status}')
    if not row.sales_eligible: add('not_sellable', 'Not sales eligible')
    uom_active = uoms[row.sales_uom_id] if uoms is not None and row.sales_uom_id in uoms else db.get(master.Uom, row.sales_uom_id).is_active
    if not uom_active: add('uom_inactive', 'Sales UOM is inactive')
    if not row.publish_to_ecommerce: add('unpublished', 'Not published to the storefront')
    web = product_web(row)
    if web['visibility'] == 'none' and not family: add('hidden', 'Visibility is “Not visible individually”')
    if not row.category_id: add('no_category', 'No category', False)
    if not image_count: add('no_image', 'No published image', False)
    if not row.standard_selling_price: add('no_price', 'No standard selling price', False)
    return issues


def _row(db, kind, item, kids, images, stock, uoms=None, categories=None):
    rows = [item] if kind == 'product' else kids
    issues = readiness(db, rows[0], len(images.get(rows[0].id, [])), item if kind == 'family' else None, uoms) if rows else [{'code': 'no_variants', 'label': 'No variants', 'blocking': True}]
    live = kind == 'family' and any(not [i for i in readiness(db, r, 1, item, uoms) if i['blocking']] for r in kids) or (kind == 'product' and not [i for i in issues if i['blocking']])
    first = rows[0] if rows else None
    image = next((images[r.id][0] for r in rows if images.get(r.id)), None)
    if first and first.category_id and categories is not None and first.category_id in categories:
        category = categories[first.category_id]
    else:
        category = db.get(master.ProductCategory, first.category_id) if first and first.category_id else None
    web = product_web(item) if kind == 'product' else family_web(item)
    prices = [r.standard_selling_price for r in rows]
    return {'kind': 'configurable' if kind == 'family' else ('virtual' if item.item_type == 'service' else 'simple'), 'id': item.id, 'code': item.code, 'name': item.name,
        'brand': next((r.brand for r in rows if r.brand), ''),
        'image_id': image, 'image_product_id': next((r.id for r in rows if images.get(r.id)), None), 'category': category.name if category else '',
        'price_from': min(prices) if prices else None, 'price_to': max(prices) if prices else None, 'variant_count': len(kids) if kind == 'family' else None,
        'stock': sum(stock.get(r.id, {}).get('available', 0) for r in rows), 'visibility': web['visibility'], 'url_key': url_key(item),
        'is_active': any(r.is_active for r in rows), 'live': live, 'approved': bool(rows) and all(r.catalogue_status == 'approved' for r in rows if r.is_active), 'issues': issues if kind == 'product' else [i for i in issues if i['code'] in ('unpublished', 'not_approved', 'no_category', 'no_image')],
        'updated_at': item.updated_at}


def _set_row(db, family, images):
    web = family_web(family)
    ids = [uuid.UUID(str(i['product_id'])) for i in web['items']] + [uuid.UUID(str(i['product_id'])) for o in web['bundle_options'] for i in o['items']]
    rows = [r for r in (db.get(master.Product, i) for i in ids) if r]
    members = set_members(db, family, web)
    issues = []
    if not members: issues.append({'code': 'no_members', 'label': 'No member can be sold' if web['kind'] == 'grouped' else 'A required option has no sellable product', 'blocking': True})
    if web['visibility'] == 'none': issues.append({'code': 'hidden', 'label': 'Visibility is “Not visible individually”', 'blocking': True})
    if not web['category_id']: issues.append({'code': 'no_category', 'label': 'No category', 'blocking': False})
    image = next(((r.id, images[r.id][0]) for r in rows if images.get(r.id)), (None, None))
    category = db.get(master.ProductCategory, uuid.UUID(str(web['category_id']))) if web['category_id'] else None
    return {'kind': web['kind'], 'id': family.id, 'code': family.code, 'name': family.name, 'image_id': image[1], 'image_product_id': image[0], 'category': category.name if category else '',
        'price_from': None, 'price_to': None, 'variant_count': len(rows), 'stock': 0, 'visibility': web['visibility'], 'url_key': url_key(family), 'is_active': family.is_active,
        'live': family.is_active and not [i for i in issues if i['blocking']], 'approved': False, 'issues': issues, 'updated_at': family.updated_at}


def admin_list(db, user, q='', state='all', kind='all', page=1):
    company = user.company_id
    families = configurable_families(db, company)
    statement = select(master.Product).where(master.Product.company_id == company)
    if q:
        family_ids = select(master.ProductFamily.id).where(master.ProductFamily.company_id == company, or_(master.ProductFamily.name.icontains(q, autoescape=True), master.ProductFamily.code.icontains(q, autoescape=True)))
        statement = statement.where(or_(master.Product.name.icontains(q, autoescape=True), master.Product.code.icontains(q, autoescape=True), master.Product.family_id.in_(family_ids)))
    rows = list(db.scalars(statement.order_by(master.Product.updated_at.desc(), master.Product.id)))
    entries_, seen, grouped = [], set(), {}
    for r in rows:
        if r.family_id in families: grouped.setdefault(r.family_id, []).append(r)
    for r in rows:
        if r.family_id in families:
            if r.family_id not in seen: seen.add(r.family_id); entries_.append(('family', families[r.family_id], grouped[r.family_id]))
        else: entries_.append(('product', r, None))
    sets = [f for f in db.scalars(select(master.ProductFamily).where(master.ProductFamily.company_id == company, master.ProductFamily.web['kind'].astext.in_(['grouped', 'bundle'])))
        if not q or q.lower() in f.name.lower() or q.lower() in f.code.lower()]
    ids = {r.id for r in rows}
    images = images_for(db, company, ids); stock = stock_totals(db, company, ids)
    uoms = dict(db.execute(select(master.Uom.id, master.Uom.is_active)).all())
    categories = {x.id: x for x in db.scalars(select(master.ProductCategory).where(master.ProductCategory.company_id == company))}
    items = [_row(db, k, i, kids, images, stock, uoms, categories) for k, i, kids in entries_] + [_set_row(db, f, images) for f in sets]
    items.sort(key=lambda r: r['updated_at'], reverse=True)
    if kind != 'all': items = [i for i in items if i['kind'] == kind]
    if state == 'live': items = [i for i in items if i['live']]
    elif state == 'not_live': items = [i for i in items if not i['live'] and i['is_active']]
    elif state == 'approved_not_live': items = [i for i in items if i['approved'] and not i['live'] and i['is_active']]
    elif state == 'attention': items = [i for i in items if i['issues']]
    counts = {'all': len(entries_)}
    size = 25
    return c.encode({'items': items[(page - 1) * size:page * size], 'total': len(items), 'page': page, 'page_size': size, 'counts': counts})


def _images(db, company_id, product_id):
    files = db.scalars(select(master.ProductAttachment).where(master.ProductAttachment.company_id == company_id, master.ProductAttachment.product_id == product_id,
        master.ProductAttachment.is_active, master.ProductAttachment.content_type.in_(IMAGE_TYPES)).order_by(master.ProductAttachment.created_at))
    out = []
    for f in files:
        media = db.scalar(select(m.ProductMedia).where(m.ProductMedia.company_id == company_id, m.ProductMedia.attachment_id == f.id))
        out.append({'attachment_id': f.id, 'product_id': product_id, 'filename': f.filename, 'is_published': bool(media and media.is_published),
            'version': media.version if media else None, 'sort_order': media.sort_order if media else 0})
    return sorted(out, key=lambda r: (not r['is_published'], r['sort_order']))


def _files(db, company_id, product_id):
    rows = db.scalars(select(master.ProductAttachment).where(master.ProductAttachment.company_id == company_id, master.ProductAttachment.product_id == product_id,
        master.ProductAttachment.is_active, master.ProductAttachment.content_type.in_(DOC_TYPES)).order_by(master.ProductAttachment.created_at))
    return [{'attachment_id': r.id, 'filename': r.filename, 'size_bytes': r.size_bytes, 'content_type': r.content_type} for r in rows]


def admin_product(db, user, ident):
    row = masters.company_record(db, master.Product, ident, user.company_id)
    families = configurable_families(db, user.company_id)
    if row.family_id in families: return {'redirect': f'configurable/{row.family_id}'}
    images = _images(db, user.company_id, row.id)
    return c.encode({'kind': 'virtual' if row.item_type == 'service' else 'simple', 'product': masters.output(BY_KEY['products'], row, user), 'web': product_web(row),
        'images': images, 'files': [{**f, 'product_id': row.id} for f in _files(db, user.company_id, row.id)], 'stock': stock_totals(db, user.company_id, [row.id]).get(row.id, {'available': 0, 'on_hand': 0}),
        'issues': readiness(db, row, len([i for i in images if i['is_published']])), 'url_key': url_key(row)})


def admin_configurable(db, user, ident):
    family = masters.company_record(db, master.ProductFamily, ident, user.company_id)
    if family_web(family)['kind'] in ('grouped', 'bundle'): return {'redirect': f'set/{family.id}'}
    kids = list(db.scalars(select(master.Product).where(master.Product.company_id == user.company_id, master.Product.family_id == family.id).order_by(master.Product.code)))
    stock = stock_totals(db, user.company_id, [k.id for k in kids])
    variants = []
    for k in kids:
        images = _images(db, user.company_id, k.id)
        variants.append({'id': k.id, 'code': k.code, 'name': k.name, 'version': k.version, 'options': product_web(k)['options'], 'standard_selling_price': k.standard_selling_price,
            'standard_cost': k.standard_cost, 'is_active': k.is_active, 'images': images, 'stock': stock.get(k.id, {'available': 0, 'on_hand': 0}),
            'issues': readiness(db, k, len([i for i in images if i['is_published']]), family)})
    template = masters.output(BY_KEY['products'], kids[0], user)['values'] if kids else None
    files = [{**f, 'product_id': k.id} for k in kids for f in _files(db, user.company_id, k.id)]
    return c.encode({'kind': 'configurable', 'files': files, 'family': {'id': family.id, 'code': family.code, 'name': family.name, 'description': family.description, 'version': family.version},
        'web': family_web(family), 'template': template, 'variants': variants, 'url_key': url_key(family)})


def _check_docs(db, company_id, web, allowed):
    for d in web.documents:
        f = db.get(master.ProductAttachment, d.attachment_id)
        if not f or f.company_id != company_id or not f.is_active: fail(404, 'document_not_found', 'A selected document no longer exists. Reload the product.')
        if f.content_type not in DOC_TYPES: fail(422, 'document_type', f'{f.filename}: publish PDF or text documents here; images go in the Images section.')
        if f.product_id not in allowed: fail(422, 'document_scope', f'{f.filename} belongs to another product.')


def admin_set(db, user, ident):
    family = masters.company_record(db, master.ProductFamily, ident, user.company_id)
    web = family_web(family)
    if web['kind'] not in ('grouped', 'bundle'): fail(404, 'not_a_set', 'This is not a grouped or bundle product.')
    ids = {uuid.UUID(str(i['product_id'])) for i in web['items']} | {uuid.UUID(str(i['product_id'])) for o in web['bundle_options'] for i in o['items']}
    products = {}
    for ident_ in ids:
        r = db.get(master.Product, ident_)
        if r and r.company_id == user.company_id:
            products[str(r.id)] = {'id': r.id, 'code': r.code, 'name': r.name, 'price': r.standard_selling_price, 'sellable': sellable(db, r), 'uom': db.get(master.Uom, r.sales_uom_id).code}
    docs = [{**f, 'product_id': pid} for pid in ids for f in _files(db, user.company_id, pid)]
    return c.encode({'kind': web['kind'], 'family': {'id': family.id, 'code': family.code, 'name': family.name, 'description': family.description, 'version': family.version, 'is_active': family.is_active},
        'web': web, 'products': products, 'files': docs, 'url_key': url_key(family), 'issues': _set_row(db, family, {})['issues']})


def save_set(db, user, request_id, data: SetSave, ident=None):
    company = user.company_id
    _check_refs(db, company, data.web)
    members = [i.product_id for i in data.web.items] if data.kind == 'grouped' else [i.product_id for o in data.web.bundle_options for i in o.items]
    for pid in members: masters.company_record(db, master.Product, pid, company)
    for cid in (data.web.category_id, data.web.subcategory_id):
        if cid: masters.company_record(db, master.ProductCategory, cid, company)
    _check_docs(db, company, data.web, set(members))
    with one_transaction(db):
        current = masters.company_record(db, master.ProductFamily, ident, company) if ident else None
        if current and family_web(current)['kind'] != data.kind: fail(409, 'set_kind_fixed', 'A product’s type cannot be changed after creation.')
        saved = masters.save(db, BY_KEY['product-families'], ms.MasterInput(code=data.family_code, name=data.name, description=data.description, is_active=data.is_active,
            version=data.family_version if ident else None), user, request_id, ident)
        family = db.get(master.ProductFamily, uuid.UUID(str(saved['id'])))
        web = data.web.model_dump(mode='json'); web.update(kind=data.kind, configurable=False, attributes=[])
        if data.kind == 'grouped': web['bundle_options'] = []
        else: web['items'] = []
        web['url_key'] = unique_key(db, company, data.web.url_key or slugify(family.name), own_family=family.id)
        family.web = web
        masters.audit(db, user, request_id, 'product-families.storefront_updated', 'product-families', family.id, after={'web': web})
    return admin_set(db, user, family.id)


def _check_refs(db, company_id, web):
    for ident in web.extra_category_ids: masters.company_record(db, master.ProductCategory, ident, company_id)
    for ident in web.related_ids: masters.company_record(db, master.Product, ident, company_id) if db.get(master.Product, ident) else masters.company_record(db, master.ProductFamily, ident, company_id)


def save_simple(db, user, request_id, data: SimpleSave, ident=None):
    product = data.product
    if data.type == 'virtual':
        product = product.model_copy(update={'item_type': 'service', 'publish_to_ecommerce': False, 'auto_replenish': False})
    elif product.item_type == 'service':
        product = product.model_copy(update={'item_type': 'stock_goods'})
    product = ms.ProductInput.model_validate(product.model_dump())
    _check_refs(db, user.company_id, data.web)
    with one_transaction(db):
        saved = masters.save(db, BY_KEY['products'], product, user, request_id, ident)
        row = db.get(master.Product, uuid.UUID(str(saved['id'])))
        _check_docs(db, user.company_id, data.web, {row.id})
        web = data.web.model_dump(mode='json')
        web['url_key'] = unique_key(db, user.company_id, data.web.url_key or slugify(row.name), own_product=row.id)
        web['options'] = product_web(row)['options'] if row.family_id else web['options']
        row.web = web
        masters.audit(db, user, request_id, 'products.storefront_updated', 'products', row.id, after={'web': web})
    return admin_product(db, user, row.id)


def save_configurable(db, user, request_id, data: ConfigurableSave, ident=None):
    company = user.company_id
    _check_refs(db, company, data.web)
    names = [a.name for a in data.web.attributes]
    with one_transaction(db):
        family_input = ms.MasterInput(code=data.family_code, name=data.name, description=data.description, version=data.family_version if ident else None)
        saved = masters.save(db, BY_KEY['product-families'], family_input, user, request_id, ident)
        family = db.get(master.ProductFamily, uuid.UUID(str(saved['id'])))
        web = data.web.model_dump(mode='json'); web['configurable'] = True
        web['url_key'] = unique_key(db, company, data.web.url_key or slugify(family.name), own_family=family.id)
        family.web = web
        existing = {k.id: k for k in db.scalars(select(master.Product).where(master.Product.company_id == company, master.Product.family_id == family.id))}
        base = data.template.model_dump()
        for variant in data.variants:
            label = ' / '.join(variant.options[n] for n in names)
            if variant.id and variant.id not in existing: fail(404, 'variant_not_found', 'Reload the product; a variant was removed.')
            current = existing.get(variant.id) if variant.id else None
            code = current.code if current else (variant.code or f"{family.code}-{'-'.join(slugify(variant.options[n]).upper() for n in names)}"[:60])
            values = {**base, 'code': code, 'name': f'{data.name} — {label}'[:200], 'family_id': family.id, 'variant_description': label[:500],
                'standard_selling_price': variant.standard_selling_price, 'standard_cost': variant.standard_cost, 'is_active': variant.is_active,
                'version': variant.version if current else None}
            out = masters.save(db, BY_KEY['products'], ms.ProductInput.model_validate(values), user, request_id, current.id if current else None)
            row = db.get(master.Product, uuid.UUID(str(out['id'])))
            row.web = {**ProductWeb().model_dump(mode='json'), 'visibility': 'none', 'options': variant.options,
                'url_key': unique_key(db, company, f"{web['url_key']}-{slugify(label)}", own_product=row.id)}
        _check_docs(db, company, data.web, set(db.scalars(select(master.Product.id).where(master.Product.company_id == company, master.Product.family_id == family.id))))
        masters.audit(db, user, request_id, 'product-families.storefront_updated', 'product-families', family.id, after={'web': web, 'variants': len(data.variants)})
    return admin_configurable(db, user, family.id)


def quick_category(db, user, request_id, data: CategoryQuick):
    if data.parent_id: masters.company_record(db, master.ProductCategory, data.parent_id, user.company_id)
    saved = masters.save(db, BY_KEY['product-categories'], ms.CategoryInput(name=data.name, parent_id=data.parent_id), user, request_id)
    return {'id': saved['id'], 'name': data.name, 'parent_id': data.parent_id}


# ---------------------------------------------------------------- routes

router = APIRouter(prefix='/api/v1', tags=['Storefront catalogue'])
manage = require_permission('masters.products.manage')
view = require_permission('masters.products.view')


@router.get('/commerce/admin/catalog/meta')
def meta(user: User = Depends(view)):
    return {'attribute_sets': [{'key': k, 'label': v[0], 'fields': v[1]} for k, v in ATTRIBUTE_SETS.items()],
        'visibility': [{'key': 'catalog_search', 'label': 'Catalog, Search'}, {'key': 'catalog', 'label': 'Catalog'}, {'key': 'search', 'label': 'Search'}, {'key': 'none', 'label': 'Not visible individually'}]}


@router.get('/commerce/admin/catalog/products')
def list_products(q: str = Query(default='', max_length=100), state: Literal['all', 'live', 'not_live', 'approved_not_live', 'attention'] = 'all',
        kind: Literal['all', 'simple', 'virtual', 'configurable', 'grouped', 'bundle'] = 'all', page: int = Query(default=1, ge=1, le=10000),
        user: User = Depends(view), db: Session = Depends(get_db)):
    return admin_list(db, user, q, state, kind, page)


@router.get('/commerce/admin/catalog/products/{ident}')
def get_product(ident: uuid.UUID, user: User = Depends(view), db: Session = Depends(get_db)): return admin_product(db, user, ident)


@router.post('/commerce/admin/catalog/products')
def create_product(data: SimpleSave, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    return save_simple(db, user, request.state.request_id, data)


@router.put('/commerce/admin/catalog/products/{ident}')
def update_product(ident: uuid.UUID, data: SimpleSave, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    return save_simple(db, user, request.state.request_id, data, ident)


@router.get('/commerce/admin/catalog/configurable/{ident}')
def get_configurable(ident: uuid.UUID, user: User = Depends(view), db: Session = Depends(get_db)): return admin_configurable(db, user, ident)


@router.post('/commerce/admin/catalog/configurable')
def create_configurable(data: ConfigurableSave, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    return save_configurable(db, user, request.state.request_id, data)


@router.put('/commerce/admin/catalog/configurable/{ident}')
def update_configurable(ident: uuid.UUID, data: ConfigurableSave, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    return save_configurable(db, user, request.state.request_id, data, ident)


@router.get('/commerce/admin/catalog/sets/{ident}')
def get_set(ident: uuid.UUID, user: User = Depends(view), db: Session = Depends(get_db)): return admin_set(db, user, ident)


@router.post('/commerce/admin/catalog/sets')
def create_set(data: SetSave, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    return save_set(db, user, request.state.request_id, data)


@router.put('/commerce/admin/catalog/sets/{ident}')
def update_set(ident: uuid.UUID, data: SetSave, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    return save_set(db, user, request.state.request_id, data, ident)


@router.get('/public/stores/{slug}/documents/{ident}')
def public_document(slug: str, ident: uuid.UUID, db: Session = Depends(get_db)):
    """Only documents an administrator listed on a storefront product are downloadable; other attachments stay private."""
    from .service import public_store
    from .routes import stored_file
    store = public_store(db, slug)
    f = db.get(master.ProductAttachment, ident)
    if not f or f.company_id != store.company_id or not f.is_active or f.content_type not in DOC_TYPES: fail(404, 'document_unavailable', 'This document is not available.')
    probe = {'documents': [{'attachment_id': str(ident)}]}
    owners = [r for r in db.scalars(select(master.Product).where(master.Product.company_id == store.company_id, master.Product.web.contains(probe))) if sellable(db, r)]
    families = list(db.scalars(select(master.ProductFamily).where(master.ProductFamily.company_id == store.company_id, master.ProductFamily.is_active, master.ProductFamily.web.contains(probe))))
    if not owners and not families: fail(404, 'document_unavailable', 'This document is not available.')
    return stored_file(f, f.content_type == 'application/pdf')


@router.get('/public/stores')
def public_stores(db: Session = Depends(get_db)):
    """Open storefronts (code and title only), so /shop can go straight to the store when there is just one."""
    from app.db.models import Company
    rows = db.scalars(select(m.Store).join(Company, Company.id == m.Store.company_id).where(m.Store.is_enabled, Company.is_active).order_by(m.Store.title).limit(50))
    return [{'slug': r.slug, 'title': r.title} for r in rows]


@router.get('/public/sitemap')
def public_sitemap(db: Session = Depends(get_db)):
    """Indexable storefront addresses for search engines: every open store, its top categories and visible items."""
    from app.db.models import Company
    stores = db.scalars(select(m.Store).join(Company, Company.id == m.Store.company_id).where(m.Store.is_enabled, Company.is_active))
    out = []
    for store in stores:
        found, _ = entries(db, store)
        items = []
        for kind, item, _extra in found:
            items.append({'key': url_key(item), 'updated_at': item.updated_at})
        categories = [r.id for r in db.scalars(select(master.ProductCategory).where(master.ProductCategory.company_id == store.company_id, master.ProductCategory.is_active, master.ProductCategory.parent_id.is_(None)))]
        out.append({'slug': store.slug, 'title': store.title, 'items': items, 'categories': categories})
    return c.encode({'stores': out})


@router.post('/commerce/admin/catalog/categories')
def create_category(data: CategoryQuick, request: Request, user: User = Depends(require_permission('masters.supporting.manage')), db: Session = Depends(get_db)):
    return quick_category(db, user, request.state.request_id, data)
