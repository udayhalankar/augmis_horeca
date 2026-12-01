"""Storefront engagement: product ratings & reviews and customer wishlists.

Both attach to a storefront *item*: the id a catalogue card carries (a product, a configurable family or a grouped/bundle set).
Only signed-in business customers write; reviews are public once published and staff can hide them."""
import uuid
from datetime import datetime
from typing import Literal
from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, Session, mapped_column
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.models import Base, User, utcnow
from app.db.session import get_db
from app.masters import models as master
from app.masters.schemas import Input
from app.sales import common as c, models as sales
from app.sales.models import Owned
from app.sales.schemas import SalesCommand


class Review(Owned, Base):
    __tablename__ = 'commerce_reviews'
    __table_args__ = (UniqueConstraint('company_id', 'item_id', 'customer_id', name='uq_commerce_review_customer'),
        CheckConstraint('rating BETWEEN 1 AND 5', name='ck_commerce_review_rating'), CheckConstraint("status IN ('published','hidden')", name='ck_commerce_review_status'))
    item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('customers.id'), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    author: Mapped[str] = mapped_column(String(80))
    rating: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(120), default='')
    body: Mapped[str] = mapped_column(Text, default='')
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(12), default='published')
    moderation_note: Mapped[str] = mapped_column(String(300), default='')
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class WishlistItem(Owned, Base):
    __tablename__ = 'commerce_wishlist_items'
    __table_args__ = (UniqueConstraint('user_id', 'item_id', name='uq_commerce_wishlist_item'),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'), index=True)
    item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))


class ReviewInput(SalesCommand):
    rating: int = Field(ge=1, le=5)
    title: str = Field(default='', max_length=120)
    body: str = Field(default='', max_length=4000)


class ModerationInput(Input):
    status: Literal['published', 'hidden']
    note: str = Field(default='', max_length=300)


WISHLIST_LIMIT = 200


def ratings(db, company_id, item_ids):
    """{item_id: {'average': 4.5, 'count': 12}} for published reviews."""
    if not item_ids: return {}
    rows = db.execute(select(Review.item_id, func.avg(Review.rating), func.count()).where(Review.company_id == company_id, Review.status == 'published',
        Review.item_id.in_(list(item_ids))).group_by(Review.item_id))
    return {i: {'average': round(float(a), 1), 'count': n} for i, a, n in rows}


def _entries(db, store):
    from .catalog import entries
    return entries(db, store, everything=True)


def item_entry(db, store, item_id):
    """The storefront entry for an item id, or 404 when it has no storefront page."""
    found, supply = _entries(db, store)
    entry = next((e for e in found if e[1].id == item_id), None)
    if not entry: fail(404, 'item_unavailable', 'This product is not available in the storefront.')
    return entry, supply


def product_ids(entry):
    from .catalog import _rows_of
    kind, item, extra = entry
    return {r.id for r in _rows_of(kind, item, extra)}


def purchased(db, customer_id, ids):
    """A delivered or confirmed order of this business contained one of the item's products."""
    return bool(db.scalar(select(func.count()).select_from(sales.OrderLine).join(sales.SalesOrder, sales.SalesOrder.id == sales.OrderLine.order_id).where(
        sales.SalesOrder.customer_id == customer_id, sales.SalesOrder.status.not_in(['draft', 'cancelled', 'rejected']), sales.OrderLine.product_id.in_(list(ids)))))


def display_name(user):
    parts = (user.full_name or 'Customer').split()
    return (parts[0] + (f' {parts[-1][0]}.' if len(parts) > 1 else ''))[:80]


def review_out(r, mine=False):
    out = {'id': r.id, 'author': r.author, 'rating': r.rating, 'title': r.title, 'body': r.body, 'verified': r.verified, 'created_at': r.created_at, 'updated_at': r.updated_at}
    if mine: out['status'] = r.status
    return out


router = APIRouter(prefix='/api/v1', tags=['Storefront reviews & wishlist'])
customer_user = require_permission('commerce.customer')


