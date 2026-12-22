"""Competitor watch API: sites, runs, price watch, matching and new-product suggestions."""
import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Literal
from urllib.parse import urlparse
from fastapi import APIRouter, Depends, Query
from pydantic import Field, field_validator, model_validator
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.config import get_settings
from app.core.security import fail
from app.db.models import User, utcnow
from app.db.session import get_db
from app.masters import models as master
from app.masters.schemas import Input
from app.sales import common as c
from . import models as m
from .service import next_run

router = APIRouter(prefix='/api/v1/competitor-watch', tags=['Competitor watch'],
                   dependencies=[Depends(require_permission('bi.access'))])  # AI agents: Business Intelligence, administrators only
view = require_permission('masters.products.view')
manage = require_permission('masters.products.manage')


class SiteInput(Input):
    name: str = Field(min_length=2, max_length=120)
    base_url: str = Field(max_length=300)
    seed_urls: list[str] = Field(default_factory=list, max_length=20)
    include_patterns: list[str] = Field(default_factory=list, max_length=10)
    max_pages: int = Field(default=40, ge=1, le=500)
    delay_seconds: int = Field(default=10, ge=5, le=300)
    schedule: Literal['manual', 'daily', 'weekly', 'monthly'] = 'weekly'
    mode: Literal['html', 'browser', 'manual'] = 'html'
    is_active: bool = True
    terms_confirmed: bool = False
    notes: str = Field(default='', max_length=2000)

    @model_validator(mode='before')
    @classmethod
    def _path_is_a_start_page(cls, data):
        """'https://site.com/some-brand' in the address field: keep the site as the address and the page as a start page."""
        if isinstance(data, dict) and isinstance(data.get('base_url'), str):
            p = urlparse(data['base_url'].strip())
            if p.scheme in ('http', 'https') and p.netloc and (p.path.strip('/') or p.query):
                seeds = list(data.get('seed_urls') or [])
                if data['base_url'].strip() not in seeds: data = {**data, 'seed_urls': [data['base_url'].strip(), *seeds]}
        return data

    @field_validator('base_url')
    @classmethod
    def _base(cls, v):
        p = urlparse(v.strip())
        if p.scheme not in ('http', 'https') or not p.netloc: raise ValueError('Enter the site address, e.g. https://www.example.com')
        return f'{p.scheme}://{p.netloc.lower()}'

    @field_validator('seed_urls')
    @classmethod
    def _seeds(cls, v):
        out = []
        for u in v:
            p = urlparse(u.strip())
            if p.scheme not in ('http', 'https') or not p.netloc: raise ValueError(f'Not a web address: {u[:80]}')
            out.append(u.strip()[:600])
        return out


AVAILABILITY = Literal['in_stock', 'out_of_stock', 'preorder', 'backorder', 'limited', 'unknown']


class ManualPrice(Input):
    site_id: uuid.UUID
    name: str = Field(min_length=2, max_length=300)
    brand: str = Field(default='', max_length=120)
    pack_size: str = Field(default='', max_length=120)
    price: Decimal | None = Field(default=None, ge=0, le=10_000_000)
    currency: str = Field(default='INR', min_length=3, max_length=3)
    price_unit: str = Field(default='', max_length=60)
    availability: AVAILABILITY = 'unknown'
    url: str = Field(default='', max_length=600)
    product_id: uuid.UUID | None = None
    our_code: str = Field(default='', max_length=60, description='Our product code to match, used by imports')


class PriceImport(Input):
    site_id: uuid.UUID
    rows: list[dict] = Field(min_length=1, max_length=1000)


class PriceUpdate(Input):
    price: Decimal | None = Field(default=None, ge=0, le=10_000_000)
    availability: AVAILABILITY = 'unknown'


class MatchInput(Input):
    product_id: uuid.UUID | None = None


class ReviewInput(Input):
    status: Literal['approved', 'dismissed', 'pending']
    product_id: uuid.UUID | None = None
    note: str = Field(default='', max_length=300)


def _site(db, user, ident):
    row = db.get(m.Site, ident)
    if not row or row.company_id != user.company_id: fail(404, 'competitor_site_unavailable', 'This competitor site is not available.')
    return row


