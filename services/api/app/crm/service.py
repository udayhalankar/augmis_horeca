import hashlib
import json
import math
import re
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo
from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select
from app.core.security import fail
from app.db.models import Company, User, utcnow
from app.admin.models import CompanySettings
from app.masters import models as master
from app.masters.service import audit, check_version, company_record
from app.services.access import permission_codes
from . import models as m
from .registry import BY_KEY


def manager(user):
    return 'crm.manage' in permission_codes(user)


def lock_company(db, user):
    # Shared lock order with master/pricing writes also serializes idempotent commands.
    db.execute(select(Company.id).where(Company.id == user.company_id).with_for_update()).scalar_one()


def query_for(db, model, user):
    query = select(model).where(model.company_id == user.company_id)
    if not manager(user) and 'crm.all.view' not in permission_codes(user):
        if model == m.CustomerLocation:
            query = query.join(master.Customer, master.Customer.id == model.customer_id).where(master.Customer.sales_executive_id == user.id)
        elif model == m.SalesTarget:
            # Territory totals can expose other executives; field staff see personal targets only.
            query = query.where(model.scope == 'executive', model.executive_id == user.id)
        else:
            query = query.where(model.executive_id == user.id)
    return query


def get(db, model, ident, user):
    item = db.scalar(query_for(db, model, user).where(model.id == ident))
    if not item:
        fail(404, 'crm_not_found', 'This CRM record is unavailable.')
    return item


def executive(db, ident, user):
    item = company_record(db, User, ident, user.company_id)
    if not item.is_active or 'crm.write' not in permission_codes(item):
        fail(422, 'invalid_executive', 'Choose an active CRM executive.')
    return item


def target(db, prospect_id, customer_id, user, assigned=None, historical=False):
    if bool(prospect_id) == bool(customer_id):
        fail(422, 'invalid_target', 'Choose either a prospect or a customer.')
    if prospect_id:
        item = get(db, m.Prospect, prospect_id, user)
        if item.status in ('disqualified', 'converted') and not historical:
            fail(422, 'inactive_target', 'Choose an active prospect or its linked customer.')
        owner = item.executive_id
    else:
        item = company_record(db, master.Customer, customer_id, user.company_id)
        owner = item.sales_executive_id
        if not item.is_active or item.status == 'blocked':
            fail(422, 'inactive_target', 'The customer is inactive or blocked.')
        if not manager(user) and owner != user.id:
            fail(404, 'crm_not_found', 'This customer is unavailable.')
    if assigned and owner != assigned:
        fail(422, 'target_executive', 'The activity executive must match the prospect/customer assignment.')
    return item


def local_today(db, user):
    settings = db.get(CompanySettings, user.company_id)
    return utcnow().astimezone(ZoneInfo(settings.timezone if settings else 'Asia/Kolkata')).date()


def score(item):
    parts = {'contact': 20 if item.phone or item.email else 0, 'address': 10 if item.address else 0,
             'territory': 10 if item.territory_id else 0, 'contact_person': 10 if item.contact_name else 0,
             'interest': {'unknown': 0, 'low': 5, 'medium': 15, 'high': 25}[item.interest],
             'potential': 25 if item.monthly_potential >= 100000 else 15 if item.monthly_potential >= 25000 else 5 if item.monthly_potential > 0 else 0}
    return {'score': sum(parts.values()), 'score_breakdown': parts}


def normalized(value):
    return re.sub(r'[^\w]', '', value.casefold())


def duplicates(db, data, user, exclude=None, candidates=None):
    name, address = normalized(data.name), normalized(data.address)
    phone, email = re.sub(r'\D', '', data.phone), data.email.casefold()
    rows = candidates if candidates is not None else db.scalars(select(m.Prospect).where(m.Prospect.company_id == user.company_id))
    return [row for row in rows if row.id != exclude and (
        (phone and re.sub(r'\D', '', row.phone) == phone) or (email and row.email.casefold() == email)
        or (name == normalized(row.name) and address == normalized(row.address)))]


