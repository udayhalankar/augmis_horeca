import uuid
import logging
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from statistics import median
from types import SimpleNamespace
from zoneinfo import ZoneInfo
from sqlalchemy import func, select
from app.admin.models import CompanySettings
from app.core.security import fail
from app.crm.models import WorkPlan
from app.db.models import AuditEvent, Company, User, utcnow
from app.masters import models as master
from app.masters.service import check_version, company_record
from app.services.access import permission_codes
from . import common as c, models as m

logger = logging.getLogger('nexahoreca.repeat')
ACCEPTED = ('credit_approved', 'allocated', 'picking', 'packed', 'dispatched', 'delivered', 'closed')


def profile_query(user):
    statement = select(m.RepeatProfile).join(master.Customer, master.Customer.id == m.RepeatProfile.customer_id).where(m.RepeatProfile.company_id == user.company_id)
    if not c.all_access(user): statement = statement.where(master.Customer.sales_executive_id == user.id)
    return statement


def forecast(db, profile, company_id):
    orders = list(db.scalars(select(m.SalesOrder).join(m.OrderLine, m.OrderLine.order_id == m.SalesOrder.id).where(
        m.SalesOrder.company_id == company_id, m.OrderLine.company_id == company_id, m.SalesOrder.customer_id == profile.customer_id,
        m.OrderLine.product_id == profile.product_id, m.SalesOrder.status.in_(ACCEPTED)).distinct()
        .order_by(m.SalesOrder.confirmed_at.desc(), m.SalesOrder.id).limit(20)))
    settings = db.get(CompanySettings, company_id); timezone = ZoneInfo(settings.timezone)
    dates = sorted({order.confirmed_at.astimezone(timezone).date() for order in orders}, reverse=True)[:6]
    cycle = profile.cycle_days
    origin = 'manual' if cycle else 'insufficient_history'
    if cycle is None and len(dates) > 1:
        cycle = min(365, max(1, int(Decimal(str(median([(a-b).days for a,b in zip(dates, dates[1:])]))).quantize(Decimal(1), rounding=ROUND_HALF_UP))))
        origin = 'history'
    last = orders[0] if orders else None
    anchor=profile.last_delivery_at.astimezone(timezone).date() if last and profile.last_delivery_order_id==last.id and profile.last_delivery_at else dates[0] if dates else None
    expected = anchor+timedelta(days=cycle) if anchor and cycle else None
    due = expected-timedelta(days=min(profile.reminder_days_before, cycle)) if expected else None
    return {'estimated_cycle_days': cycle, 'cycle_source': origin, 'last_order_id': last.id if last else None,
            'last_order_code': last.code if last else None, 'last_order_date': dates[0] if dates else None,
            'expected_reorder_date': expected, 'reminder_date': due}


def profile_output(db, item, user):
    subject = company_record(db, master.Customer, item.customer_id, user.company_id)
    product = company_record(db, master.Product, item.product_id, user.company_id)
    return c.encode({'id': item.id, 'version': item.version, 'customer_id': item.customer_id, 'product_id': item.product_id,
        'customer_name': subject.name, 'product_name': product.name, 'executive_id': subject.sales_executive_id,
        'cycle_days': item.cycle_days, 'reminder_days_before': item.reminder_days_before, 'is_active': item.is_active,
        **forecast(db, item, user.company_id)})


def save_profile(db, data, user, ident=None):
    subject = c.customer(db, data.customer_id, user)
    product = company_record(db, master.Product, data.product_id, user.company_id)
    if not product.is_active: fail(422, 'inactive_product', 'Choose an active product.')
    item = db.scalar(profile_query(user).where(m.RepeatProfile.id == ident)) if ident else None
    if ident and not item: fail(404, 'repeat_profile_unavailable', 'This repeat profile is unavailable.')
    if item:
        check_version(item, data.version)
        if (item.customer_id, item.product_id) != (subject.id, product.id): fail(422, 'repeat_target_immutable', 'Create a separate profile to change the customer/product.')
        item.version += 1
    else:
        if db.scalar(select(m.RepeatProfile.id).where(m.RepeatProfile.company_id == user.company_id, m.RepeatProfile.customer_id == subject.id, m.RepeatProfile.product_id == product.id)):
            fail(409, 'repeat_profile_exists', 'This customer/product already has a repeat profile. Edit that profile.')
        item = m.RepeatProfile(company_id=user.company_id, customer_id=subject.id, product_id=product.id); db.add(item)
    for key in ('cycle_days', 'reminder_days_before', 'is_active'): setattr(item, key, getattr(data, key))
    db.flush(); return profile_output(db, item, user)


def on_confirmation(db, order, user):
    products = set(db.scalars(select(m.OrderLine.product_id).where(m.OrderLine.company_id == user.company_id, m.OrderLine.order_id == order.id)))
    for product_id in products:
        if not db.scalar(select(m.RepeatProfile.id).where(m.RepeatProfile.company_id == user.company_id,
                m.RepeatProfile.customer_id == order.customer_id, m.RepeatProfile.product_id == product_id)):
            db.add(m.RepeatProfile(company_id=user.company_id, customer_id=order.customer_id, product_id=product_id))
    db.flush()