def site_out(db, s):
    last = db.scalar(select(m.Run).where(m.Run.site_id == s.id).order_by(m.Run.created_at.desc()).limit(1))
    listings = db.scalar(select(func.count()).select_from(m.Listing).where(m.Listing.site_id == s.id)) or 0
    return {'id': s.id, 'name': s.name, 'base_url': s.base_url, 'seed_urls': s.seed_urls, 'include_patterns': s.include_patterns, 'max_pages': s.max_pages,
            'delay_seconds': s.delay_seconds, 'schedule': s.schedule, 'mode': s.mode, 'is_active': s.is_active, 'terms_confirmed': bool(s.terms_confirmed_at),
            'terms_confirmed_at': s.terms_confirmed_at, 'notes': s.notes, 'last_run_at': s.last_run_at, 'next_run_at': s.next_run_at, 'listings': listings,
            'last_run': run_out(last) if last else None}


def run_out(r, detail=False):
    out = {'id': r.id, 'site_id': r.site_id, 'status': r.status, 'trigger': r.trigger, 'created_at': r.created_at, 'started_at': r.started_at, 'finished_at': r.finished_at,
           'pages_fetched': r.pages_fetched, 'pages_disallowed': r.pages_disallowed, 'products_seen': r.products_seen, 'price_changes': r.price_changes,
           'suggestions': r.suggestions, 'pictures': r.pictures, 'stop_requested': r.stop_requested, 'ai_input_tokens': r.ai_input_tokens, 'ai_output_tokens': r.ai_output_tokens, 'message': r.message}
    if detail: out['log'] = r.log
    return out


@router.get('/status')
def status(user: User = Depends(view)):
    from . import ai
    s, p = get_settings(), ai.provider()
    return {'ai_configured': bool(p), 'provider': p, 'model': ai.model_name(), 'embeddings': p == 'openai' and bool(s.openai_embedding_model),
            'pictures': p == 'openai' and bool(s.openai_image_model), 'image_model': s.openai_image_model if p == 'openai' else '', 'scheduler_enabled': s.competitor_watch_scheduler_enabled}


@router.get('/sites')
def sites(user: User = Depends(view), db: Session = Depends(get_db)):
    return c.encode([site_out(db, s) for s in db.scalars(select(m.Site).where(m.Site.company_id == user.company_id).order_by(m.Site.name))])


def _apply(db, user, row, data):
    if row.id and row.base_url and urlparse(row.base_url).netloc != urlparse(data.base_url).netloc and \
            db.scalar(select(func.count()).select_from(m.Listing).where(m.Listing.site_id == row.id)):
        fail(409, 'competitor_site_moved', f'{row.name} already holds products collected from {row.base_url}. Add the new address as a separate site '
                                            '(or remove this one first) so prices from two competitors never mix.')
    row.name, row.base_url, row.seed_urls, row.include_patterns = data.name.strip(), data.base_url, data.seed_urls, [p.strip()[:80] for p in data.include_patterns if p.strip()]
    row.max_pages, row.delay_seconds, row.schedule, row.is_active, row.notes, row.mode = data.max_pages, data.delay_seconds, data.schedule, data.is_active, data.notes, data.mode
    for u in row.seed_urls:
        if urlparse(u).netloc.lower() != urlparse(row.base_url).netloc: fail(422, 'seed_other_host', 'Seed URLs must be on the same site as the site address.')
    if data.terms_confirmed and not row.terms_confirmed_at: row.terms_confirmed_by, row.terms_confirmed_at = user.id, utcnow()
    if not data.terms_confirmed: row.terms_confirmed_by = row.terms_confirmed_at = None
    if row.mode == 'manual': row.schedule = 'manual'
    row.next_run_at = utcnow() + timedelta(minutes=2) if row.schedule != 'manual' and row.is_active and row.terms_confirmed_at and not row.last_run_at else (next_run(row, row.last_run_at) if row.last_run_at else None)