def output(db, resource, item, user):
    fields = resource.schema.model_fields
    values = {key: getattr(item, key) for key in fields if hasattr(item, key)}
    values['version'] = item.version
    facts = {}
    if resource.readonly:
        facts.update({column.name: getattr(item, column.name) for column in item.__table__.columns
                      if column.name not in ('company_id', 'executive_id', 'id', 'version', 'created_at', 'updated_at')})
    if isinstance(item, m.Prospect):
        facts.update(score(item), customer_id=item.customer_id, status=item.status, converted_at=item.converted_at)
    if isinstance(item, m.Sample):
        product = company_record(db, master.Product, item.product_id, user.company_id)
        uom = company_record(db, master.Uom, product.uom_id, user.company_id)
        facts.update(unit_cost=item.unit_cost, sample_cost=item.sample_cost, quantity_uom=uom.code, inventory_posted=False)
    if isinstance(item, m.Expense):
        settings = db.get(CompanySettings, user.company_id)
        facts.update(status=item.status, decision_by=item.decision_by, decision_at=item.decision_at,
                     decision_note=item.decision_note, currency=settings.currency if settings else 'INR')
    if isinstance(item, m.Attendance):
        facts['working_hours'] = round(((item.ended_at or utcnow()) - item.started_at).total_seconds() / 3600, 4)
    if isinstance(item, m.SalesTarget):
        facts.update(target_actuals(db, item, user))
    labels = {}
    references = {'executive_id': User, 'territory_id': master.Territory, 'customer_id': master.Customer,
                  'prospect_id': m.Prospect, 'product_id': master.Product, 'opportunity_id': m.Opportunity, 'decision_by': User}
    for key, model in references.items():
        ident = getattr(item, key, None)
        if ident:
            other = company_record(db, model, ident, user.company_id)
            labels[key] = str(getattr(other, 'name', None) or getattr(other, 'title', None) or getattr(other, 'full_name', ''))
    return jsonable_encoder({'id': item.id, 'values': values, 'facts': facts, 'labels': labels,
                             'created_at': item.created_at, 'updated_at': item.updated_at}, custom_encoder={Decimal: str})


