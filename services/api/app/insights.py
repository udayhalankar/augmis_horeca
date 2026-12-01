"""Overview dashboard insights: small, permission-scoped aggregates for the charts on /dashboard.

Every section is computed in the database and returned only when the signed-in user holds the matching
permission, so one endpoint serves owners, sales, purchasing, warehouse, service and supplier logins."""
from datetime import timedelta
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session
from app.api.dependencies import current_user
from app.db.models import User, utcnow
from app.db.session import get_db
from app.masters import models as master
from app.sales import common as c

router = APIRouter(prefix='/api/v1/insights', tags=['Dashboard insights'])
WEEKS = 12
ZERO = Decimal(0)


def _weeks(now):
    """Monday-start week buckets, oldest first, ending with the current week."""
    monday = (now - timedelta(days=now.weekday())).date()
    return [monday - timedelta(weeks=i) for i in range(WEEKS - 1, -1, -1)]


def _bucket(weeks, rows):
    """rows: (week_start_date, value...) -> aligned list per week."""
    found = {r[0].date() if hasattr(r[0], 'date') else r[0]: r[1:] for r in rows}
    return [found.get(w) for w in weeks]


def sales_section(db, user, now):
    from app.sales.models import SalesOrder as O
    base = [O.company_id == user.company_id, O.status != 'cancelled']
    if not c.all_access(user): base.append(O.executive_id == user.id)
    weeks = _weeks(now); start = weeks[0]
    week = func.date_trunc('week', O.created_at)
    rows = db.execute(select(week, func.count(), func.coalesce(func.sum(O.total_amount), 0)).where(*base, O.created_at >= start).group_by(week)).all()
    series = _bucket(weeks, rows)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    last_start = (month_start - timedelta(days=1)).replace(day=1)
    this_month = db.scalar(select(func.coalesce(func.sum(O.total_amount), 0)).where(*base, O.created_at >= month_start)) or ZERO
    last_month = db.scalar(select(func.coalesce(func.sum(O.total_amount), 0)).where(*base, O.created_at >= last_start, O.created_at < month_start)) or ZERO
    status = dict(db.execute(select(O.status, func.count()).where(*base, O.status.not_in(['closed'])).group_by(O.status)).all())
    channel = dict(db.execute(select(O.source, func.count()).where(*base, O.created_at >= start).group_by(O.source)).all())
    currency = db.scalar(select(O.currency).where(*base).limit(1)) or 'INR'
    return {'currency': currency, 'own_only': not c.all_access(user),
            'weekly': [{'week': w, 'orders': (s[0] if s else 0), 'value': (s[1] if s else ZERO)} for w, s in zip(weeks, series)],
            'this_month_value': this_month, 'last_month_value': last_month,
            'open_by_status': status, 'by_channel': channel}


def service_section(db, user, now):
    from app.customer_service.models import Case
    weeks = _weeks(now); start = weeks[0]; base = [Case.company_id == user.company_id]
    opened_week = func.date_trunc('week', Case.created_at); closed_week = func.date_trunc('week', Case.closed_at)
    opened = db.execute(select(opened_week, func.count()).where(*base, Case.created_at >= start).group_by(opened_week)).all()
    closed = db.execute(select(closed_week, func.count()).where(*base, Case.closed_at >= start).group_by(closed_week)).all()
    o, k = _bucket(weeks, opened), _bucket(weeks, closed)
    open_now = db.scalar(select(func.count()).where(*base, Case.closed_at.is_(None))) or 0
    overdue = db.scalar(select(func.count()).where(*base, Case.closed_at.is_(None), Case.resolution_due < now)) or 0
    return {'weekly': [{'week': w, 'opened': (a[0] if a else 0), 'closed': (b[0] if b else 0)} for w, a, b in zip(weeks, o, k)],
            'open': open_now, 'overdue': overdue,
            'by_category': dict(db.execute(select(Case.category, func.count()).where(*base, Case.closed_at.is_(None)).group_by(Case.category)).all())}