@router.post('/sites')
def create_site(data: SiteInput, user: User = Depends(manage), db: Session = Depends(get_db)):
    if db.scalar(select(m.Site.id).where(m.Site.company_id == user.company_id, m.Site.base_url == data.base_url)): fail(409, 'competitor_site_exists', 'This site is already being watched.')
    row = m.Site(company_id=user.company_id); _apply(db, user, row, data); db.add(row); db.commit()
    return c.encode(site_out(db, row))


@router.put('/sites/{ident}')
def update_site(ident: uuid.UUID, data: SiteInput, user: User = Depends(manage), db: Session = Depends(get_db)):
    row = _site(db, user, ident); _apply(db, user, row, data); row.version += 1; db.commit()
    return c.encode(site_out(db, row))


@router.post('/sites/{ident}/run')
def run_now(ident: uuid.UUID, user: User = Depends(manage), db: Session = Depends(get_db)):
    row = _site(db, user, ident)
    if row.mode == 'manual': fail(409, 'manual_site', 'This site is set to manual entry. Add its prices on the Price watch tab.')
    if not row.terms_confirmed_at: fail(409, 'terms_not_confirmed', "Confirm that this site's terms allow automated collection first.")
    if db.scalar(select(m.Run.id).where(m.Run.site_id == row.id, m.Run.status.in_(['queued', 'running']))): fail(409, 'run_in_progress', 'A run for this site is already queued or running.')
    run = m.Run(company_id=user.company_id, site_id=row.id, trigger='manual'); db.add(run); db.commit()
    return c.encode(run_out(run))


@router.post('/runs/{ident}/stop')
def stop_run(ident: uuid.UUID, user: User = Depends(manage), db: Session = Depends(get_db)):
    """A queued run is cancelled at once; a running one stops before its next page (within one page delay)."""
    r = db.get(m.Run, ident)
    if not r or r.company_id != user.company_id: fail(404, 'run_unavailable', 'This run is not available.')
    if r.status == 'queued': r.status, r.message, r.finished_at = 'cancelled', 'Cancelled before it started.', utcnow()
    elif r.status == 'running': r.stop_requested = True
    else: fail(409, 'run_finished', 'This run has already finished.')
    db.commit()
    return c.encode(run_out(r))


@router.delete('/sites/{ident}')
def remove_site(ident: uuid.UUID, user: User = Depends(manage), db: Session = Depends(get_db)):
    """Removes the site and everything collected from it: runs, price history, listings and suggestions (and their pictures).
    Products already created from its suggestions stay in the catalogue."""
    from .service import picture_path
    site = _site(db, user, ident)
    running = db.scalar(select(m.Run).where(m.Run.site_id == site.id, m.Run.status == 'running'))
    if running:
        running.stop_requested = True; db.commit()
        fail(409, 'run_in_progress', 'A run is in progress. It has been asked to stop; remove the site again in a few seconds.')
    listing_ids = select(m.Listing.id).where(m.Listing.site_id == site.id)
    suggestions = list(db.scalars(select(m.Suggestion).where(m.Suggestion.listing_id.in_(listing_ids))))
    for s in suggestions:
        if (s.draft or {}).get('image_file'):
            try: picture_path(s.id).unlink(missing_ok=True)
            except OSError: pass
        db.delete(s)
    db.execute(delete(m.Observation).where(m.Observation.listing_id.in_(listing_ids)))
    db.execute(delete(m.Listing).where(m.Listing.site_id == site.id))
    db.execute(delete(m.Run).where(m.Run.site_id == site.id))
    counts = {'suggestions': len(suggestions)}
    db.delete(site); db.commit()
    return {'removed': True, **counts}


@router.get('/runs')
def runs(site_id: uuid.UUID | None = None, page: int = Query(default=1, ge=1), user: User = Depends(view), db: Session = Depends(get_db)):
    base = select(m.Run).where(m.Run.company_id == user.company_id)
    if site_id: base = base.where(m.Run.site_id == site_id)
    rows = db.scalars(base.order_by(m.Run.created_at.desc()).offset((page - 1) * 20).limit(20))
    return c.encode({'items': [run_out(r) for r in rows], 'total': db.scalar(select(func.count()).select_from(base.subquery())), 'page': page, 'page_size': 20})