def save(db, resource, data, user, request_id, ident=None, commit=True, duplicate_candidates=None):
    lock_company(db, user)
    if resource.manager_only and not manager(user):
        fail(403, 'permission_denied', 'CRM management access is required.')
    if resource.readonly:
        fail(405, 'command_required', 'Use the attendance or visit actions.')
    item = get(db, resource.model, ident, user) if ident else None
    if item:
        check_version(item, data.version)
    assigned = data.executive_id or (item.executive_id if item else user.id)
    if not manager(user) and assigned != user.id:
        fail(403, 'permission_denied', 'You can manage only your assigned activities.')
    executive(db, assigned, user)
    if item and assigned != item.executive_id and resource.key not in ('allocations', 'locations', 'targets', 'work-plans', 'opportunities'):
        fail(422, 'reassignment_required', 'Use prospect reassignment to preserve the activity history.')
    before = output(db, resource, item, user) if item else None
    values = data.model_dump(exclude={'version', 'executive_id'})
    if hasattr(data, 'territory_id') and data.territory_id:
        territory = company_record(db, master.Territory, data.territory_id, user.company_id)
        if not territory.is_active:
            fail(422, 'inactive_territory', 'Choose an active territory.')
        if not manager(user) and not db.scalar(select(m.TerritoryAllocation.id).where(
                m.TerritoryAllocation.company_id == user.company_id, m.TerritoryAllocation.is_active, m.TerritoryAllocation.territory_id == data.territory_id,
                m.TerritoryAllocation.executive_id == assigned)):
            fail(403, 'territory_not_allocated', 'Your manager must allocate this territory first.')
    if isinstance(data, BY_KEY['prospects'].schema):
        if item and item.status == 'converted':
            fail(409, 'prospect_converted', 'Update the linked customer in Master Data.')
        if duplicates(db, data, user, ident, duplicate_candidates):
            fail(409, 'duplicate_prospect', 'A prospect with the same phone, email or business/address already exists.')
        if not manager(user):
            for key in ('latitude', 'longitude'):
                if key in data.model_fields_set and getattr(data, key) != (getattr(item, key) if item else None):
                    fail(403, 'coordinates_manager_only', 'A manager must set the visit reference coordinates.')
                values.pop(key, None)
    if isinstance(data, (BY_KEY['work-plans'].schema, BY_KEY['opportunities'].schema, BY_KEY['samples'].schema)):
        subject = target(db, data.prospect_id, data.customer_id, user, assigned, historical=bool(item))
        if item and (item.prospect_id != data.prospect_id or item.customer_id != data.customer_id):
            fail(422, 'target_immutable', 'Create a new activity to change its prospect/customer.')
        if getattr(data, 'visit_id', None):
            visit = get(db, m.Visit, data.visit_id, user)
            if (visit.prospect_id, visit.customer_id, visit.executive_id) != (data.prospect_id, data.customer_id, assigned):
                fail(422, 'visit_target_mismatch', 'The visit must belong to the same target and executive.')
    if resource.key in ('prospects','locations') and getattr(data,'location_id',None):
        from app.operations.locations import selected
        pin=selected(db,user,data.location_id,coordinates_required=resource.key=='locations')
        if not manager(user):fail(403,'coordinates_manager_only','A manager must approve master location changes.')
        values['latitude'],values['longitude']=pin.latitude,pin.longitude
    if resource.key=='locations' and (values.get('latitude') is None or values.get('longitude') is None):
        fail(422,'location_required','Confirm a map pin for this customer location.')
    if resource.key == 'locations':
        customer = company_record(db, master.Customer, data.customer_id, user.company_id)
        if not customer.is_active:
            fail(422, 'inactive_customer', 'Choose an active customer.')
    if resource.key == 'work-plans':
        if data.kind == 'repeat_order_call' and not data.customer_id:
            fail(422, 'customer_required', 'Repeat-order calls require a customer.')
        if item and db.scalar(select(m.Visit.id).where(m.Visit.work_plan_id == item.id, m.Visit.ended_at.is_(None))):
            fail(409, 'visit_in_progress', 'Finish the linked visit first.')
    if resource.key == 'opportunities':
        if data.stage == 'won': values['probability'] = 100
        if data.stage == 'lost': values['probability'] = 0
    if resource.key == 'samples':
        product = company_record(db, master.Product, data.product_id, user.company_id)
        if not product.is_active and not item:
            fail(422, 'inactive_product', 'Choose an active product.')
        if item and (item.product_id != data.product_id or item.quantity != data.quantity):
            fail(422, 'sample_immutable', 'Sample product and issued quantity cannot change; add another sample.')
        uom = company_record(db, master.Uom, product.uom_id, user.company_id)
        if not item and data.quantity != data.quantity.quantize(Decimal(1).scaleb(-min(4, uom.decimal_places))):
            fail(422, 'sample_uom_precision', 'Use the product base UOM’s supported quantity precision.')
        values['unit_cost'] = item.unit_cost if item else product.standard_cost
        values['sample_cost'] = (values['unit_cost'] * data.quantity).quantize(Decimal('.0001'), rounding=ROUND_HALF_UP)
        if data.opportunity_id:
            opportunity = get(db, m.Opportunity, data.opportunity_id, user)
            same_target = (opportunity.prospect_id, opportunity.customer_id) == (data.prospect_id, data.customer_id)
            linked_customer = data.prospect_id and getattr(subject, 'customer_id', None) and opportunity.customer_id == subject.customer_id
            if opportunity.executive_id != assigned or not (same_target or linked_customer):
                fail(422, 'opportunity_target_mismatch', 'Choose an opportunity for the same target and executive.')
        if data.outcome == 'converted' and not data.opportunity_id:
            fail(422, 'conversion_evidence', 'Link an opportunity to record sample conversion.')
    if resource.key == 'expenses':
        if item and item.status not in ('draft', 'rejected'):
            fail(409, 'expense_locked', 'Submitted and approved expenses cannot be edited.')
        if data.expense_date > local_today(db, user):
            fail(422, 'future_expense', 'Expense date cannot be in the future.')
        if item: values.update(status='draft', decision_by=None, decision_at=None, decision_note='')
    if resource.key == 'targets':
        overlap = select(m.SalesTarget.id).where(m.SalesTarget.company_id == user.company_id,
            m.SalesTarget.scope == data.scope, m.SalesTarget.starts_on <= data.ends_on, m.SalesTarget.ends_on >= data.starts_on)
        overlap = overlap.where(m.SalesTarget.territory_id == data.territory_id) if data.scope == 'territory' else overlap.where(m.SalesTarget.executive_id == assigned)
        if ident: overlap = overlap.where(m.SalesTarget.id != ident)
        if db.scalar(overlap): fail(409, 'overlapping_target', 'A target for this scope already overlaps these dates.')
    if item:
        for key, value in values.items(): setattr(item, key, value)
        item.version += 1
    else:
        item = resource.model(company_id=user.company_id, executive_id=assigned, **values)
        db.add(item)
    db.flush()
    result = output(db, resource, item, user)
    audit(db, user, request_id, 'crm.' + resource.key + ('.updated' if ident else '.created'), resource.key, item.id, before, result)
    if commit: db.commit()
    return result