def procurement_section(db, user, now):
    from app.procurement.models import Document as D
    base = [D.company_id == user.company_id, D.kind == 'po', D.status.not_in(['cancelled', 'rejected', 'draft'])]
    month = func.date_trunc('month', D.created_at)
    first = (now.replace(day=1) - timedelta(days=150)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    months = []
    cursor = first
    for _ in range(6):
        months.append(cursor.date()); cursor = (cursor + timedelta(days=32)).replace(day=1)
    rows = db.execute(select(month, func.count(), func.coalesce(func.sum(D.total_amount), 0)).where(*base, D.created_at >= first).group_by(month)).all()
    spend = _bucket(months, rows)
    top = db.execute(select(master.Supplier.name, func.sum(D.total_amount)).join(master.Supplier, master.Supplier.id == D.supplier_id)
                     .where(*base, D.created_at >= first).group_by(master.Supplier.name).order_by(func.sum(D.total_amount).desc()).limit(5)).all()
    status = dict(db.execute(select(D.status, func.count()).where(D.company_id == user.company_id, D.kind == 'po', D.status.not_in(['closed', 'cancelled'])).group_by(D.status)).all())
    currency = db.scalar(select(D.currency).where(*base).limit(1)) or 'INR'
    return {'currency': currency, 'monthly': [{'month': mth, 'orders': (s[0] if s else 0), 'value': (s[1] if s else ZERO)} for mth, s in zip(months, spend)],
            'top_suppliers': [{'name': n, 'value': v} for n, v in top], 'po_by_status': status}


def warehouse_section(db, user):
    from app.wms.models import Balance as B
    per = select(B.product_id.label('p'), B.warehouse_id.label('w'),
                 func.sum(case((B.bucket != 'transit', B.quantity), else_=0)).label('on_hand'),
                 func.sum(case((B.bucket == 'available', B.quantity - B.reserved), else_=0)).label('available')).where(B.company_id == user.company_id).group_by(B.product_id, B.warehouse_id).subquery()
    totals = select(per.c.p, func.sum(per.c.on_hand).label('on_hand'), func.sum(per.c.available).label('available')).group_by(per.c.p).subquery()
    health = db.execute(select(
        func.count().filter(totals.c.available > 0), func.count().filter(totals.c.available <= 0, totals.c.on_hand > 0), func.count().filter(totals.c.on_hand <= 0))).one()
    by_wh = db.execute(select(master.Warehouse.name, func.count().filter(per.c.on_hand > 0)).join(master.Warehouse, master.Warehouse.id == per.c.w)
                       .group_by(master.Warehouse.name).order_by(master.Warehouse.name)).all()
    return {'products_available': health[0], 'products_committed': health[1], 'products_empty': health[2],
            'skus_by_warehouse': [{'name': n, 'skus': k} for n, k in by_wh]}


def supplier_section(db, user):
    from app.procurement import common as pc, models as pm
    supplier = pc.identity(db, user)
    po = dict(db.execute(select(pm.Document.status, func.count()).where(pm.Document.company_id == user.company_id, pm.Document.supplier_id == supplier.id, pm.Document.kind == 'po',
                                                                  pm.Document.status.not_in(['draft', 'pending_approval', 'rejected'])).group_by(pm.Document.status)).all())
    open_rfqs = db.scalar(select(func.count()).select_from(pm.Invitation).join(pm.Document, pm.Document.id == pm.Invitation.rfq_id)
                          .where(pm.Invitation.supplier_id == supplier.id, pm.Document.status == 'published')) or 0
    invoices = dict(db.execute(select(pm.Document.status, func.coalesce(func.sum(pm.Document.total_amount), 0)).where(pm.Document.company_id == user.company_id,
                                                                  pm.Document.supplier_id == supplier.id, pm.Document.kind == 'invoice').group_by(pm.Document.status)).all())
    return {'supplier': supplier.name, 'open_rfqs': open_rfqs, 'po_by_status': po, 'invoice_value_by_status': invoices}


@router.get('/overview')
def overview(user: User = Depends(current_user), db: Session = Depends(get_db)):
    now = utcnow(); out = {}
    if c.permitted(user, 'sales.view'): out['sales'] = sales_section(db, user, now)
    if c.permitted(user, 'service.view'): out['service'] = service_section(db, user, now)
    if c.permitted(user, 'srm.internal'): out['procurement'] = procurement_section(db, user, now)
    if c.permitted(user, 'wms.view'): out['warehouse'] = warehouse_section(db, user)
    if c.permitted(user, 'srm.portal') and not c.permitted(user, 'srm.internal'):
        try: out['supplier'] = supplier_section(db, user)
        except HTTPException:  # an unlinked supplier login simply has no supplier charts
            pass
    return c.encode(out)