def on_release(db, order, user):
    products = set(db.scalars(select(m.OrderLine.product_id).where(m.OrderLine.company_id == user.company_id, m.OrderLine.order_id == order.id)))
    reminders = db.scalars(select(m.RepeatReminder).join(m.RepeatProfile, m.RepeatReminder.profile_id == m.RepeatProfile.id).where(
        m.RepeatReminder.company_id == user.company_id, m.RepeatReminder.status == 'pending', m.RepeatProfile.customer_id == order.customer_id,
        m.RepeatProfile.product_id.in_(products), m.RepeatReminder.source_order_id != order.id))
    for reminder in reminders:
        reminder.status = 'fulfilled'; reminder.fulfilled_order_id = order.id; reminder.version += 1
        plan = company_record(db, WorkPlan, reminder.work_plan_id, user.company_id)
        if plan.status == 'planned': plan.status = 'completed'; plan.version += 1; plan.notes += f'\nRepeat order received: {order.code}.'
        c.event(db, user, 'order.repeat_cycle_fulfilled', order=order, details={'reminder_id': reminder.id})


def generate(db, company_id, actor=None):
    user = actor or SimpleNamespace(company_id=company_id, id=None)
    c.lock(db, user)
    profiles = db.scalars(profile_query(actor) if actor else select(m.RepeatProfile).where(m.RepeatProfile.company_id == company_id))
    day = c.today(db, user); created = 0; reassigned = 0
    for profile in profiles:
        subject = company_record(db, master.Customer, profile.customer_id, company_id)
        product = company_record(db, master.Product, profile.product_id, company_id)
        person = db.get(User, subject.sales_executive_id) if subject.sales_executive_id else None
        usable = bool(profile.is_active and subject.is_active and subject.status == 'active' and product.is_active and person
                      and person.company_id == company_id and person.is_active and 'crm.write' in permission_codes(person))
        prediction = forecast(db, profile, company_id)
        existing = list(db.scalars(select(m.RepeatReminder).where(m.RepeatReminder.company_id == company_id,
            m.RepeatReminder.profile_id == profile.id, m.RepeatReminder.status == 'pending')))
        for reminder in existing:
            plan = company_record(db, WorkPlan, reminder.work_plan_id, company_id)
            if not usable or reminder.source_order_id != prediction['last_order_id']:
                reminder.status = 'dismissed'; reminder.note = 'Profile/account unavailable or a later accepted order superseded this cycle.'; reminder.version += 1
                if plan.status == 'planned': plan.status = 'cancelled'; plan.version += 1
            elif reminder.executive_id != person.id:
                reminder.executive_id = person.id; reminder.version += 1
                if plan.status == 'planned':
                    last = db.scalar(select(func.max(WorkPlan.route_sequence)).where(WorkPlan.company_id == company_id,
                        WorkPlan.executive_id == person.id, WorkPlan.work_date == plan.work_date, WorkPlan.status == 'planned')) or 0
                    plan.executive_id = person.id; plan.route_sequence = last+1; plan.version += 1
                reassigned += 1
        if not usable or not prediction['reminder_date'] or prediction['reminder_date'] > day: continue
        if db.scalar(select(m.RepeatReminder.id).where(m.RepeatReminder.company_id == company_id,
                m.RepeatReminder.profile_id == profile.id, m.RepeatReminder.source_order_id == prediction['last_order_id'])): continue
        last = db.scalar(select(func.max(WorkPlan.route_sequence)).where(WorkPlan.company_id == company_id,
            WorkPlan.executive_id == person.id, WorkPlan.work_date == day, WorkPlan.status == 'planned')) or 0
        plan = WorkPlan(company_id=company_id, executive_id=person.id, customer_id=subject.id, title=f'Repeat order: {subject.name[:80]} / {product.code[:50]}',
            kind='repeat_order_call', work_date=day, route_sequence=last+1,
            notes=f"Expected reorder {prediction['expected_reorder_date']}; cycle {prediction['estimated_cycle_days']} days; last order {prediction['last_order_code']}.")
        db.add(plan); db.flush()
        db.add(m.RepeatReminder(company_id=company_id, profile_id=profile.id, source_order_id=prediction['last_order_id'],
            executive_id=person.id, work_plan_id=plan.id, expected_reorder_date=prediction['expected_reorder_date'], reminder_date=prediction['reminder_date']))
        created += 1; db.flush()
    if created or reassigned:
        db.add(AuditEvent(company_id=company_id, actor_id=actor.id if actor else None, action='sales.repeat.reminders_generated',
            entity_type='repeat-reminders', entity_id=str(company_id), after_data={'created': created, 'reassigned': reassigned}, request_id=str(uuid.uuid4())))
    db.flush()
    return {'created': created, 'reassigned': reassigned, 'evaluated_on': day}


def scheduled_sweep():
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        companies = list(db.scalars(select(Company.id).where(Company.is_active)))
    for company_id in companies:
        try:
            with SessionLocal() as db: generate(db, company_id); db.commit()
        except Exception:
            logger.warning('Repeat-order sweep failed for company %s; it will retry on the next interval.', company_id)



def on_delivery(db,order,user):
    if order.status not in ('delivered','closed') or not order.delivered_at:return {'state':'not_delivered'}
    on_confirmation(db,order,user)
    products=set(db.scalars(select(m.OrderLine.product_id).where(m.OrderLine.company_id==user.company_id,m.OrderLine.order_id==order.id)))
    forecasts=[]
    for profile in db.scalars(select(m.RepeatProfile).where(m.RepeatProfile.company_id==user.company_id,m.RepeatProfile.customer_id==order.customer_id,m.RepeatProfile.product_id.in_(products))):
        if not profile.last_delivery_at or profile.last_delivery_at<order.delivered_at:
            profile.last_delivery_at=order.delivered_at;profile.last_delivery_order_id=order.id;profile.version+=1
        forecasts.append({'product_id':str(profile.product_id),**forecast(db,profile,user.company_id)})
    generated=generate(db,user.company_id,user)
    return c.encode({'order_id':order.id,'forecasts':forecasts,'tasks':generated})