def policy(db, user):
    return db.get(m.CRMPolicy, user.company_id) or m.CRMPolicy(company_id=user.company_id,
        radius_metres=150, maximum_accuracy_metres=75, maximum_position_age_seconds=120, version=1)


def validate_position(db, position, user):
    settings = policy(db, user)
    age = (utcnow() - position.captured_at).total_seconds()
    if age < -15 or age > settings.maximum_position_age_seconds:
        fail(422, 'stale_position', 'Capture a fresh GPS position and try again.')
    if position.accuracy_metres > settings.maximum_accuracy_metres:
        fail(422, 'inaccurate_position', f'Your location is only accurate to ±{round(position.accuracy_metres)} m; the company limit is {settings.maximum_accuracy_metres} m. Use a phone with GPS outdoors, or ask a manager to adjust Visit settings.')
    return settings


def distance(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    value = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 6371000 * 2 * math.atan2(math.sqrt(min(1, value)), math.sqrt(max(0, 1 - value)))


def command(db, user, request_id, path, data, execute):
    lock_company(db, user)
    digest = hashlib.sha256((path + json.dumps(data.model_dump(mode='json'), sort_keys=True)).encode()).hexdigest()
    receipt = db.scalar(select(m.CommandReceipt).where(m.CommandReceipt.company_id == user.company_id,
        m.CommandReceipt.executive_id == user.id, m.CommandReceipt.command_id == data.command_id))
    if receipt:
        if receipt.fingerprint != digest:
            fail(409, 'command_conflict', 'This command ID was already used with different data.')
        return receipt.result
    result, entity, ident = execute()
    from app.approvals.service import sync as approval_sync
    approval_sync(db,user.company_id)
    result = jsonable_encoder(result, custom_encoder={Decimal: str})
    db.add(m.CommandReceipt(company_id=user.company_id, executive_id=user.id, command_id=data.command_id, fingerprint=digest, result=result))
    audit(db, user, request_id, 'crm.' + path, entity, ident, after=result)
    db.commit()
    return result


def start_day(db, user, data):
    if data.position:validate_position(db, data.position, user)
    if db.scalar(select(m.Attendance.id).where(m.Attendance.company_id == user.company_id, m.Attendance.executive_id == user.id,
            (m.Attendance.ended_at.is_(None)) | (m.Attendance.work_date == local_today(db, user)))):
        fail(409, 'day_already_started', 'Today is already recorded, or a previous day is still open.')
    item = m.Attendance(company_id=user.company_id, executive_id=user.id, work_date=local_today(db, user), start_position=data.position.model_dump(mode='json') if data.position else {'verification':'manual_unverified','reason':data.exception_reason})
    db.add(item); db.flush()
    if not data.position:location_exception(db,user,item.id,'attendance',data.exception_reason)
    return output(db, BY_KEY['attendance'], item, user), 'attendance', item.id


def end_day(db, user, data):
    if data.position:validate_position(db, data.position, user)
    item = db.scalar(select(m.Attendance).where(m.Attendance.company_id == user.company_id, m.Attendance.executive_id == user.id, m.Attendance.ended_at.is_(None)))
    if not item: fail(409, 'day_not_started', 'Start your day first.')
    if db.scalar(select(m.Visit.id).where(m.Visit.company_id == user.company_id, m.Visit.executive_id == user.id, m.Visit.ended_at.is_(None))):
        fail(409, 'visit_in_progress', 'Finish your current visit before ending the day.')
    item.ended_at = utcnow(); item.end_position = data.position.model_dump(mode='json') if data.position else {'verification':'manual_unverified','reason':data.exception_reason}; item.version += 1
    db.flush()
    if not data.position:location_exception(db,user,item.id,'attendance',data.exception_reason)
    return output(db, BY_KEY['attendance'], item, user), 'attendance', item.id


def start_visit(db, user, data):
    settings = validate_position(db, data.position, user) if data.position else policy(db,user)
    attendance = db.scalar(select(m.Attendance).where(m.Attendance.company_id == user.company_id, m.Attendance.executive_id == user.id,
        m.Attendance.ended_at.is_(None), m.Attendance.work_date == local_today(db, user)))
    if not attendance: fail(409, 'attendance_required', 'Start your day before checking in.')
    if db.scalar(select(m.Visit.id).where(m.Visit.company_id == user.company_id, m.Visit.executive_id == user.id, m.Visit.ended_at.is_(None))):
        fail(409, 'visit_in_progress', 'Finish your current visit first.')
    subject = target(db, data.prospect_id, data.customer_id, user, user.id)
    if data.work_plan_id:
        plan = get(db, m.WorkPlan, data.work_plan_id, user)
        if (plan.prospect_id, plan.customer_id, plan.executive_id) != (data.prospect_id, data.customer_id, user.id) or plan.status != 'planned' or plan.kind != 'visit' or plan.work_date != local_today(db, user):
            fail(422, 'invalid_work_plan', 'Choose today’s planned visit for the same target.')
    if data.prospect_id:
        lat, lon = subject.latitude, subject.longitude
    else:
        location = db.scalar(select(m.CustomerLocation).where(m.CustomerLocation.company_id == user.company_id, m.CustomerLocation.customer_id == data.customer_id))
        lat, lon = (location.latitude, location.longitude) if location else (None, None)
    if data.position and (lat is None or lon is None):
        fail(422, 'reference_location_missing', 'Ask your manager to set this prospect/customer’s reference coordinates.')
    metres = distance(lat, lon, data.position.latitude, data.position.longitude) if data.position else None
    if metres is not None and metres > settings.radius_metres:
        fail(422, 'outside_visit_radius', f'You are {round(metres)} m away; the allowed radius is {settings.radius_metres} m.')
    if data.planned_location_id:
        from app.operations.locations import selected
        selected(db,user,data.planned_location_id)
    item = m.Visit(company_id=user.company_id, executive_id=user.id, prospect_id=data.prospect_id, customer_id=data.customer_id,
        planned_location_id=data.planned_location_id,verification_status='gps_verified' if data.position else 'manual_unverified',
        attendance_id=attendance.id, work_plan_id=data.work_plan_id, position=data.position.model_dump(mode='json') if data.position else {'verification':'manual_unverified','reason':data.exception_reason},
        reference_latitude=lat, reference_longitude=lon, distance_metres=round(metres, 2) if metres is not None else None, radius_metres=settings.radius_metres)
    db.add(item); db.flush()
    if not data.position:location_exception(db,user,item.id,'visit',data.exception_reason)
    return output(db, BY_KEY['visits'], item, user), 'visits', item.id


def finish_visit(db, user, ident, data):
    item = get(db, m.Visit, ident, user)
    if item.executive_id != user.id: fail(403, 'own_visit_required', 'Only the visiting executive can finish this visit.')
    check_version(item, data.version)
    if item.ended_at: fail(409, 'visit_finished', 'This visit is already finished.')
    if data.follow_up_date and data.follow_up_date < local_today(db, user):
        fail(422, 'past_follow_up', 'Choose today or a future follow-up date.')
    item.ended_at = utcnow(); item.version += 1
    for key in ('notes', 'outcome', 'next_action', 'follow_up_date'): setattr(item, key, getattr(data, key))
    if item.work_plan_id:
        plan = company_record(db, m.WorkPlan, item.work_plan_id, user.company_id)
        plan.status = 'completed'; plan.version += 1
    if data.follow_up_date:
        seq = db.scalar(select(func.max(m.WorkPlan.route_sequence)).where(m.WorkPlan.company_id == user.company_id,
            m.WorkPlan.executive_id == user.id, m.WorkPlan.work_date == data.follow_up_date, m.WorkPlan.status == 'planned')) or 0
        db.add(m.WorkPlan(company_id=user.company_id, executive_id=user.id, prospect_id=item.prospect_id, customer_id=item.customer_id,
            title=data.next_action, kind='follow_up', work_date=data.follow_up_date, route_sequence=seq + 1))
    if item.prospect_id:
        prospect = company_record(db, m.Prospect, item.prospect_id, user.company_id)
        if prospect.status == 'new': prospect.status = 'contacted'; prospect.version += 1
    db.flush()
    return output(db, BY_KEY['visits'], item, user), 'visits', item.id


def visit_note(db, user, ident, data):
    item = get(db, m.Visit, ident, user)
    if item.executive_id != user.id: fail(403, 'own_visit_required', 'Only the visiting executive can update notes.')
    check_version(item, data.version)
    item.notes = data.notes; item.version += 1; db.flush()
    return output(db, BY_KEY['visits'], item, user), 'visits', item.id


from app.approvals.service import expense_bridge
@expense_bridge
def expense_decision(db, user, ident, data):
    item = get(db, m.Expense, ident, user)
    check_version(item, data.version)
    if data.action == 'submit':
        if item.executive_id != user.id: fail(403, 'own_expense_required', 'Only the claimant can submit this expense.')
        if item.status not in ('draft', 'rejected'): fail(409, 'expense_transition', 'This expense cannot be submitted.')
        item.status = 'submitted'; item.decision_by = None; item.decision_at = None; item.decision_note = ''
    else:
        if 'crm.expenses.approve' not in permission_codes(user): fail(403, 'permission_denied', 'Expense approval permission is required.')
        if item.executive_id == user.id: fail(403, 'self_approval', 'Another manager must review your own expense.')
        if item.status != 'submitted': fail(409, 'expense_transition', 'Only submitted expenses can be reviewed.')
        if data.action == 'reject' and not data.note: fail(422, 'rejection_reason_required', 'Enter a rejection reason.')
        item.status = 'approved' if data.action == 'approve' else 'rejected'
        item.decision_by = user.id; item.decision_at = utcnow(); item.decision_note = data.note
    item.version += 1; db.flush()
    return output(db, BY_KEY['expenses'], item, user), 'expenses', item.id


def convert(db, user, ident, data):
    item = get(db, m.Prospect, ident, user)
    check_version(item, data.version)
    if item.status == 'converted': fail(409, 'prospect_converted', 'This prospect is already linked to a customer.')
    customer = target(db, None, data.customer_id, user, item.executive_id)
    if item.territory_id and customer.territory_id != item.territory_id:
        fail(422, 'conversion_territory_mismatch', 'Use the same territory on the prospect and customer before conversion.')
    if db.scalar(select(m.Prospect.id).where(m.Prospect.company_id == user.company_id, m.Prospect.customer_id == customer.id)):
        fail(409, 'customer_already_linked', 'This customer is already linked to a converted prospect.')
    if db.scalar(select(m.Visit.id).where(m.Visit.company_id == user.company_id, m.Visit.prospect_id == item.id, m.Visit.ended_at.is_(None))):
        fail(409, 'visit_in_progress', 'Finish this prospect’s visit before conversion.')
    item.customer_id = customer.id; item.converted_at = utcnow(); item.status = 'converted'; item.version += 1
    # Move future activities/opportunities onto the canonical customer, preserving completed history.
    for model, condition in [(m.WorkPlan, m.WorkPlan.status == 'planned'), (m.Opportunity, m.Opportunity.stage.notin_(['won', 'lost']))]:
        for activity in db.scalars(select(model).where(model.company_id == user.company_id, model.prospect_id == item.id, condition)):
            activity.prospect_id = None; activity.customer_id = customer.id; activity.version += 1
    db.flush()
    return output(db, BY_KEY['prospects'], item, user), 'prospects', item.id


def target_actuals(db, item, user):
    visits = select(m.Visit).where(m.Visit.company_id == user.company_id, m.Visit.ended_at.is_not(None))
    prospects = select(m.Prospect).where(m.Prospect.company_id == user.company_id, m.Prospect.converted_at.is_not(None))
    if item.scope == 'executive':
        visits = visits.where(m.Visit.executive_id == item.executive_id)
        prospects = prospects.where(m.Prospect.executive_id == item.executive_id)
    else:
        visits = visits.outerjoin(m.Prospect, m.Visit.prospect_id == m.Prospect.id).outerjoin(master.Customer, m.Visit.customer_id == master.Customer.id).where(
            (m.Prospect.territory_id == item.territory_id) | (master.Customer.territory_id == item.territory_id))
        prospects = prospects.where(m.Prospect.territory_id == item.territory_id)
    settings = db.get(CompanySettings, user.company_id)
    timezone = ZoneInfo(settings.timezone if settings else 'Asia/Kolkata')
    return {'visits_achieved': sum(item.starts_on <= v.started_at.astimezone(timezone).date() <= item.ends_on for v in db.scalars(visits)),
            'new_accounts_achieved': sum(item.starts_on <= p.converted_at.astimezone(timezone).date() <= item.ends_on and is_new_account(db, p, user) for p in db.scalars(prospects)),
            'sales_achieved': None, 'collections_achieved': None,
            'financial_actuals_status': 'Awaiting posted sales invoices and receipts in the Sales/Finance milestones.'}



def is_new_account(db, prospect, user):
    if not prospect.customer_id or not prospect.converted_at:
        return False
    customer = company_record(db, master.Customer, prospect.customer_id, user.company_id)
    return customer.created_at >= prospect.created_at





def location_exception(db,user,ident,kind,reason):
    from app.work.service import integration_task
    return integration_task(db,user,'crm-location-exception:'+str(ident),
        'Review unverified '+kind+' location',
        'Manual/unverified '+kind+' evidence from '+user.full_name+'. Reason: '+reason+'. A selected pin is not GPS proof. Review the source; completing this task does not retroactively verify GPS.',
        path='/crm',permission='crm.manage')


def nearby(db, user, position, limit=5, search_metres=2000):
    """Assigned prospects/customers near a fresh GPS fix, nearest first. `within_radius` means check-in will be accepted."""
    settings = validate_position(db, position, user)
    found = []
    prospects = select(m.Prospect).where(m.Prospect.company_id == user.company_id, m.Prospect.executive_id == user.id,
        m.Prospect.latitude.is_not(None), m.Prospect.longitude.is_not(None), m.Prospect.status.notin_(('disqualified', 'converted')))
    for p in db.scalars(prospects):
        found.append(('prospect', p.id, p.name, p.address or '', distance(p.latitude, p.longitude, position.latitude, position.longitude)))
    customers = select(m.CustomerLocation, master.Customer).join(master.Customer, master.Customer.id == m.CustomerLocation.customer_id).where(
        m.CustomerLocation.company_id == user.company_id, master.Customer.sales_executive_id == user.id, master.Customer.is_active, master.Customer.status != 'blocked')
    for loc, customer in db.execute(customers):
        found.append(('customer', customer.id, customer.name, ', '.join(v for v in [(customer.billing_address or {}).get('city'), (customer.billing_address or {}).get('state')] if v),
            distance(loc.latitude, loc.longitude, position.latitude, position.longitude)))
    found.sort(key=lambda r: r[4])
    matches = [{'kind': k, 'id': i, 'name': n, 'place': a, 'distance_metres': round(d), 'within_radius': d <= settings.radius_metres}
        for k, i, n, a, d in found if d <= max(search_metres, settings.radius_metres)][:limit]
    return {'radius_metres': settings.radius_metres, 'accuracy_metres': round(position.accuracy_metres), 'matches': matches}