@router.get('/runs/{ident}')
def run_detail(ident: uuid.UUID, user: User = Depends(view), db: Session = Depends(get_db)):
    r = db.get(m.Run, ident)
    if not r or r.company_id != user.company_id: fail(404, 'run_unavailable', 'This run is not available.')
    return c.encode(run_out(r, detail=True))


@router.get('/prices')
def prices(q: str = Query(default='', max_length=100), site_id: uuid.UUID | None = None, state: Literal['all', 'matched', 'unmatched', 'changed'] = 'all',
           page: int = Query(default=1, ge=1), user: User = Depends(view), db: Session = Depends(get_db)):
    L, P = m.Listing, master.Product
    base = select(L, m.Site.name, P.name, P.code, P.standard_selling_price).join(m.Site, m.Site.id == L.site_id).outerjoin(P, P.id == L.matched_product_id).where(L.company_id == user.company_id)
    if site_id: base = base.where(L.site_id == site_id)
    if q.strip(): t = f'%{q.strip()}%'; base = base.where(or_(L.name.ilike(t), L.brand.ilike(t), P.name.ilike(t), P.code.ilike(t)))
    if state == 'matched': base = base.where(L.matched_product_id.is_not(None))
    if state == 'unmatched': base = base.where(L.matched_product_id.is_(None))
    if state == 'changed': base = base.where(L.price_changed_at >= utcnow() - timedelta(days=30))
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.execute(base.order_by(L.price_changed_at.desc().nulls_last(), L.name).offset((page - 1) * 25).limit(25)).all()
    items = []
    for l, site_name, our_name, our_code, our_price in rows:
        change = float((l.price - l.previous_price) / l.previous_price * 100) if l.price is not None and l.previous_price else None
        items.append({'id': l.id, 'site': site_name, 'site_id': l.site_id, 'url': l.url, 'name': l.name, 'brand': l.brand, 'category': l.category, 'pack_size': l.pack_size,
                      'specs': l.specs, 'price': l.price, 'previous_price': l.previous_price, 'change_percent': round(change, 1) if change is not None else None,
                      'currency': l.currency, 'price_unit': l.price_unit, 'availability': l.availability, 'source': l.source, 'last_seen_at': l.last_seen_at,
                      'price_changed_at': l.price_changed_at, 'match': {'product_id': l.matched_product_id, 'name': our_name, 'code': our_code, 'list_price': our_price, 'confirmed': l.match_confirmed} if l.matched_product_id else None})
    return c.encode({'items': items, 'total': total, 'page': page, 'page_size': 25})


def _manual_listing(db, user, site, data: ManualPrice, matches=None):
    """Create or update a hand-entered competitor price (same site and same name = the same product). Returns (listing, created, changed)."""
    now = utcnow()
    listing = db.scalar(select(m.Listing).where(m.Listing.site_id == site.id, func.lower(m.Listing.name) == data.name.strip().lower()))
    created = listing is None
    if created:
        url = data.url.strip() if data.url.strip().startswith(('http://', 'https://')) else f'manual:{uuid.uuid4()}'
        listing = m.Listing(company_id=user.company_id, site_id=site.id, url=url[:600], name=data.name.strip()[:300], first_seen_at=now, source='manual'); db.add(listing)
    changed = not created and data.price is not None and listing.price is not None and data.price != listing.price
    if changed: listing.previous_price, listing.price_changed_at = listing.price, now
    listing.brand, listing.pack_size, listing.currency, listing.price_unit = data.brand.strip(), data.pack_size.strip(), data.currency.upper(), data.price_unit.strip()
    listing.availability, listing.last_seen_at = data.availability, now
    if data.price is not None: listing.price = data.price
    product = data.product_id
    if not product and data.our_code.strip():
        product = db.scalar(select(master.Product.id).where(master.Product.company_id == user.company_id, func.lower(master.Product.code) == data.our_code.strip().lower()))
    if product:
        p = db.get(master.Product, product)
        if not p or p.company_id != user.company_id: fail(422, 'product_unavailable', 'Choose one of your products to match.')
        listing.matched_product_id, listing.match_confirmed = product, True
    db.flush()
    db.add(m.Observation(company_id=user.company_id, listing_id=listing.id, run_id=None, price=listing.price, availability=listing.availability))
    return listing, created, changed