@router.get('/public/stores/{slug}/items/{item_id}/reviews')
def public_reviews(slug: str, item_id: uuid.UUID, stars: int | None = Query(default=None, ge=1, le=5), sort: Literal['recent', 'high', 'low', 'verified'] = 'recent',
                   page: int = Query(default=1, ge=1, le=1000), db: Session = Depends(get_db)):
    from .service import public_store
    store = public_store(db, slug)
    base = select(Review).where(Review.company_id == store.company_id, Review.item_id == item_id, Review.status == 'published')
    counts = dict(db.execute(select(Review.rating, func.count()).where(Review.company_id == store.company_id, Review.item_id == item_id, Review.status == 'published').group_by(Review.rating)).all())
    total_all = sum(counts.values())
    average = round(sum(k * v for k, v in counts.items()) / total_all, 1) if total_all else None
    if stars: base = base.where(Review.rating == stars)
    order = {'recent': (Review.created_at.desc(),), 'high': (Review.rating.desc(), Review.created_at.desc()), 'low': (Review.rating.asc(), Review.created_at.desc()),
             'verified': (Review.verified.desc(), Review.created_at.desc())}[sort]
    size = 10
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.scalars(base.order_by(*order, Review.id).offset((page - 1) * size).limit(size))
    return c.encode({'summary': {'average': average, 'count': total_all, 'distribution': {str(k): counts.get(k, 0) for k in range(5, 0, -1)}},
                     'items': [review_out(r) for r in rows], 'total': total, 'page': page, 'page_size': size})


@router.get('/portal/reviews/{item_id}')
def my_review(item_id: uuid.UUID, user: User = Depends(customer_user), db: Session = Depends(get_db)):
    from .service import identity, public_store
    _, customer, store_info = identity(db, user)
    entry, _ = item_entry(db, public_store(db, store_info['slug']), item_id)
    row = db.scalar(select(Review).where(Review.company_id == user.company_id, Review.item_id == item_id, Review.customer_id == customer.id))
    return c.encode({'review': review_out(row, mine=True) if row else None, 'verified_purchase': purchased(db, customer.id, product_ids(entry))})


@router.put('/portal/reviews/{item_id}')
def save_review(item_id: uuid.UUID, data: ReviewInput, request: Request, user: User = Depends(customer_user), db: Session = Depends(get_db)):
    from .service import identity, public_store
    def execute():
        _, customer, store_info = identity(db, user, ordering=True)
        if not store_info['config']['features']['reviews']: fail(409, 'reviews_disabled', 'Reviews are not available on this storefront.')
        entry, _ = item_entry(db, public_store(db, store_info['slug']), item_id)
        if not (data.title.strip() or data.body.strip()) and data.rating <= 2: fail(422, 'review_detail', 'Tell other buyers what went wrong so the team can act on it.')
        row = db.scalar(select(Review).where(Review.company_id == user.company_id, Review.item_id == item_id, Review.customer_id == customer.id))
        if not row:
            row = Review(company_id=user.company_id, item_id=item_id, customer_id=customer.id); db.add(row)
        elif row.status == 'hidden': fail(409, 'review_hidden', 'Your earlier review was hidden by the store team. Contact customer care.')
        row.user_id = user.id; row.author = display_name(user); row.rating = data.rating; row.title = data.title.strip(); row.body = data.body.strip()
        row.verified = purchased(db, customer.id, product_ids(entry)); row.updated_at = utcnow()
        db.flush(); return review_out(row, mine=True)
    return c.command(db, user, request.state.request_id, 'commerce.review.save', data, execute)


@router.delete('/portal/reviews/{item_id}')
def delete_review(item_id: uuid.UUID, user: User = Depends(customer_user), db: Session = Depends(get_db)):
    from .service import identity
    _, customer, _ = identity(db, user)
    row = db.scalar(select(Review).where(Review.company_id == user.company_id, Review.item_id == item_id, Review.customer_id == customer.id))
    if row and row.status == 'published': db.delete(row); db.commit()
    return {'deleted': bool(row)}