@router.post('/prices')
def add_price(data: ManualPrice, user: User = Depends(manage), db: Session = Depends(get_db)):
    site = _site(db, user, data.site_id)
    listing, created, changed = _manual_listing(db, user, site, data); db.commit()
    return {'id': listing.id, 'created': created, 'price_changed': changed}


@router.post('/prices/import')
def import_prices(data: PriceImport, user: User = Depends(manage), db: Session = Depends(get_db)):
    """Rows from a CSV the browser has read: name, brand, pack_size, price, unit, availability, url, our_code. All rows or none."""
    site = _site(db, user, data.site_id)
    errors, summary = [], {'created': 0, 'updated': 0, 'price_changes': 0}
    for i, raw in enumerate(data.rows, start=2):
        row = {str(k).strip().lower().replace(' ', '_'): (str(v).strip() if v is not None else '') for k, v in raw.items()}
        price = row.get('price', '').replace(',', '').replace('₹', '').strip()
        try:
            item = ManualPrice(site_id=site.id, name=row.get('name') or row.get('product', ''), brand=row.get('brand', ''), pack_size=row.get('pack_size', ''),
                               price=Decimal(price) if price else None, price_unit=row.get('unit') or row.get('price_unit', ''),
                               availability=(row.get('availability') or 'unknown').lower().replace(' ', '_'), url=row.get('url', ''), our_code=row.get('our_code') or row.get('our_sku', ''))
        except Exception as e:
            errors.append(f'Row {i}: {str(e).splitlines()[0][:160]}'); continue
        listing, created, changed = _manual_listing(db, user, site, item)
        summary['created' if created else 'updated'] += 1; summary['price_changes'] += int(changed)
    if errors:
        db.rollback(); fail(422, 'import_rows_invalid', 'Nothing was imported. Fix these rows and try again: ' + '; '.join(errors[:10]) + (f' (and {len(errors) - 10} more)' if len(errors) > 10 else ''))
    db.commit()
    return summary


@router.put('/prices/{ident}')
def update_price(ident: uuid.UUID, data: PriceUpdate, user: User = Depends(manage), db: Session = Depends(get_db)):
    l = db.get(m.Listing, ident)
    if not l or l.company_id != user.company_id: fail(404, 'listing_unavailable', 'This listing is not available.')
    now = utcnow()
    if data.price is not None and l.price is not None and data.price != l.price: l.previous_price, l.price_changed_at = l.price, now
    if data.price is not None: l.price = data.price
    l.availability, l.last_seen_at = data.availability, now
    db.add(m.Observation(company_id=user.company_id, listing_id=l.id, run_id=None, price=l.price, availability=l.availability)); db.commit()
    return {'id': l.id}


@router.delete('/prices/{ident}')
def remove_price(ident: uuid.UUID, user: User = Depends(manage), db: Session = Depends(get_db)):
    l = db.get(m.Listing, ident)
    if not l or l.company_id != user.company_id: fail(404, 'listing_unavailable', 'This listing is not available.')
    from .service import picture_path
    for s_ in db.scalars(select(m.Suggestion).where(m.Suggestion.listing_id == l.id)):
        if (s_.draft or {}).get('image_file'):
            try: picture_path(s_.id).unlink(missing_ok=True)
            except OSError: pass
        db.delete(s_)
    db.execute(delete(m.Observation).where(m.Observation.listing_id == l.id)); db.delete(l); db.commit()
    return {'removed': True}


@router.get('/prices/{ident}/history')
def history(ident: uuid.UUID, user: User = Depends(view), db: Session = Depends(get_db)):
    l = db.get(m.Listing, ident)
    if not l or l.company_id != user.company_id: fail(404, 'listing_unavailable', 'This listing is not available.')
    rows = db.scalars(select(m.Observation).where(m.Observation.listing_id == l.id).order_by(m.Observation.created_at.desc()).limit(100))
    return c.encode([{'at': o.created_at, 'price': o.price, 'availability': o.availability} for o in rows])