@router.get('/commerce/admin/reviews')
def admin_reviews(status: Literal['all', 'published', 'hidden'] = 'all', rating: int | None = Query(default=None, ge=1, le=5), page: int = Query(default=1, ge=1),
                  user: User = Depends(require_permission('masters.products.view')), db: Session = Depends(get_db)):
    base = select(Review).where(Review.company_id == user.company_id)
    if status != 'all': base = base.where(Review.status == status)
    if rating: base = base.where(Review.rating == rating)
    rows = list(db.scalars(base.order_by(Review.created_at.desc(), Review.id).offset((page - 1) * 25).limit(25)))
    names = {}
    for r in rows:
        if r.item_id not in names:
            p = db.get(master.Product, r.item_id) or db.get(master.ProductFamily, r.item_id)
            names[r.item_id] = (p.name, p.code) if p and p.company_id == user.company_id else ('Removed item', '')
    customers = {r.customer_id: db.get(master.Customer, r.customer_id) for r in rows}
    return c.encode({'items': [{**review_out(r, mine=True), 'item_id': r.item_id, 'item_name': names[r.item_id][0], 'item_code': names[r.item_id][1],
        'customer': customers[r.customer_id].name, 'moderation_note': r.moderation_note} for r in rows],
        'total': db.scalar(select(func.count()).select_from(base.subquery())), 'page': page, 'page_size': 25})


@router.post('/commerce/admin/reviews/{ident}/status')
def moderate(ident: uuid.UUID, data: ModerationInput, user: User = Depends(require_permission('masters.products.manage')), db: Session = Depends(get_db)):
    row = db.get(Review, ident)
    if not row or row.company_id != user.company_id: fail(404, 'review_unavailable', 'This review is not available.')
    row.status = data.status; row.moderation_note = data.note.strip(); db.commit()
    return c.encode(review_out(row, mine=True))


def _wishlist_ids(db, user):
    return [r.item_id for r in db.scalars(select(WishlistItem).where(WishlistItem.user_id == user.id, WishlistItem.company_id == user.company_id).order_by(WishlistItem.created_at.desc()))]


@router.get('/portal/wishlist')
def wishlist(user: User = Depends(customer_user), db: Session = Depends(get_db)):
    """Saved items still on sale, newest first. Items that left the storefront are skipped (and kept, in case they return)."""
    from .service import identity, public_store
    from .catalog import render
    store = public_store(db, identity(db, user)[2]['slug'])
    ids = _wishlist_ids(db, user)
    found, supply = _entries(db, store)
    by_id = {e[1].id: e for e in found}
    chosen = [by_id[i] for i in ids if i in by_id]
    return c.encode({'ids': [e[1].id for e in chosen], 'items': render(db, store, chosen, supply)})


@router.put('/portal/wishlist/{item_id}')
def add_to_wishlist(item_id: uuid.UUID, user: User = Depends(customer_user), db: Session = Depends(get_db)):
    from .service import identity, public_store
    store_info = identity(db, user)[2]
    if not store_info['config']['features']['wishlist']: fail(409, 'wishlist_disabled', 'The wishlist is not available on this storefront.')
    item_entry(db, public_store(db, store_info['slug']), item_id)
    ids = _wishlist_ids(db, user)
    if item_id not in ids:
        if len(ids) >= WISHLIST_LIMIT: fail(409, 'wishlist_full', f'Your wishlist holds up to {WISHLIST_LIMIT} items. Remove some first.')
        db.add(WishlistItem(company_id=user.company_id, user_id=user.id, item_id=item_id)); db.commit()
    return {'saved': True}


@router.delete('/portal/wishlist/{item_id}')
def remove_from_wishlist(item_id: uuid.UUID, user: User = Depends(customer_user), db: Session = Depends(get_db)):
    row = db.scalar(select(WishlistItem).where(WishlistItem.user_id == user.id, WishlistItem.company_id == user.company_id, WishlistItem.item_id == item_id))
    if row: db.delete(row); db.commit()
    return {'saved': False}