@router.put('/prices/{ident}/match')
def match(ident: uuid.UUID, data: MatchInput, user: User = Depends(manage), db: Session = Depends(get_db)):
    l = db.get(m.Listing, ident)
    if not l or l.company_id != user.company_id: fail(404, 'listing_unavailable', 'This listing is not available.')
    if data.product_id:
        p = db.get(master.Product, data.product_id)
        if not p or p.company_id != user.company_id: fail(404, 'product_unavailable', 'Choose one of your products.')
    l.matched_product_id, l.match_confirmed = data.product_id, bool(data.product_id); db.commit()
    return {'matched': bool(data.product_id)}


@router.get('/suggestions')
def suggestions(status: Literal['pending', 'approved', 'dismissed', 'all'] = 'pending', page: int = Query(default=1, ge=1), user: User = Depends(view), db: Session = Depends(get_db)):
    base = select(m.Suggestion, m.Listing, m.Site.name).join(m.Listing, m.Listing.id == m.Suggestion.listing_id).join(m.Site, m.Site.id == m.Listing.site_id).where(m.Suggestion.company_id == user.company_id)
    if status != 'all': base = base.where(m.Suggestion.status == status)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.execute(base.order_by(m.Suggestion.created_at.desc()).offset((page - 1) * 20).limit(20)).all()
    return c.encode({'items': [suggestion_out(s, l, site) for s, l, site in rows], 'total': total, 'page': page, 'page_size': 20})


def suggestion_out(s, l, site):
    return {'id': s.id, 'status': s.status, 'draft': s.draft, 'has_picture': bool((s.draft or {}).get('image_file')), 'product_id': s.product_id, 'note': s.note, 'created_at': s.created_at, 'reviewed_at': s.reviewed_at,
            'source': {'site': site, 'url': l.url, 'name': l.name, 'brand': l.brand, 'price': l.price, 'currency': l.currency, 'price_unit': l.price_unit, 'pack_size': l.pack_size}}


@router.get('/suggestions/{ident}')
def suggestion(ident: uuid.UUID, user: User = Depends(view), db: Session = Depends(get_db)):
    s = db.get(m.Suggestion, ident)
    if not s or s.company_id != user.company_id: fail(404, 'suggestion_unavailable', 'This suggestion is not available.')
    l = db.get(m.Listing, s.listing_id)
    return c.encode(suggestion_out(s, l, db.get(m.Site, l.site_id).name))


@router.get('/suggestions/{ident}/picture')
def suggestion_picture(ident: uuid.UUID, user: User = Depends(view), db: Session = Depends(get_db)):
    from fastapi.responses import FileResponse
    from .service import picture_path
    s = db.get(m.Suggestion, ident)
    if not s or s.company_id != user.company_id or not (s.draft or {}).get('image_file'): fail(404, 'picture_unavailable', 'This suggestion has no picture.')
    path = picture_path(s.id)
    if not path.is_file(): fail(404, 'picture_unavailable', 'This suggestion has no picture.')
    return FileResponse(path, media_type='image/png', filename=f'suggested-{s.id}.png', headers={'Cache-Control': 'private, max-age=3600', 'X-Content-Type-Options': 'nosniff'})


@router.post('/suggestions/{ident}/review')
def review(ident: uuid.UUID, data: ReviewInput, user: User = Depends(manage), db: Session = Depends(get_db)):
    s = db.get(m.Suggestion, ident)
    if not s or s.company_id != user.company_id: fail(404, 'suggestion_unavailable', 'This suggestion is not available.')
    if data.status == 'approved':
        p = db.get(master.Product, data.product_id) if data.product_id else None
        if not p or p.company_id != user.company_id: fail(422, 'product_required', 'Approve a suggestion by saving it as a product first.')
        s.product_id = p.id
        listing = db.get(m.Listing, s.listing_id); listing.matched_product_id, listing.match_confirmed = p.id, True
    s.status, s.note, s.reviewed_by, s.reviewed_at = data.status, data.note.strip(), user.id, utcnow()
    db.commit()
    return {'status': s.status}
