"""BIDNET rules. Auctions, bids, award approval and the purchase order stay in app.auctions; this adds the buyer's
weighted scoring, contracts (versions, staged approval, supplier acceptance), clarifications and disputes with reply
deadlines, approval chains and the buyer team."""
import uuid
from datetime import date, timedelta
from decimal import Decimal as D, ROUND_HALF_UP
from types import SimpleNamespace
from sqlalchemy import select, func
from app.core.security import fail
from app.db.models import Company, User, utcnow
from app.masters import models as master
from app.masters.service import check_version, company_record
from app.procurement import models as pm
from app.auctions import models as am, awards as aw
from app.sales import common as c
from . import models as m, compliance as cp, rules as rl, commitment as cm

# ---- Team, roles and duties ---------------------------------------------------------------------------------

LANES = ('Procurement', 'Manager', 'Legal', 'Finance', 'Custom')
DUTIES = {'create': 'Create / edit auctions', 'invite': 'Invite suppliers', 'live': 'View live bids', 'evaluate': 'Evaluate suppliers',
          'recommend': 'Recommend award', 'draft': 'Draft PO / contract', 'approve': 'Approve contracts', 'answer': 'Answer clarifications'}
DEFAULT_ROLES = {
    'Procurement lead': ['create', 'invite', 'live', 'evaluate', 'recommend', 'draft', 'answer'],
    'Procurement buyer': ['create', 'invite', 'live', 'draft', 'answer'],
    'Category manager': ['live', 'evaluate', 'recommend', 'answer'],
    'Legal reviewer': ['approve', 'answer'],
    'Finance approver': ['live', 'approve'],
}


def money(value): return D(value).quantize(D('.01'), rounding=ROUND_HALF_UP)
def files_out(items): return [{k: d[k] for k in ('id', 'filename', 'size')} for d in items or []]
def name_of(db, ident): return db.get(User, ident).full_name if ident else None


def roles(db, user):
    rows = {r.role: r for r in db.scalars(select(m.RolePermissions).where(m.RolePermissions.company_id == user.company_id))}
    out = {k: list(v) for k, v in DEFAULT_ROLES.items()}
    for role, row in rows.items(): out[role] = list(row.permissions)
    return out, rows


def membership(db, user):
    return db.scalar(select(m.TeamMember).where(m.TeamMember.company_id == user.company_id, m.TeamMember.user_id == user.id))


def require_duty(db, user, duty):
    """System permissions decide who may use BIDNET at all. Once the company has set up its BIDNET team, the
    member's BIDNET role also has to allow the action. Before any team exists only system permissions apply."""
    team = db.scalar(select(func.count()).select_from(m.TeamMember).where(m.TeamMember.company_id == user.company_id, m.TeamMember.is_active))
    if not team: return
    member = membership(db, user)
    if not member or not member.is_active: fail(403, 'bidnet_not_in_team', 'You are not an active member of the BIDNET team. Ask an administrator to add you.')
    if duty not in roles(db, user)[0].get(member.role, []):
        fail(403, 'bidnet_duty', f'Your BIDNET role ({member.role}) does not allow: {DUTIES[duty]}.')


def team_view(db, user):
    allowed, _ = roles(db, user)
    members = db.scalars(select(m.TeamMember).where(m.TeamMember.company_id == user.company_id).order_by(m.TeamMember.created_at))
    people = db.scalars(select(User).where(User.company_id == user.company_id, User.is_active).order_by(User.full_name))
    supplier_users = set(db.scalars(select(pm.SupplierAccess.user_id).where(pm.SupplierAccess.company_id == user.company_id)))
    return c.encode({'members': [{'id': r.id, 'user_id': r.user_id, 'name': name_of(db, r.user_id), 'role': r.role, 'lane': r.lane, 'duty': r.duty,
                                  'approval_limit': r.approval_limit, 'is_active': r.is_active, 'version': r.version} for r in members],
                     'roles': allowed, 'duties': DUTIES, 'lanes': LANES,
                     'users': [{'id': p.id, 'name': p.full_name} for p in people if p.id not in supplier_users],
                     'can_manage': c.permitted(user, 'auctions.manage')})


def check_member(data):
    if data.lane not in LANES: fail(422, 'bidnet_lane', 'Choose a lane: ' + ', '.join(LANES) + '.')
    if data.approval_limit < 0: fail(422, 'bidnet_limit', 'The approval limit cannot be negative.')


def add_member(db, data, user):
    check_member(data)
    person = company_record(db, User, data.user_id, user.company_id)
    if db.scalar(select(pm.SupplierAccess.id).where(pm.SupplierAccess.user_id == person.id)): fail(422, 'bidnet_member_supplier', 'Supplier users cannot join the buyer team.')
    if data.role not in roles(db, user)[0]: fail(422, 'bidnet_role', 'Choose one of the BIDNET roles.')
    if db.scalar(select(m.TeamMember.id).where(m.TeamMember.company_id == user.company_id, m.TeamMember.user_id == person.id)):
        fail(409, 'bidnet_member_exists', f'{person.full_name} is already in the team.')
    db.add(m.TeamMember(company_id=user.company_id, user_id=person.id, role=data.role, lane=data.lane, duty=data.duty.strip(), approval_limit=money(data.approval_limit)))
    db.flush()


def edit_member(db, ident, data, user):
    row = company_record(db, m.TeamMember, ident, user.company_id, lock=True)
    check_version(row, data.version); check_member(data)
    if data.role not in roles(db, user)[0]: fail(422, 'bidnet_role', 'Choose one of the BIDNET roles.')
    row.role, row.lane, row.duty, row.approval_limit, row.is_active = data.role, data.lane, data.duty.strip(), money(data.approval_limit), data.is_active
    row.version += 1; db.flush()


def save_roles(db, data, user):
    _, rows = roles(db, user)
    for role, granted in data.roles.items():
        role = role.strip()
        if not role or len(role) > 60: fail(422, 'bidnet_role', 'Role names must be 1 to 60 characters.')
        if any(g not in DUTIES for g in granted): fail(422, 'bidnet_duty', 'Unknown permission.')
        granted = [k for k in DUTIES if k in granted]
        if role in rows:
            if rows[role].permissions != granted: rows[role].permissions = granted; rows[role].version += 1
        else: db.add(m.RolePermissions(company_id=user.company_id, role=role, permissions=granted))
    db.flush()


# ---- Approval chains ----------------------------------------------------------------------------------------

STEP_DEFAULTS = {'assignee_id': None, 'mandatory': False, 'rule': 'all', 'min_approvals': 0}
DEFAULT_CHAIN = {'id': None, 'name': 'Default chain', 'match': 'all', 'conditions': [], 'priority': 1000, 'is_active': True,
                 'steps': [{'name': 'Procurement review', 'lane': 'Procurement', 'kind': 'review', 'parallel': False, **STEP_DEFAULTS},
                           {'name': 'Manager approval', 'lane': 'Manager', 'kind': 'approval', 'parallel': False, **STEP_DEFAULTS}]}
FIELDS = {'amount': ('>=', '<'), 'category': ('in', 'not_in'), 'region': ('is', 'is_not'), 'payment_terms_changed': ('is',)}
STATE_REGION = {**dict.fromkeys(['delhi', 'haryana', 'punjab', 'chandigarh', 'himachal pradesh', 'jammu and kashmir', 'ladakh', 'uttarakhand', 'uttar pradesh', 'rajasthan'], 'North'),
                **dict.fromkeys(['karnataka', 'kerala', 'tamil nadu', 'andhra pradesh', 'telangana', 'puducherry', 'lakshadweep'], 'South'),
                **dict.fromkeys(['west bengal', 'odisha', 'bihar', 'jharkhand', 'assam', 'sikkim', 'meghalaya', 'tripura', 'mizoram', 'manipur', 'nagaland', 'arunachal pradesh', 'andaman and nicobar islands'], 'East'),
                **dict.fromkeys(['maharashtra', 'gujarat', 'goa', 'madhya pradesh', 'chhattisgarh', 'dadra and nagar haveli and daman and diu'], 'West')}
CITY_REGION = {**dict.fromkeys(['mumbai', 'pune', 'thane', 'nagpur', 'ahmedabad', 'surat', 'vadodara', 'goa', 'indore', 'bhopal', 'bhiwandi', 'nashik'], 'West'),
               **dict.fromkeys(['bengaluru', 'bangalore', 'chennai', 'hyderabad', 'kochi', 'coimbatore', 'mysuru', 'visakhapatnam'], 'South'),
               **dict.fromkeys(['delhi', 'new delhi', 'noida', 'gurgaon', 'gurugram', 'jaipur', 'lucknow', 'chandigarh', 'agra', 'dehradun'], 'North'),
               **dict.fromkeys(['kolkata', 'bhubaneswar', 'patna', 'guwahati', 'ranchi'], 'East')}


def active_member(db, company_id, user_id):
    return db.scalar(select(m.TeamMember).where(m.TeamMember.company_id == company_id, m.TeamMember.user_id == user_id, m.TeamMember.is_active))


def check_chain(db, data, user):
    """Each step is decided by anyone in its lane, or only by the named person. Parallel steps next to each other form
    a stage; the stage's rule (taken from its first step) is all must approve, or at least N; a mandatory step must
    approve whatever the rule."""
    if not data.name.strip(): fail(422, 'bidnet_chain_name', 'Give the chain a name.')
    if not data.steps: fail(422, 'bidnet_chain_steps', 'A chain needs at least one step.')
    for step in data.steps:
        if not step.name.strip() or step.lane not in LANES or step.kind not in ('review', 'approval'):
            fail(422, 'bidnet_chain_step', 'Each step needs a name, a lane (' + ', '.join(LANES) + ') and a kind (review or approval).')
        if step.assignee_id:
            member = active_member(db, user.company_id, step.assignee_id)
            if not member: fail(422, 'bidnet_chain_assignee', f'The approver named on “{step.name}” is not an active BIDNET team member.')
            if step.lane != 'Custom' and member.lane != step.lane:
                fail(422, 'bidnet_chain_assignee', f'{name_of(db, step.assignee_id)} is in the {member.lane} lane, not {step.lane}. Pick the Custom lane to name anyone.')
        elif step.lane == 'Custom':
            fail(422, 'bidnet_chain_assignee', f'Custom-lane step “{step.name}” needs a named approver.')
    for stage in stages([x.model_dump() for x in data.steps]):
        rule, need = stage[0]['rule'], stage[0]['min_approvals']
        if rule not in ('all', 'min'): fail(422, 'bidnet_chain_rule', 'A stage rule is “all must approve” or “at least N must approve”.')
        if rule == 'min' and not 1 <= need <= len(stage):
            fail(422, 'bidnet_chain_rule', f'“At least N” for the stage starting with “{stage[0]["name"]}” must be between 1 and {len(stage)}.')
        if rule == 'min' and sum(1 for x in stage if x['mandatory']) > need:
            fail(422, 'bidnet_chain_rule', f'The stage starting with “{stage[0]["name"]}” has more mandatory steps than its minimum; raise the minimum.')
    for cond in data.conditions:
        if cond.op not in FIELDS.get(cond.field, ()): fail(422, 'bidnet_chain_condition', f'Unsupported condition: {cond.field} {cond.op}.')
        if cond.field == 'amount':
            try: D(cond.value)
            except Exception: fail(422, 'bidnet_chain_condition', 'Amount conditions need a number.')
        if cond.field == 'payment_terms_changed' and cond.value not in ('true', 'false'): fail(422, 'bidnet_chain_condition', 'Use yes or no.')


def chain_out(row):
    return c.encode({'id': row.id, 'name': row.name, 'match': row.match, 'steps': [{**STEP_DEFAULTS, **x} for x in row.steps], 'conditions': row.conditions, 'priority': row.priority,
                     'is_active': row.is_active, 'version': row.version})


def chains(db, user):
    rows = db.scalars(select(m.ApprovalChain).where(m.ApprovalChain.company_id == user.company_id).order_by(m.ApprovalChain.priority, m.ApprovalChain.created_at))
    return {'items': [chain_out(r) for r in rows], 'default': DEFAULT_CHAIN, 'lanes': LANES, 'can_manage': c.permitted(user, 'auctions.manage')}


def save_chain(db, data, user, ident=None):
    check_chain(db, data, user)
    steps = []
    for stage in stages([x.model_dump(mode='json') for x in data.steps]):
        for x in stage:  # every step of a stage carries the stage's rule
            steps.append({**x, 'name': x['name'].strip(), 'rule': stage[0]['rule'], 'min_approvals': stage[0]['min_approvals'] if stage[0]['rule'] == 'min' else 0})
    values = dict(name=data.name.strip(), match=data.match, steps=steps, conditions=[x.model_dump() for x in data.conditions],
                  priority=data.priority, is_active=data.is_active, updated_by=user.id)
    if ident:
        row = company_record(db, m.ApprovalChain, ident, user.company_id, lock=True); check_version(row, data.version)
        for k, v in values.items(): setattr(row, k, v)
        row.version += 1
    else:
        row = m.ApprovalChain(company_id=user.company_id, **values); db.add(row)
    db.flush()
    return chain_out(row)


def holds(cond, facts):
    if cond['field'] == 'amount':
        value = D(cond['value']); return facts['amount'] >= value if cond['op'] == '>=' else facts['amount'] < value
    if cond['field'] == 'category':
        wanted = {x.strip().lower() for x in cond['value'].split(',') if x.strip()}
        has = bool(wanted & {x.lower() for x in facts['categories']})
        return has if cond['op'] == 'in' else not has
    if cond['field'] == 'region':
        same = facts['region'].lower() == cond['value'].strip().lower(); return same if cond['op'] == 'is' else not same
    return str(facts['payment_terms_changed']).lower() == cond['value']


def pick_chain(db, user, facts):
    for row in db.scalars(select(m.ApprovalChain).where(m.ApprovalChain.company_id == user.company_id, m.ApprovalChain.is_active)
                          .order_by(m.ApprovalChain.priority, m.ApprovalChain.created_at)):
        tests = [holds(x, facts) for x in row.conditions]
        if not tests or (all(tests) if row.match == 'all' else any(tests)): return chain_out(row)
    return DEFAULT_CHAIN


def stages(steps):
    """Steps marked parallel next to each other form one stage."""
    out, previous = [], False
    for step in steps:
        step = {**STEP_DEFAULTS, **step}
        if step['parallel'] and previous and out: out[-1].append(step)
        else: out.append([step])
        previous = step['parallel']
    return out


# ---- Scoring ------------------------------------------------------------------------------------------------

CRITERIA = ('price', 'technical', 'commercial', 'delivery')
DEFAULT_WEIGHTS = {'price': 50, 'technical': 25, 'commercial': 15, 'delivery': 10}
SCORE_FIELDS = ('technical', 'commercial', 'delivery')
TEXT_FIELDS = ('payment', 'freight', 'warranty', 'certifications', 'deviations', 'risk')


def starting_price(item): return sum((D(lot['starting_price']) for lot in item.config.get('lots', [])), D(0))


def supplier_city(supplier):
    address = supplier.address or {}
    return address.get('city') or address.get('town') or ''


def scorecard_row(db, item):
    return db.scalar(select(m.Scorecard).where(m.Scorecard.auction_id == item.id, m.Scorecard.revision == item.revision))


def rank(offers, weights, scores, rules=None, checks=None, deviation_points=0):
    """Weighted score per eligible offer. A supplier failing a required compliance check loses the policy's penalty
    points (never below zero) or, under the exclusion policy, is listed last and cannot be awarded."""
    rules, checks = rules or cp.DEFAULT, checks or {}
    total_weight = sum(weights.values())
    eligible = [o for o in offers if o['eligible']]
    lowest = min((D(o['net_total']) for o in eligible), default=None)
    out = []
    for o in eligible:
        given = scores.get(o['supplier_id'], {})
        parts = {'price': float(lowest / D(o['net_total']) * 100) if lowest else 0.0}
        for key in SCORE_FIELDS: parts[key] = float(given.get(key) or 0)
        base = sum(parts[k] * weights[k] for k in CRITERIA) / total_weight if total_weight else 0.0
        passed = checks.get(o['supplier_id'], {}).get('passed', True)
        penalty = 0 if passed or rules['mode'] != 'penalty' else rules['penalty']
        deviation = int(deviation_points) * int((o.get('deviations') or {}).get('count', 0))
        out.append({**o, 'parts': parts, 'base_score': round(base, 2), 'penalty': penalty + deviation, 'compliance_penalty': penalty, 'deviation_penalty': deviation,
                    'score': round(max(0.0, base - penalty - deviation), 2),
                    'compliant': passed, 'excluded': not passed and rules['mode'] == 'exclude', 'entered': given})
    out.sort(key=lambda r: (r['excluded'], -r['score'], D(r['net_total'])))
    return out


def scorecard(db, item, user):
    view = aw.comparison(db, item, user)
    row = scorecard_row(db, item)
    weights = row.weights if row else DEFAULT_WEIGHTS
    scores = row.scores if row else {}
    for offer in view['offers']:
        supplier = db.get(master.Supplier, uuid.UUID(offer['supplier_id']))
        offer['city'] = supplier_city(supplier)
        lines = []
        for lot in (offer.get('commercial') or {}).get('lots', []):
            for line in lot['lines']:
                lines.append({'item': line.get('product') or line.get('description') or '', 'qty': line['quantity'], 'uom': line.get('uom', ''), 'unit': line['unit_price']})
        offer['lines'] = lines
    frozen = (row.compliance or {}) if row else {}
    rules = frozen.get('policy') or cp.policy(db, item.company_id)
    checks = frozen.get('results') or {o['supplier_id']: cp.check(db, item, o['supplier_id'], rules) for o in view['offers'] if o['eligible']}
    for offer in view['offers']:
        offer['compliance'] = checks.get(offer['supplier_id'])
        offer['deviations'] = cm.summary(db, item.company_id, offer['supplier_id'])
    points = int(rl.for_auction(db, item)['deviation_penalty'])
    ranked = rank(view['offers'], weights, scores, rules, checks, points)
    return c.encode({'auction': {'id': item.id, 'code': item.code, 'title': item.title, 'status': item.status, 'version': item.version,
                                 'revision': item.revision, 'starting_price': starting_price(item)},
                     'offers': view['offers'], 'ranked': ranked, 'deviation_points': points, 'compliance_policy': {**rules, 'labels': cp.CHECKS, 'frozen': bool(frozen)}, 'awards': view['awards'], 'issue': view['issue'], 'can_recommend': view['can_recommend'],
                     'scorecard': {'weights': weights, 'scores': scores, 'selected_bid_id': row.selected_bid_id if row else None,
                                   'comment': row.comment if row else '', 'award_id': row.award_id if row else None,
                                   'updated_by': name_of(db, row.updated_by) if row else None, 'version': row.version if row else 0}})


def check_scores(data, offers):
    if set(data.weights) != set(CRITERIA) or any(v < 0 or v > 100 for v in data.weights.values()):
        fail(422, 'bidnet_weights', 'Give a weight from 0 to 100 for price, technical, commercial and delivery.')
    known = {o['supplier_id'] for o in offers}
    clean = {}
    for supplier_id, entry in data.scores.items():
        if supplier_id not in known: fail(422, 'bidnet_score_supplier', 'Scores can only be given to suppliers who bid in this auction.')
        item = {}
        for key in SCORE_FIELDS:
            value = entry.get(key)
            if value in (None, ''): continue
            try: value = float(value)
            except (TypeError, ValueError): fail(422, 'bidnet_score', 'Scores must be numbers from 0 to 100.')
            if not 0 <= value <= 100: fail(422, 'bidnet_score', 'Scores must be numbers from 0 to 100.')
            item[key] = value
        if entry.get('lead_days') not in (None, ''):
            try: item['lead_days'] = int(entry['lead_days'])
            except (TypeError, ValueError): fail(422, 'bidnet_score', 'Lead time must be a whole number of days.')
        for key in TEXT_FIELDS:
            if entry.get(key): item[key] = str(entry[key])[:500]
        clean[supplier_id] = item
    return clean


def save_scorecard(db, item, data, user):
    require_duty(db, user, 'evaluate')
    view = aw.comparison(db, item, user)
    scores = check_scores(data, view['offers'])
    if data.selected_bid_id and str(data.selected_bid_id) not in {o['bid_id'] for o in view['offers'] if o['eligible']}:
        fail(422, 'bidnet_selected_bid', 'Choose the latest bid of an eligible supplier.')
    row = scorecard_row(db, item)
    if row:
        check_version(row, data.version)
        if row.award_id: fail(409, 'bidnet_scorecard_submitted', 'This evaluation was already sent for award approval.')
    else:
        if data.version not in (0, None): fail(409, 'edit_conflict', 'This record changed since you opened it. Reload it before saving again.')
        row = m.Scorecard(company_id=item.company_id, auction_id=item.id, revision=item.revision, weights={}, updated_by=user.id, version=0)
        db.add(row)
    row.weights = {k: int(data.weights[k]) for k in CRITERIA}; row.scores = scores
    row.selected_bid_id = data.selected_bid_id; row.comment = data.comment.strip(); row.updated_by = user.id; row.version += 1
    db.flush()
    return scorecard(db, item, user)


def submit_scorecard(db, item, data, user):
    require_duty(db, user, 'recommend')
    result = save_scorecard(db, item, data, user)
    row = scorecard_row(db, item)
    if sum(row.weights.values()) != 100: fail(422, 'bidnet_weights_total', 'Weights must add up to exactly 100% before the award is sent for approval.')
    if not row.selected_bid_id: fail(422, 'bidnet_selected_bid', 'Choose the supplier to recommend.')
    ranked = result['ranked']
    top = ranked[0] if ranked else None
    chosen = next((r for r in ranked if r['bid_id'] == str(row.selected_bid_id)), None)
    if not chosen: fail(422, 'bidnet_selected_bid', 'Choose the latest bid of an eligible supplier.')
    if chosen['excluded']:
        fail(422, 'bidnet_not_compliant', f"{chosen['supplier']} fails required compliance checks ({', '.join(chosen['compliance']['failed'])}) and cannot be awarded under the company policy.")
    if not chosen['compliant'] and len(row.comment) < 10:
        fail(422, 'bidnet_comment', f"{chosen['supplier']} fails required compliance checks ({', '.join(chosen['compliance']['failed'])}). Explain in at least 10 characters why you still recommend it.")
    if top and chosen['bid_id'] != top['bid_id'] and len(row.comment) < 10:
        fail(422, 'bidnet_comment', 'Explain in at least 10 characters why you are not recommending the top-scored supplier.')
    justification = row.comment or f"Top weighted score {chosen['score']:.1f} (price {row.weights['price']}%, technical {row.weights['technical']}%, commercial {row.weights['commercial']}%, delivery {row.weights['delivery']}%)."
    if not chosen['compliant']: justification += f" Compliance not met: {', '.join(chosen['compliance']['failed'])}."
    award = aw.recommend(db, item, SimpleNamespace(version=item.version, bid_id=row.selected_bid_id, justification=justification), user)
    rules = result['compliance_policy']
    row.compliance = c.encode({'policy': {k: rules[k] for k in ('checks', 'mode', 'penalty')}, 'checked_at': utcnow(),
                               'results': {o['supplier_id']: o['compliance'] for o in result['offers'] if o.get('compliance')}})
    row.award_id = uuid.UUID(str(award['id'])); row.version += 1
    db.flush()
    return scorecard(db, item, user)


# ---- Contracts ----------------------------------------------------------------------------------------------

def next_code(db, model, user, prefix, width=4, where=()):
    year = utcnow().year
    start = f'{prefix}-{year}-'
    count = db.scalar(select(func.count()).select_from(model).where(model.company_id == user.company_id, model.code.like(start + '%'), *where)) or 0
    return f'{start}{count + 1:0{width}d}'


BID_COMMITMENT = ('The winning bid is binding: it is a firm offer, valid for {days} days after bidding closes (until {until}). '
                  'Not accepting a won award is recorded against the supplier.')
DOC_TYPES = {'po': 'Purchase order', 'contract': 'Supply contract', 'framework': 'Framework agreement'}
DELIVERY_TERMS = ('FOR destination', 'FOR origin', 'DDP', 'DAP', 'EXW', 'FOB')
MAX_EXTRAS = 50


def counted(line):
    """Awarded lines always count. An extra item counts only once the supplier quoted it and the buyer accepted the quote."""
    return not line.get('extra') or line.get('quote_state') == 'accepted'


def price_lines(lines):
    """Recalculate amounts from quantities and unit prices (GST per line). Returns lines, net, tax of counted lines."""
    out, net, tax = [], D(0), D(0)
    for line in lines:
        if not counted(line):
            out.append({**line, 'net_amount': '0', 'tax_amount': '0'}); continue
        value = money(D(line['quantity']) * D(line['unit_price']))
        gst = money(value * D(line['tax_rate']) / 100)
        out.append({**line, 'net_amount': str(value), 'tax_amount': str(gst)}); net += value; tax += gst
    return out, net, tax


def totals(lines, terms):
    priced, net, tax = price_lines(lines)
    charges = D(terms.get('freight') or 0) + D(terms.get('other_charges') or 0)
    charges_tax = money(charges * D(terms['charges_tax_rate']) / 100)
    return priced, net + charges, tax + charges_tax


def address_text(value):
    if isinstance(value, dict):
        return ', '.join(str(value[k]) for k in ('line1', 'line2', 'city', 'state', 'pincode', 'postal_code') if value.get(k))
    return str(value or '')


def parties(db, company_id, supplier_id):
    """Snapshot of both parties' legal and tax details as they stood when the draft was saved."""
    from app.admin.models import CompanySettings
    settings = db.get(CompanySettings, company_id); company = db.get(Company, company_id); supplier = db.get(master.Supplier, supplier_id)
    return {'buyer': {'name': (settings.legal_name if settings and settings.legal_name else company.name), 'gstin': settings.gstin if settings else '',
                      'pan': settings.pan if settings else '', 'address': address_text(settings.address if settings else {}),
                      'email': settings.email if settings else '', 'phone': settings.phone if settings else ''},
            'supplier': {'name': supplier.legal_name or supplier.name, 'gstin': supplier.gstin or '', 'pan': supplier.pan or '', 'address': address_text(supplier.address),
                         'contact': supplier.contact_name or '', 'email': supplier.email or '', 'phone': supplier.phone or ''}}


def split_value(lines):
    awarded = sum((D(l['net_amount']) for l in lines if not l.get('extra')), D(0))
    extra = sum((D(l['net_amount']) for l in lines if l.get('extra') and counted(l)), D(0))
    return awarded, extra


def bid_value(lines):
    """Value of the awarded items at the bid quantities and prices: the base for the cap on extras."""
    return sum((money(D(l.get('bid_quantity', l['quantity'])) * D(l['unit_price'])) for l in lines if not l.get('extra')), D(0))


def extras_check(db, row, lines):
    """Accepted extras must stay within the company cap (a % of the awarded items' bid value)."""
    rules = cm.rules_of(db, row)
    cap = money(bid_value(lines) * D(str(rules['extras_cap'])) / 100)
    _, extra = split_value(lines)
    if extra > cap:
        fail(422, 'bidnet_extras_cap', f"Accepted extra items come to ₹{extra:,.2f}, above the cap of ₹{cap:,.2f} ({rules['extras_cap']}% of the awarded items). Drop or reduce extras.")
    return cap


def po_of(db, row, lock=False):
    if not row.purchase_order_id: return None
    query = select(pm.Document).where(pm.Document.id == row.purchase_order_id)
    return db.scalar(query.with_for_update() if lock else query)


def po_draft(db, row):
    po = po_of(db, row)
    if po and po.status != 'draft':
        fail(409, 'bidnet_po_released', f'Purchase order {po.code} was already released ({po.status.replace("_", " ")}), so this contract can no longer change it.')
    return po


def po_line_map(db, po):
    """Contract source line id → the PO line priced from it (the PO line points at the RFQ line; the bid line id is that
    RFQ line or the requisition line it was copied from)."""
    out = {}
    for line in db.scalars(select(pm.Line).where(pm.Line.document_id == po.id)):
        rfq = db.get(pm.Line, line.source_line_id) if line.source_line_id else None
        for key in filter(None, (rfq and rfq.id, rfq and rfq.source_line_id)): out[str(key)] = line
    return out


def contract_facts(db, row, version):
    item = db.get(am.Auction, row.auction_id)
    categories = set()
    for line in version.lines:
        product = db.get(master.Product, uuid.UUID(line['product_id'])) if line.get('product_id') else None
        if product and product.category_id:
            category = db.get(master.ProductCategory, product.category_id)
            if category: categories.add(category.name)
    warehouse = db.get(master.Warehouse, uuid.UUID(item.config['warehouse_id'])) if item.config.get('warehouse_id') else None
    address = (warehouse.address if warehouse else None) or {}
    region = address.get('region') or STATE_REGION.get(str(address.get('state', '')).lower()) or CITY_REGION.get(str(address.get('city', '')).lower()) or ''
    first = db.scalar(select(m.ContractVersion).where(m.ContractVersion.contract_id == row.id, m.ContractVersion.number == 1))
    return {'amount': version.subtotal, 'categories': sorted(categories), 'region': region,
            'payment_terms_changed': bool(first and first.terms.get('payment') != version.terms.get('payment'))}


def version_of(db, row, number=None):
    return db.scalar(select(m.ContractVersion).where(m.ContractVersion.contract_id == row.id, m.ContractVersion.number == (number or row.current)))


def steps_of(db, row, number=None):
    return list(db.scalars(select(m.ContractStep).where(m.ContractStep.contract_id == row.id, m.ContractStep.number == (number or row.current))
                           .order_by(m.ContractStep.position)))


def version_out(db, v):
    awarded, extra = split_value(v.lines)
    return {'number': v.number, 'label': v.label, 'terms': v.terms, 'lines': v.lines, 'awarded_value': awarded, 'extra_value': extra,
            'extra_items': sum(1 for l in v.lines if l.get('extra')), 'extras_pending': sum(1 for l in v.lines if l.get('extra') and not counted(l)),
            'bid_value': bid_value(v.lines), 'documents': [{k: d[k] for k in ('id', 'filename', 'size', 'uploaded_at') if k in d} for d in v.documents],
            'subtotal': v.subtotal, 'tax': v.tax, 'total': v.total, 'change_reason': v.change_reason, 'created_by': name_of(db, v.created_by), 'created_at': v.created_at}


def step_out(db, s):
    return {'id': s.id, 'number': s.number, 'position': s.position, 'stage': s.stage, 'name': s.name, 'lane': s.lane, 'kind': s.kind, 'state': s.state,
            'assignee_id': s.assignee_id, 'assignee': name_of(db, s.assignee_id), 'mandatory': s.mandatory, 'rule': s.rule, 'min_approvals': s.min_approvals,
            'decided_by': name_of(db, s.decided_by), 'decided_at': s.decided_at, 'comment': s.comment}


def contract_summary(db, row):
    item = db.get(am.Auction, row.auction_id); v = version_of(db, row)
    po = db.get(pm.Document, row.purchase_order_id) if row.purchase_order_id else None
    return {'id': row.id, 'code': row.code, 'status': row.status, 'auction_id': row.auction_id, 'auction_code': item.code, 'auction_title': item.title,
            'supplier_id': row.supplier_id, 'supplier': db.get(master.Supplier, row.supplier_id).name, 'purchase_order_code': po.code if po else None,
            'subtotal': v.subtotal, 'total': v.total, 'current': row.current, 'respond_by': row.respond_by, 'version': row.version, 'created_at': row.created_at}


def can_decide(db, row, step, user):
    """Why this user may not decide this step, or '' when they may."""
    if row.created_by == user.id: return 'The person who drafted the contract cannot approve it.'
    member = membership(db, user)
    if not member or not member.is_active: return 'Only active BIDNET team members can decide approval steps.'
    if step.assignee_id:
        if step.assignee_id != user.id: return f'This step is assigned to {name_of(db, step.assignee_id)}.'
    elif member.lane != step.lane: return f'This step is for the {step.lane} lane; you are in {member.lane}.'
    if step.kind == 'approval' and member.approval_limit < version_of(db, row).subtotal: return 'The contract value is above your approval limit.'
    if any(s.decided_by == user.id and s.id != step.id for s in steps_of(db, row)): return 'You have already decided another step of this version.'
    return ''


WITHDRAWABLE = ('draft', 'extras_quote', 'extras_quoted', 'pending_approval', 'changes_requested', 'rejected', 'approved', 'sent', 'accepted')


def contract_detail(db, row, user):
    versions = list(db.scalars(select(m.ContractVersion).where(m.ContractVersion.contract_id == row.id).order_by(m.ContractVersion.number)))
    history = list(db.scalars(select(m.ContractStep).where(m.ContractStep.contract_id == row.id).order_by(m.ContractStep.number, m.ContractStep.position)))
    current = [s for s in steps_of(db, row) if s.state == 'current']
    mine = next((s for s in current if not can_decide(db, row, s, user)), None)
    award = db.get(am.Award, row.award_id)
    bid = db.get(am.Bid, award.bid_id)
    cases = db.scalars(select(m.Case).where(m.Case.contract_id == row.id).order_by(m.Case.created_at.desc()))
    return c.encode({**contract_summary(db, row), 'chain_name': row.chain_name,
                     'response': {k: (v if k != 'attachments' else files_out(v)) for k, v in row.response.items() if k != 'signed'},
                     'doc_types': DOC_TYPES, 'delivery_terms_options': DELIVERY_TERMS, 'contract_rules': cm.rules_of(db, row),
                     'next_candidates': cm.next_candidates(db, row, user) if row.status == 'not_accepted' and not row.response.get('next_step') else [],
                     'can_award': c.permitted(user, 'auctions.award'),
                     'can_next_step': c.permitted(user, 'auctions.award') and row.status == 'not_accepted' and not row.response.get('next_step'),
                     'purchase_order_status': (po_of(db, row).status if row.purchase_order_id else None),
                     'signed_copy': {k: row.response['signed'][k] for k in ('filename', 'size')} if row.response.get('signed') else None,
                     'award_amount': (bid.breakdown or {}).get('delivered_net', bid.total), 'created_by': name_of(db, row.created_by),
                     'versions': [version_out(db, v) for v in versions], 'steps': [step_out(db, s) for s in history],
                     'my_step': step_out(db, mine) if mine else None,
                     'why_not': can_decide(db, row, current[0], user) if current and not mine else '',
                     'cases': [{'id': x.id, 'code': x.code, 'subject': x.subject, 'status': x.status} for x in cases],
                     'can_edit': row.status in EDITABLE and c.permitted(user, 'auctions.write'),
                     'can_send': row.status == 'approved' and c.permitted(user, 'auctions.write'),
                     'can_withdraw': row.status in WITHDRAWABLE and c.permitted(user, 'auctions.award')})


def contracts(db, user, status=''):
    query = select(m.Contract).where(m.Contract.company_id == user.company_id)
    if status: query = query.where(m.Contract.status == status)
    rows = db.scalars(query.order_by(m.Contract.created_at.desc()).limit(200))
    awards = db.scalars(select(am.Award).where(am.Award.company_id == user.company_id, am.Award.status == 'approved',
                                               am.Award.id.notin_(select(m.Contract.award_id).where(m.Contract.company_id == user.company_id))))
    ready = []
    for a in awards:
        item = db.get(am.Auction, a.auction_id)
        ready.append({'award_id': a.id, 'auction_code': item.code, 'auction_title': item.title, 'supplier': db.get(master.Supplier, a.supplier_id).name})
    return c.encode({'items': [contract_summary(db, r) for r in rows], 'awards_ready': ready})


def own_contract(db, ident, user, lock=False): return company_record(db, m.Contract, ident, user.company_id, lock=lock)


def create_contract(db, data, user):
    require_duty(db, user, 'draft')
    award = company_record(db, am.Award, data.award_id, user.company_id)
    row = draft_contract(db, award, user)
    return contract_detail(db, row, user)


def draft_for_award(db, award, approver):
    """At award approval the contract is drafted automatically, so it cannot be forgotten. The drafter is the person who
    recommended the award (the approver of the award stays independent of the contract approval)."""
    if db.scalar(select(m.Contract.id).where(m.Contract.award_id == award.id)): return None
    drafter = db.get(User, award.created_by)
    return draft_contract(db, award, SimpleNamespace(id=drafter.id, company_id=award.company_id, full_name=drafter.full_name))


def draft_contract(db, award, user):
    if award.status != 'approved': fail(409, 'bidnet_award_not_approved', 'Contracts are drafted from approved awards only.')
    if db.scalar(select(m.Contract.id).where(m.Contract.award_id == award.id)): fail(409, 'bidnet_contract_exists', 'A contract already exists for this award.')
    item = db.get(am.Auction, award.auction_id); bid = db.get(am.Bid, award.bid_id); breakdown = bid.breakdown or {}
    if not breakdown.get('lots'): fail(409, 'bidnet_award_prices', 'The winning bid has no item prices to start the contract from.')
    po_draft(db, SimpleNamespace(purchase_order_id=award.purchase_order_id))
    lines = []
    for lot in breakdown['lots']:
        for line in lot['lines']:
            lines.append({'source_line_id': line['id'], 'product_id': line.get('product_id'), 'product_code': line.get('product_code', ''), 'item': line.get('product', ''),
                          'description': line.get('description') or '', 'quantity': str(line['quantity']), 'bid_quantity': str(line['quantity']), 'uom': line.get('uom', ''),
                          'unit_price': str(line['unit_price']), 'tax_rate': str(line['tax_rate'])})
    warehouse = db.get(master.Warehouse, uuid.UUID(item.config['warehouse_id']))
    address = warehouse.address or {}
    config = item.config
    terms = {'currency': 'INR', 'source': f'{item.code} revision {item.revision}', 'effective_on': config.get('effective_on') or '',
             'deliver_to': ', '.join(x for x in [warehouse.name, address_text(address)] if x),
             'delivery_on': config.get('required_on'), 'delivery': f"Deliver by {config.get('required_on')}",
             'payment': f"{config.get('payment_term') or ''} ({config.get('payment_term_days')} days)".strip(), 'commercial_terms': config.get('commercial_terms', ''),
             'warranty': config.get('warranty', ''), 'freight': str(breakdown.get('freight', '0')),
             'other_charges': str(breakdown.get('other_charges', '0')), 'charges_tax_rate': str(breakdown.get('charges_tax_rate', '0')),
             'doc_type': config.get('contract_type', 'contract'), 'delivery_terms': config.get('delivery_terms', 'FOR destination'),
             'scope': config.get('scope', ''), 'conditions': config.get('conditions', ''), 'parties': parties(db, user.company_id, award.supplier_id)}
    valid_until = cm.bid_valid_until(db, item)
    terms['bid_valid_until'] = valid_until.isoformat()
    terms['bid_commitment'] = BID_COMMITMENT.format(days=rl.for_auction(db, item)['bid_validity_days'], until=valid_until.isoformat())
    priced, subtotal, tax = totals(lines, terms)
    c.lock(db, SimpleNamespace(company_id=user.company_id))
    row = m.Contract(company_id=user.company_id, code=next_code(db, m.Contract, user, 'CT'), auction_id=item.id, award_id=award.id, supplier_id=award.supplier_id,
                     purchase_order_id=award.purchase_order_id, created_by=user.id, response={})
    db.add(row); db.flush()
    db.add(m.ContractVersion(company_id=user.company_id, contract_id=row.id, number=1, label='Initial draft from the award', terms=terms, lines=priced,
                             documents=[], subtotal=subtotal, tax=tax, total=subtotal + tax, created_by=user.id))
    row.response = {'bid_valid_until': valid_until.isoformat()}
    db.flush()
    return row


EDITABLE = ('draft', 'changes_requested', 'rejected')


def edit_contract(db, ident, data, user):
    """Terms are the sourcing event's and cannot change. Awarded items keep their bid unit price; their quantity may move
    within the company tolerance. Extra items come from the item master and need the supplier's quote."""
    from app.procurement import common as pc
    require_duty(db, user, 'draft')
    row = own_contract(db, ident, user, True); check_version(row, data.version)
    if row.status in ('extras_quote', 'extras_quoted'): fail(409, 'bidnet_contract_quoting', 'Extra items are out with the supplier for a quote. Wait for the quote and accept or drop it first.')
    if row.status not in EDITABLE: fail(409, 'bidnet_contract_locked', 'Only drafts, or contracts sent back for changes, can be edited.')
    po = po_draft(db, row)
    current = version_of(db, row)
    rules = cm.rules_of(db, row); tolerance = D(str(rules['quantity_tolerance']))
    by_id = {l['source_line_id']: l for l in current.lines if l.get('source_line_id')}
    old_extras = {l['line_id']: l for l in current.lines if l.get('extra')}
    awarded_in = [l for l in data.lines if l.source_line_id]
    extras_in = [l for l in data.lines if not l.source_line_id]
    if sorted(by_id) != sorted(str(l.source_line_id) for l in awarded_in):
        fail(422, 'bidnet_contract_lines', 'Every awarded item stays on the contract. Adjust quantities within the allowed range, or add extra items.')
    if len(extras_in) > MAX_EXTRAS: fail(422, 'bidnet_contract_extras', f'Add at most {MAX_EXTRAS} extra items.')
    po_lines = po_line_map(db, po) if po else {}
    gst = pc.settings(db, user).gst_enabled
    lines, changed, products = [], False, {str(l.get('product_id')) for l in by_id.values() if l.get('product_id')}
    for l in data.lines:
        if l.quantity <= 0: fail(422, 'bidnet_contract_line', 'Quantities must be above zero.')
        if l.source_line_id:
            base = by_id[str(l.source_line_id)]
            name = base.get('item') or 'An awarded item'
            if l.unit_price is not None and D(l.unit_price) != D(base['unit_price']):
                fail(422, 'bidnet_contract_price', f'{name}: the price stays exactly as bid (₹{D(base["unit_price"]):,.2f}). Only the supplier can change a price, by bidding again.')
            bid = D(base.get('bid_quantity', base['quantity']))
            low, high = bid * (1 - tolerance / 100), bid * (1 + tolerance / 100)
            if not low <= l.quantity <= high:
                fail(422, 'bidnet_contract_quantity', f'{name}: the quantity can change by at most {tolerance.normalize():f}% of the {bid.normalize():f} bid, so {low.normalize():f} to {high.normalize():f}. '
                     'A bigger change needs a new sourcing event.')
            target = po_lines.get(str(l.source_line_id))
            if target: pc.precision(db, db.get(master.Uom, target.uom_id), l.quantity)
            changed |= l.quantity != bid
            lines.append({**base, 'quantity': format(l.quantity, 'f')}); continue
        if not l.product_id: fail(422, 'bidnet_contract_extra_master', 'Pick each extra item from the item master.')
        product = pc.product(db, l.product_id, user)
        if str(product.id) in products: fail(422, 'bidnet_contract_extra_duplicate', f'{product.name} is already on the contract. Change its quantity instead of adding it again.')
        products.add(str(product.id))
        uom = db.get(master.Uom, product.purchase_uom_id or product.uom_id)
        pc.precision(db, uom, l.quantity)
        if l.target_price is not None and l.target_price < 0: fail(422, 'bidnet_contract_target', 'A target price cannot be negative.')
        old = old_extras.get(l.line_id)
        line = {'extra': True, 'line_id': l.line_id if old else uuid.uuid4().hex, 'product_id': str(product.id), 'product_code': product.code, 'item': product.name,
                'description': (l.description or '').strip()[:500], 'quantity': format(l.quantity, 'f'), 'uom': uom.code, 'uom_id': str(uom.id),
                'factor': format(product.conversion_factor if product.purchase_uom_id and product.purchase_uom_id != product.uom_id else D(1), 'f'),
                'tax_rate': format(product.gst_rate if gst else D(0), 'f'), 'target_price': format(l.target_price, 'f') if l.target_price is not None else None,
                'quote_state': 'draft', 'unit_price': '0', 'supplier_note': ''}
        if old and old.get('product_id') == line['product_id'] and D(old['quantity']) == l.quantity and old.get('target_price') == line['target_price']:
            line.update({k: old[k] for k in ('quote_state', 'unit_price', 'supplier_note', 'quoted_at') if k in old})  # unchanged: the quote still holds
        lines.append(line)
    terms = {**current.terms, 'parties': parties(db, row.company_id, row.supplier_id)}
    priced, subtotal, tax = totals(lines, terms)
    extras_check(db, row, priced)
    reason = data.change_reason.strip()
    if len(reason) < 10:
        if changed: fail(422, 'bidnet_change_reason', 'Quantities now differ from the winning bid: give a reason (at least 10 characters) for approvers.')
        if extras_in: fail(422, 'bidnet_change_reason', 'Extra items were not part of the auction: give a reason (at least 10 characters) for approvers.')
    submitted = bool(steps_of(db, row))
    if submitted:
        row.current += 1
        db.add(m.ContractVersion(company_id=user.company_id, contract_id=row.id, number=row.current, label=data.label.strip() or 'Quantities or extras updated', terms=terms, lines=priced,
                                 documents=list(current.documents), subtotal=subtotal, tax=tax, total=subtotal + tax, change_reason=reason, created_by=user.id))
        row.status = 'draft'
    else:
        current.terms, current.lines, current.subtotal, current.tax, current.total, current.change_reason = terms, priced, subtotal, tax, subtotal + tax, reason
        if data.label.strip(): current.label = data.label.strip()
    row.version += 1; db.flush()
    return contract_detail(db, row, user)


def history(row, text):
    return [*row.response.get('history', []), {'at': utcnow().isoformat(), 'text': text}]


def request_quotes(db, ident, data, user):
    """Send the extra items that have no agreed price to the supplier for a quote."""
    require_duty(db, user, 'draft')
    row = own_contract(db, ident, user, True); check_version(row, data.version)
    if row.status not in EDITABLE: fail(409, 'bidnet_contract_state', 'Ask for quotes while the contract is a draft.')
    if steps_of(db, row): fail(409, 'bidnet_contract_resubmit', 'Save the changes as a new version before asking for quotes.')
    po_draft(db, row)
    if not 1 <= data.respond_in_days <= 30: fail(422, 'bidnet_respond_by', 'Give the supplier 1 to 30 days to quote.')
    current = version_of(db, row)
    ask = [l for l in current.lines if l.get('extra') and l.get('quote_state') in ('draft', None)]
    if not ask: fail(409, 'bidnet_no_extras', 'There are no extra items waiting for a supplier quote.')
    current.lines = [{**l, 'quote_state': 'requested'} if l in ask else l for l in current.lines]
    row.response = {**row.response, 'quote_requested_at': utcnow().isoformat(), 'history': history(row, f'{len(ask)} extra item(s) sent to the supplier for a quote by {user.full_name}')}
    row.respond_by = utcnow() + timedelta(days=data.respond_in_days); row.status = 'extras_quote'
    row.version += 1; db.flush()
    return contract_detail(db, row, user)


def quote_extras(db, row, data, user):
    """Supplier: quote a unit price for, or decline, each extra item asked for."""
    check_version(row, data.version)
    if row.status != 'extras_quote': fail(409, 'bidnet_contract_state', 'No extra items are waiting for your quote.')
    current = version_of(db, row)
    asked = {l['line_id']: l for l in current.lines if l.get('extra') and l.get('quote_state') == 'requested'}
    answers = {a.line_id: a for a in data.lines}
    if set(answers) != set(asked): fail(422, 'bidnet_quote_lines', 'Quote a price for, or decline, every extra item asked for.')
    now = utcnow().isoformat(); out = []
    for l in current.lines:
        a = answers.get(l.get('line_id'))
        if not a: out.append(l); continue
        note = (a.note or '').strip()[:500]
        if a.decision == 'quote':
            if a.unit_price is None or a.unit_price <= 0: fail(422, 'bidnet_quote_price', f"Give a unit price above zero for {l['item']}, or decline it.")
            if a.unit_price != a.unit_price.quantize(D('0.000001')): fail(422, 'bidnet_quote_price', 'Unit prices allow at most 6 decimals.')
            out.append({**l, 'quote_state': 'quoted', 'unit_price': format(a.unit_price, 'f'), 'supplier_note': note, 'quoted_at': now})
        else:
            out.append({**l, 'quote_state': 'declined', 'unit_price': '0', 'supplier_note': note, 'quoted_at': now})
    quoted = sum(1 for l in out if l.get('quote_state') == 'quoted')
    current.lines = price_lines(out)[0]
    row.response = {**row.response, 'history': history(row, f'Supplier quoted {quoted} and declined {len(asked) - quoted} extra item(s)')}
    row.status = 'extras_quoted'; row.respond_by = None; row.version += 1; db.flush()


def decide_quotes(db, ident, data, user):
    """Buyer: accept each quoted extra or drop it. Declined extras must be dropped."""
    require_duty(db, user, 'draft')
    row = own_contract(db, ident, user, True); check_version(row, data.version)
    if row.status != 'extras_quoted': fail(409, 'bidnet_contract_state', 'There is no supplier quote to decide.')
    current = version_of(db, row)
    answered = {l['line_id']: l for l in current.lines if l.get('extra') and l.get('quote_state') in ('quoted', 'declined')}
    choices = {x.line_id: x.action for x in data.lines}
    if set(choices) != set(answered): fail(422, 'bidnet_quote_decisions', 'Accept or drop every extra item the supplier answered.')
    if any(answered[k]['quote_state'] == 'declined' and a == 'accept' for k, a in choices.items()):
        fail(422, 'bidnet_quote_declined', 'The supplier declined some extra items: drop them.')
    lines = [({**l, 'quote_state': 'accepted'} if choices.get(l.get('line_id')) == 'accept' else l) for l in current.lines if choices.get(l.get('line_id')) != 'drop']
    priced, subtotal, tax = totals(lines, current.terms)
    extras_check(db, row, priced)
    current.lines, current.subtotal, current.tax, current.total = priced, subtotal, tax, subtotal + tax
    accepted = sum(1 for a in choices.values() if a == 'accept')
    row.response = {**row.response, 'history': history(row, f'{user.full_name} accepted {accepted} and dropped {len(choices) - accepted} quoted extra item(s)')}
    row.status = 'draft'; row.version += 1; db.flush()
    return contract_detail(db, row, user)


def attach(db, ident, raw, filename, user):
    from app.documents import storage
    row = own_contract(db, ident, user, True)
    if row.status not in ('draft', 'changes_requested', 'rejected'): fail(409, 'bidnet_contract_locked', 'Attach documents while the contract is a draft.')
    name, mime, sha = storage.validate(filename, raw)
    current = version_of(db, row)
    key = storage.write(user.company_id, raw)
    current.documents = [*current.documents, {'id': uuid.uuid4().hex, 'filename': name, 'mime': mime, 'sha256': sha, 'size': len(raw), 'key': key,
                                              'uploaded_by': str(user.id), 'uploaded_at': utcnow().isoformat()}]
    row.version += 1; db.flush()
    return contract_detail(db, row, user)


def detach(db, ident, doc_id, data, user):
    row = own_contract(db, ident, user, True); check_version(row, data.version)
    if row.status not in ('draft', 'changes_requested', 'rejected'): fail(409, 'bidnet_contract_locked', 'Documents can be removed only from a draft.')
    current = version_of(db, row)
    if steps_of(db, row): fail(409, 'bidnet_contract_locked', 'Save a new version before removing documents from a submitted one.')
    current.documents = [d for d in current.documents if d['id'] != doc_id]  # the stored file is kept
    row.version += 1; db.flush()
    return contract_detail(db, row, user)


def document_file(db, row, doc_id, number=None):
    from app.documents import storage
    if doc_id == 'signed':
        doc = row.response.get('signed')  # signed copies uploaded before e-signature
    elif any(d['id'] == doc_id for d in row.response.get('attachments', [])):
        doc = next(d for d in row.response['attachments'] if d['id'] == doc_id)
    else:
        versions = db.scalars(select(m.ContractVersion).where(m.ContractVersion.contract_id == row.id))
        doc = next((d for v in versions for d in v.documents if d['id'] == doc_id), None)
    if not doc: fail(404, 'bidnet_document', 'This document is unavailable.')
    return storage.read(doc['key'], sha=doc['sha256']), doc['mime'], doc['filename']


def submit_contract(db, ident, data, user):
    require_duty(db, user, 'draft')
    row = own_contract(db, ident, user, True); check_version(row, data.version)
    if row.status not in ('draft', 'changes_requested', 'rejected'): fail(409, 'bidnet_contract_state', 'This contract is not a draft.')
    version = version_of(db, row)
    if steps_of(db, row):  # resubmitting the same version after rejection or changes: make a fresh version first
        fail(409, 'bidnet_contract_resubmit', 'Save the changes as a new version before submitting again.')
    po_draft(db, row)
    if any(not counted(l) for l in version.lines):
        fail(409, 'bidnet_extras_unagreed', 'Some extra items have no price agreed with the supplier. Ask the supplier to quote them, or remove them to go ahead with the bid items only.')
    extras_check(db, row, version.lines)
    chain = pick_chain(db, user, contract_facts(db, row, version))
    position = 0
    for number, stage in enumerate(stages(chain['steps']), 1):
        for step in stage:
            position += 1
            assignee = uuid.UUID(str(step['assignee_id'])) if step.get('assignee_id') else None
            if assignee and not active_member(db, user.company_id, assignee):
                fail(409, 'bidnet_chain_assignee', f'{name_of(db, assignee)}, named on “{step["name"]}” in chain {chain["name"]}, is no longer an active team member. Update the chain first.')
            if assignee == user.id: fail(409, 'bidnet_chain_assignee', f'You are the named approver on “{step["name"]}” and cannot approve your own draft. Ask another drafter or change the chain.')
            db.add(m.ContractStep(company_id=user.company_id, contract_id=row.id, number=row.current, position=position, stage=number, name=step['name'],
                                  lane=step['lane'], kind=step['kind'], assignee_id=assignee, mandatory=bool(step.get('mandatory')),
                                  rule=stage[0]['rule'], min_approvals=stage[0]['min_approvals'] if stage[0]['rule'] == 'min' else 0,
                                  state='current' if number == 1 else 'waiting'))
    row.chain_id = uuid.UUID(str(chain['id'])) if chain['id'] else None; row.chain_name = chain['name']
    row.status = 'pending_approval'; row.version += 1; db.flush()
    return contract_detail(db, row, user)


def decide(db, ident, data, user):
    row = own_contract(db, ident, user, True); check_version(row, data.version)
    if row.status != 'pending_approval': fail(409, 'bidnet_contract_state', 'This contract is not waiting for approval.')
    steps = steps_of(db, row)
    step = next((s for s in steps if s.id == data.step_id), None)
    if not step or step.state != 'current': fail(409, 'bidnet_step_state', 'This step is not waiting for a decision.')
    reason = can_decide(db, row, step, user)
    if reason: fail(403, 'bidnet_step_forbidden', reason)
    comment = data.comment.strip()
    if data.action in ('reject', 'changes') and len(comment) < 5: fail(422, 'bidnet_step_comment', 'Give a reason (at least 5 characters).')
    step.decided_by, step.decided_at, step.comment = user.id, utcnow(), comment or 'Approved.'
    stage = [s for s in steps if s.stage == step.stage]
    rule, need = stage[0].rule, (stage[0].min_approvals if stage[0].rule == 'min' else len(stage))

    def end(status):
        for s in steps:
            if s.state in ('current', 'waiting') and s.id != step.id: s.state = 'skipped'
        row.status = status

    if data.action == 'approve':
        step.state = 'approved'
        approved = sum(1 for s in stage if s.state == 'approved')
        if approved >= need and all(s.state == 'approved' for s in stage if s.mandatory):
            for s in stage:
                if s.state == 'current': s.state, s.comment = 'skipped', 'Not needed: the stage rule was met.'
            following = [s for s in steps if s.stage == step.stage + 1]
            for s in following: s.state = 'current'
            if not following: row.status = 'approved'
    elif data.action == 'reject':
        step.state = 'rejected'
        still_possible = sum(1 for s in stage if s.state in ('approved', 'current'))
        if step.mandatory or rule == 'all' or still_possible < need: end('rejected')
    else:
        step.state = 'changes_requested'; end('changes_requested')
    row.version += 1; db.flush()
    return contract_detail(db, row, user)


def send_contract(db, ident, data, user):
    require_duty(db, user, 'draft')
    row = own_contract(db, ident, user, True); check_version(row, data.version)
    if row.status != 'approved': fail(409, 'bidnet_contract_state', 'Only fully approved contracts can be sent to the supplier.')
    po_draft(db, row)
    days = data.respond_in_days if data.respond_in_days is not None else int(cm.rules_of(db, row)['respond_days'])
    if not 1 <= days <= 30: fail(422, 'bidnet_respond_by', 'Give the supplier 1 to 30 days to respond.')
    respond_by = utcnow() + timedelta(days=days)
    valid_until = row.response.get('bid_valid_until') or cm.bid_valid_until(db, cm.auction_of(db, row)).isoformat()
    if respond_by.date() > date.fromisoformat(valid_until):
        fail(422, 'bidnet_respond_by', f'The supplier must answer while the bid is still binding (until {valid_until}). Give fewer days.')
    row.respond_by = respond_by; row.status = 'sent'
    row.response = {'bid_valid_until': valid_until, 'sent_at': utcnow().isoformat(), 'history': history(row, f'Version {row.current} sent to the supplier by {user.full_name}')}
    row.version += 1; db.flush()
    return contract_detail(db, row, user)


# ---- Clarifications and disputes ----------------------------------------------------------------------------

SLA_HOURS = {'clarification': 24, 'technical': 48, 'dispute': 24}
TAGS = ('Pricing', 'Specification', 'Delivery', 'Quality', 'Legal', 'Payment', 'Other')


def store_files(files, user):
    from app.documents import storage
    if len(files) > 5: fail(422, 'bidnet_attachments', 'Attach at most 5 files to a message.')
    checked = [(storage.validate(filename, raw), raw) for raw, filename in files if raw]
    return [{'id': uuid.uuid4().hex, 'filename': name, 'mime': mime, 'sha256': sha, 'size': len(raw), 'key': storage.write(user.company_id, raw),
             'uploaded_by': str(user.id), 'uploaded_at': utcnow().isoformat()} for (name, mime, sha), raw in checked]
PREFIX = {'clarification': 'Q', 'technical': 'Q', 'dispute': 'D'}


def case_out(db, row, viewer='buyer', supplier_id=None):
    msgs = db.scalars(select(m.CaseMessage).where(m.CaseMessage.case_id == row.id).order_by(m.CaseMessage.created_at, m.CaseMessage.id))
    own = viewer == 'buyer' or supplier_id == row.supplier_id
    messages = []
    for x in msgs:
        if viewer == 'supplier' and (x.side == 'internal' or (not own and x.side == 'supplier')): continue
        author = 'You' if viewer == 'supplier' and x.side == 'supplier' else name_of(db, x.author_id)
        if viewer == 'supplier' and x.side == 'buyer': author = 'Buyer'
        messages.append({'id': x.id, 'side': x.side, 'from': author, 'at': x.created_at, 'body': x.body, 'attachments': files_out(x.attachments)})
    auction = db.get(am.Auction, row.auction_id) if row.auction_id else None
    contract = db.get(m.Contract, row.contract_id) if row.contract_id else None
    out = {'id': row.id, 'code': row.code, 'kind': row.kind, 'subject': row.subject, 'status': row.status, 'waiting_on': row.waiting_on, 'due_at': row.due_at,
           'auction_id': row.auction_id, 'auction_code': auction.code if auction else None, 'contract_code': contract.code if contract else None, 'contract_id': row.contract_id,
           'converted_to': row.converted_to, 'version': row.version, 'created_at': row.created_at, 'messages': messages, 'own': own,
           'tag': row.tag, 'priority': row.priority, 'last_activity': messages[-1]['at'] if messages else row.created_at}
    if viewer == 'buyer':
        out.update(escalated_to=name_of(db, row.escalated_to), escalated_at=row.escalated_at)
    if viewer == 'buyer' or own: out['supplier'] = db.get(master.Supplier, row.supplier_id).name
    return c.encode(out)


def cases(db, user, status='open'):
    query = select(m.Case).where(m.Case.company_id == user.company_id)
    if status: query = query.where(m.Case.status == status)
    rows = db.scalars(query.order_by(m.Case.due_at.asc().nulls_last(), m.Case.created_at.desc()).limit(200))
    team = db.scalars(select(m.TeamMember).where(m.TeamMember.company_id == user.company_id, m.TeamMember.is_active, m.TeamMember.user_id != user.id))
    return {'items': [case_out(db, r) for r in rows], 'tags': TAGS, 'team': [{'user_id': str(t.user_id), 'name': name_of(db, t.user_id), 'lane': t.lane} for t in team]}


def link_case(db, data, user, supplier_id=None):
    auction = contract = None
    if data.contract_id:
        contract = company_record(db, m.Contract, data.contract_id, user.company_id)
        supplier_id = supplier_id or contract.supplier_id
        if contract.supplier_id != supplier_id: fail(422, 'bidnet_case_supplier', 'The contract belongs to another supplier.')
        auction = db.get(am.Auction, contract.auction_id)
    elif data.auction_id:
        auction = company_record(db, am.Auction, data.auction_id, user.company_id)
    if data.kind == 'dispute' and not contract: fail(422, 'bidnet_case_contract', 'Disputes are raised against a contract or PO.')
    if not auction: fail(422, 'bidnet_case_reference', 'Choose the auction or contract this is about.')
    supplier_id = supplier_id or data.supplier_id
    if not supplier_id: fail(422, 'bidnet_case_supplier', 'Choose the supplier.')
    invited = db.scalar(select(am.Participant.id).where(am.Participant.auction_id == auction.id, am.Participant.supplier_id == supplier_id))
    if not invited and not contract: fail(422, 'bidnet_case_supplier', 'That supplier is not invited to this auction.')
    return auction, contract, supplier_id


def open_case(db, data, user, side='buyer', supplier_id=None):
    if data.kind not in SLA_HOURS: fail(422, 'bidnet_case_kind', 'Choose clarification, technical question or dispute.')
    if not data.subject.strip() or not data.body.strip(): fail(422, 'bidnet_case_text', 'Give a subject and a message.')
    if data.tag and data.tag not in TAGS: fail(422, 'bidnet_case_tag', 'Choose a tag: ' + ', '.join(TAGS) + '.')
    if side == 'buyer': require_duty(db, user, 'answer')
    auction, contract, supplier_id = link_case(db, data, user, supplier_id)
    c.lock(db, user)
    prefix = PREFIX[data.kind]
    count = db.scalar(select(func.count()).select_from(m.Case).where(m.Case.company_id == user.company_id, m.Case.code.like(prefix + '-%'))) or 0
    row = m.Case(company_id=user.company_id, code=f'{prefix}-{count + 1:03d}', kind=data.kind, subject=data.subject.strip()[:300], tag=data.tag or '', auction_id=auction.id,
                 contract_id=contract.id if contract else None, supplier_id=supplier_id, created_by=user.id,
                 waiting_on='supplier' if side == 'buyer' else 'buyer', due_at=utcnow() + timedelta(hours=SLA_HOURS[data.kind]))
    db.add(row); db.flush()
    db.add(m.CaseMessage(company_id=user.company_id, case_id=row.id, side=side, author_id=user.id, body=data.body.strip(), attachments=[]))
    db.flush()
    return row


def post_message(db, row, data, user, side, files=()):
    check_version(row, data.version)
    if row.status != 'open': fail(409, 'bidnet_case_closed', 'This thread is closed. Reopen it to continue.')
    if not data.body.strip(): fail(422, 'bidnet_case_text', 'Write a message.')
    if side in ('buyer', 'internal'): require_duty(db, user, 'answer')
    db.add(m.CaseMessage(company_id=row.company_id, case_id=row.id, side=side, author_id=user.id, body=data.body.strip(), attachments=store_files(list(files), user)))
    if side == 'buyer': row.waiting_on, row.due_at = 'supplier', utcnow() + timedelta(hours=SLA_HOURS[row.kind])
    elif side == 'supplier': row.waiting_on, row.due_at = 'buyer', utcnow() + timedelta(hours=SLA_HOURS[row.kind])
    row.version += 1; db.flush()


def close_case(db, row, data, user):
    check_version(row, data.version); require_duty(db, user, 'answer')
    if row.status != 'open': fail(409, 'bidnet_case_closed', 'This thread is already closed.')
    row.status, row.waiting_on, row.due_at = 'closed', 'nobody', None; row.version += 1; db.flush()


def reopen_case(db, row, data, user, side):
    check_version(row, data.version)
    if side == 'buyer': require_duty(db, user, 'answer')
    if row.status != 'closed': fail(409, 'bidnet_case_state', 'Only closed threads can be reopened.')
    reason = data.reason.strip()
    if len(reason) < 10: fail(422, 'bidnet_case_reason', 'Say why the thread is reopened (at least 10 characters).')
    db.add(m.CaseMessage(company_id=row.company_id, case_id=row.id, side=side, author_id=user.id, body=f'Reopened: {reason}', attachments=[]))
    row.status, row.waiting_on = 'open', 'supplier' if side == 'buyer' else 'buyer'
    row.due_at = utcnow() + timedelta(hours=SLA_HOURS[row.kind]); row.version += 1; db.flush()


def escalate_case(db, row, data, user):
    from app.work.service import notice
    check_version(row, data.version); require_duty(db, user, 'answer')
    if row.status != 'open': fail(409, 'bidnet_case_state', 'Only open threads can be escalated.')
    note = data.note.strip()
    if len(note) < 5: fail(422, 'bidnet_case_reason', 'Add a note for the person you escalate to (at least 5 characters).')
    if data.user_id == user.id: fail(422, 'bidnet_escalate_self', 'Escalate to someone else.')
    if not active_member(db, user.company_id, data.user_id): fail(422, 'bidnet_escalate_member', 'Escalate to an active BIDNET team member.')
    person = db.get(User, data.user_id)
    row.priority, row.escalated_to, row.escalated_at = 'high', person.id, utcnow()
    db.add(m.CaseMessage(company_id=row.company_id, case_id=row.id, side='internal', author_id=user.id, body=f'Escalated to {person.full_name}: {note}', attachments=[]))
    row.version += 1; db.flush()
    notice(db, row.company_id, person, f'bidnet.case.{row.id}.escalated.{row.version}', f'{row.code} escalated to you',
           f'{user.full_name} escalated {row.code} · {row.subject}: {note}', '/bidnet/disputes', 'auctions.view')


def tag_case(db, row, data, user):
    check_version(row, data.version); require_duty(db, user, 'answer')
    if data.tag and data.tag not in TAGS: fail(422, 'bidnet_case_tag', 'Choose a tag: ' + ', '.join(TAGS) + '.')
    row.tag, row.priority = data.tag, data.priority; row.version += 1; db.flush()


def case_file(db, row, file_id, viewer='buyer', supplier_id=None):
    from app.documents import storage
    for x in db.scalars(select(m.CaseMessage).where(m.CaseMessage.case_id == row.id)):
        if viewer == 'supplier' and (x.side == 'internal' or (row.supplier_id != supplier_id and x.side == 'supplier')): continue
        doc = next((d for d in x.attachments or [] if d['id'] == file_id), None)
        if doc: return storage.read(doc['key'], sha=doc['sha256']), doc['mime'], doc['filename']
    fail(404, 'bidnet_document', 'This file is unavailable.')


def change_request(db, row, data, user):
    check_version(row, data.version); require_duty(db, user, 'draft')
    if row.kind != 'dispute' or not row.contract_id or row.status != 'open': fail(409, 'bidnet_change_request', 'Only open disputes on a contract can become a change request.')
    change = data.change.strip()
    if len(change) < 10: fail(422, 'bidnet_change_request', 'Describe the change (at least 10 characters).')
    contract = own_contract(db, row.contract_id, user, True)
    if contract.status in ('pending_approval',): fail(409, 'bidnet_contract_state', 'Finish the approval in progress before changing the contract.')
    current = version_of(db, contract)
    contract.current += 1
    db.add(m.ContractVersion(company_id=user.company_id, contract_id=contract.id, number=contract.current, label=f'Change request from {row.code}'[:200],
                             terms=dict(current.terms), lines=list(current.lines), documents=list(current.documents), subtotal=current.subtotal, tax=current.tax,
                             total=current.total, change_reason=change, created_by=user.id))
    contract.status = 'draft'; contract.version += 1
    db.add(m.CaseMessage(company_id=row.company_id, case_id=row.id, side='internal', author_id=user.id, body=f'Change request: version {contract.current} of {contract.code} created. {change}', attachments=[]))
    row.status, row.waiting_on, row.due_at, row.converted_to = 'converted', 'nobody', None, contract.current; row.version += 1
    db.flush()
    return contract


# ---- Overview -----------------------------------------------------------------------------------------------

def overview(db, user):
    auctions = list(db.scalars(select(am.Auction).where(am.Auction.company_id == user.company_id).order_by(am.Auction.created_at.desc()).limit(50)))
    out = []
    for a in auctions:
        bids = db.scalar(select(func.count()).select_from(am.Bid).where(am.Bid.auction_id == a.id, am.Bid.revision == a.revision)) or 0
        best = db.scalar(select(func.min(am.Bid.total)).where(am.Bid.auction_id == a.id, am.Bid.revision == a.revision))
        suppliers = db.scalar(select(func.count()).select_from(am.Participant).where(am.Participant.auction_id == a.id, am.Participant.revision == a.revision,
                                                                                    am.Participant.participation != 'revoked')) or 0
        rnd = db.scalar(select(am.Round).where(am.Round.auction_id == a.id, am.Round.revision == a.revision))
        out.append({'id': a.id, 'code': a.code, 'title': a.title, 'status': a.status, 'starting_price': starting_price(a), 'best': best, 'bids': bids,
                    'suppliers': suppliers, 'owner': name_of(db, a.owner_id), 'opens_at': a.config.get('opens_at'), 'closes_at': rnd.closes_at if rnd else a.config.get('closes_at')})
    now = utcnow()
    alerts = []
    for x in db.scalars(select(m.Case).where(m.Case.company_id == user.company_id, m.Case.status == 'open', m.Case.waiting_on == 'buyer').order_by(m.Case.due_at)):
        late = x.due_at and x.due_at < now
        alerts.append({'tone': 'danger' if late else 'warning', 'text': f"{x.code} · {x.subject} · {'reply overdue' if late else 'awaits a reply'}", 'href': '/bidnet/disputes'})
    for row in db.scalars(select(m.Contract).where(m.Contract.company_id == user.company_id, m.Contract.status == 'pending_approval')):
        current = [s for s in steps_of(db, row) if s.state == 'current']
        if any(not can_decide(db, row, s, user) for s in current):
            alerts.append({'tone': 'info', 'text': f'Your approval is needed for contract {row.code}', 'href': f'/bidnet/contracts/approval?id={row.id}'})
    counts = {k: db.scalar(select(func.count()).select_from(m.Contract).where(m.Contract.company_id == user.company_id, m.Contract.status == k)) or 0
              for k in ('draft', 'pending_approval', 'sent', 'accepted')}
    open_cases = db.scalar(select(func.count()).select_from(m.Case).where(m.Case.company_id == user.company_id, m.Case.status == 'open')) or 0
    return c.encode({'auctions': out, 'alerts': alerts, 'contracts': counts, 'open_cases': open_cases})


# ---- Supplier side ------------------------------------------------------------------------------------------

def supplier_of(db, user):
    access = db.scalar(select(pm.SupplierAccess).where(pm.SupplierAccess.company_id == user.company_id, pm.SupplierAccess.user_id == user.id, pm.SupplierAccess.is_active))
    if not access: fail(403, 'bidnet_supplier_access', 'Your account is not linked to a supplier.')
    return access.supplier_id


def supplier_overview(db, user):
    supplier_id = supplier_of(db, user)
    parts = db.scalars(select(am.Participant).where(am.Participant.company_id == user.company_id, am.Participant.supplier_id == supplier_id,
                                                    am.Participant.contact_id == user.id).order_by(am.Participant.created_at.desc()).limit(100))
    invitations, auctions, results, seen = [], [], [], set()
    for p in parts:
        a = db.get(am.Auction, p.auction_id)
        if a.id in seen or p.revision != a.revision: continue
        seen.add(a.id)
        base = {'auction_id': a.id, 'participant_id': p.id, 'code': a.code, 'title': a.title, 'status': a.status}
        if p.participation == 'revoked': continue
        if p.participation == 'invited': invitations.append({**base, 'qualification': p.qualification})
        if a.status in ('scheduled', 'live', 'approved') and p.participation == 'confirmed':
            rnd = db.scalar(select(am.Round).where(am.Round.auction_id == a.id, am.Round.revision == a.revision))
            auctions.append({**base, 'phase': rnd.phase if rnd else 'waiting', 'closes_at': rnd.closes_at if rnd else None})
        if a.status in ('evaluation', 'awarded', 'closed'):
            award = db.scalar(select(am.Award).where(am.Award.auction_id == a.id, am.Award.revision == a.revision, am.Award.status != 'rejected'))
            outcome = 'pending' if not award or award.status == 'pending_approval' else 'won' if award.supplier_id == supplier_id else 'lost'
            results.append({**base, 'outcome': outcome})
    from app.auctions import live
    now, ranks = utcnow(), []
    for entry in auctions:
        a = db.get(am.Auction, entry['auction_id'])
        entry['rank'] = live.standings(db, a)[1].get(supplier_id) if a.status == 'live' else None
        if entry['rank']: ranks.append(entry['rank'])
    won, lost = sum(1 for r in results if r['outcome'] == 'won'), sum(1 for r in results if r['outcome'] == 'lost')
    stats = {'won': won, 'lost': lost, 'win_rate': round(won * 100 / (won + lost)) if won + lost else None,
             'average_rank': round(sum(ranks) / len(ranks), 1) if ranks else None, 'ranked_in': len(ranks),
             'closing_soon': sum(1 for e in auctions if e['closes_at'] and now < e['closes_at'] <= now + timedelta(hours=2)),
             'live': sum(1 for e in auctions if e['status'] == 'live')}
    tasks = []
    for row in db.scalars(select(m.Contract).where(m.Contract.company_id == user.company_id, m.Contract.supplier_id == supplier_id, m.Contract.status == 'sent')):
        tasks.append({'kind': 'contract', 'id': row.id, 'text': f'Accept or reject {row.code}', 'due_at': row.respond_by})
    for row in db.scalars(select(m.Contract).where(m.Contract.company_id == user.company_id, m.Contract.supplier_id == supplier_id, m.Contract.status == 'extras_quote')):
        tasks.append({'kind': 'contract', 'id': row.id, 'text': f'Quote extra items on {row.code}', 'due_at': row.respond_by})
    for x in db.scalars(select(m.Case).where(m.Case.company_id == user.company_id, m.Case.supplier_id == supplier_id, m.Case.status == 'open', m.Case.waiting_on == 'supplier')):
        tasks.append({'kind': 'case', 'id': x.id, 'text': f'Reply to {x.code} · {x.subject}', 'due_at': x.due_at})
    contracts = [contract_summary(db, r) for r in db.scalars(select(m.Contract).where(m.Contract.company_id == user.company_id, m.Contract.supplier_id == supplier_id,
                                                                                      m.Contract.status.in_(SUPPLIER_STATES)).order_by(m.Contract.created_at.desc())) if supplier_sees(r)]
    return c.encode({'supplier': db.get(master.Supplier, supplier_id).name, 'invitations': invitations, 'auctions': auctions, 'results': results,
                     'tasks': tasks, 'contracts': contracts, 'stats': stats})


SUPPLIER_STATES = ('extras_quote', 'extras_quoted', 'sent', 'accepted', 'declined', 'not_accepted', 'cancelled')


def supplier_sees(row):
    """A contract cancelled before it reached the supplier (never sent, never quoted) stays internal."""
    return row.status != 'cancelled' or bool(row.response.get('sent_at') or row.response.get('quote_requested_at'))


def supplier_contract(db, ident, user):
    supplier_id = supplier_of(db, user)
    row = own_contract(db, ident, user)
    if row.supplier_id != supplier_id or row.status not in SUPPLIER_STATES or not supplier_sees(row): fail(404, 'record_not_found', 'This record does not exist in your company.')
    return row


def supplier_contract_view(db, row, user):
    v = version_of(db, row); item = db.get(am.Auction, row.auction_id)
    po = db.get(pm.Document, row.purchase_order_id) if row.purchase_order_id else None
    return c.encode({'id': row.id, 'code': row.code, 'status': row.status, 'version': row.version, 'auction_code': item.code, 'auction_title': item.title,
                     'purchase_order_code': po.code if po else None, 'buyer': db.get(Company, row.company_id).name,
                     'terms': v.terms, 'lines': v.lines, 'subtotal': v.subtotal, 'tax': v.tax, 'total': v.total, 'respond_by': row.respond_by,
                     'history': row.response.get('history', []), 'decision': row.response.get('decision'), 'number': row.current,
                     'awarded_value': split_value(v.lines)[0], 'extra_value': split_value(v.lines)[1],
                     'document_sha256': contract_digest(row, v), 'signature': row.response.get('signature'),
                     'attachments': files_out(row.response.get('attachments', [])),
                     'doc_types': DOC_TYPES, 'signer_email': mask(user.email), 'signer_phone': mask_phone(supplier_phone(db, row)),
                     'sms_ready': sms_ready(), 'bid_value': bid_value(v.lines),
                     'signed_copy': {'filename': row.response['signed']['filename']} if row.response.get('signed') else None})


# ---- Supplier e-signature (one-time code by email) -----------------------------------------------------------

SIGN_MINUTES, SIGN_TRIES, SIGN_PER_HOUR, SIGN_GAP_SECONDS = 10, 5, 5, 60


def mask(email):
    name, _, domain = (email or '').partition('@')
    return (name[:2] + '•' * max(1, len(name) - 2) + '@' + domain) if domain else ''


def mask_phone(phone):
    digits = ''.join(ch for ch in (phone or '') if ch.isdigit())
    return ('•' * max(0, len(digits) - 4) + digits[-4:]) if len(digits) >= 8 else ''


def supplier_phone(db, row):
    return (db.get(master.Supplier, row.supplier_id).phone or '').strip()


def sms_ready():
    """SMS signing codes are offered when a provider is configured, and simulated (code on screen) on test systems."""
    from app.core.config import get_settings
    s = get_settings()
    return bool(s.sms_provider) or s.environment != 'production'


def contract_digest(row, v):
    """Fingerprint of exactly what the supplier is signing: version, parties, terms, lines and totals."""
    return c.digest({'contract': str(row.id), 'code': row.code, 'number': v.number, 'terms': v.terms, 'lines': v.lines,
                     'subtotal': v.subtotal, 'tax': v.tax, 'total': v.total})


def code_hash(row, user, code):
    import hmac, hashlib
    from app.core.config import get_settings
    return hmac.new(get_settings().jwt_secret.encode(), f'bidnet-sign:{row.id}:{user.id}:{code}'.encode(), hashlib.sha256).hexdigest()


def sign_code(db, row, user, channel='email'):
    """Issue a 6-digit signing code for this contract to the signed-in supplier user. Older codes stop working."""
    import secrets
    if row.status != 'sent': fail(409, 'bidnet_contract_state', 'This contract is not waiting for your answer.')
    if channel not in ('email', 'sms'): fail(422, 'bidnet_sign_channel', 'Choose email or SMS.')
    if channel == 'sms':
        if not sms_ready(): fail(409, 'bidnet_sms_off', 'SMS codes are not switched on yet. Ask for the code by email.')
        if not mask_phone(supplier_phone(db, row)): fail(409, 'bidnet_sms_phone', 'Your company has no mobile number on file with the buyer. Ask for the code by email, or ask the buyer to update it.')
    now = utcnow()
    recent = list(db.scalars(select(m.SignCode).where(m.SignCode.contract_id == row.id, m.SignCode.user_id == user.id,
                                                      m.SignCode.created_at > now - timedelta(hours=1)).order_by(m.SignCode.created_at)))
    if len(recent) >= SIGN_PER_HOUR: fail(429, 'bidnet_sign_code_limit', 'Too many codes asked for this contract. Try again in an hour.')
    if recent and recent[-1].created_at > now - timedelta(seconds=SIGN_GAP_SECONDS): fail(429, 'bidnet_sign_code_wait', 'Wait a minute before asking for another code.')
    for old in recent:
        if old.used_at is None and old.expires_at > now: old.expires_at = now
    code = f'{secrets.randbelow(10 ** 6):06d}'
    db.add(m.SignCode(company_id=row.company_id, contract_id=row.id, user_id=user.id, code_hash=code_hash(row, user, code), channel=channel,
                     expires_at=now + timedelta(minutes=SIGN_MINUTES)))
    db.flush()
    return code


def deliver_code(db, row, user, code, channel='email'):
    """Email or text the code. Without email or SMS set up, outside production the code goes to the log and back to the
    screen. Returns (sent_to, code_for_screen)."""
    import logging
    from email.message import EmailMessage
    from app.core.config import get_settings
    from app.services.mail import submit, reserved_address
    s = get_settings()
    if channel == 'sms':
        from app.reclaim.phone import send_sms
        phone = supplier_phone(db, row)
        send_sms(phone, f'{code} is your code to sign contract {row.code} on NexaHORECA BIDNET. Valid {SIGN_MINUTES} min. Do not share it.')
        return mask_phone(phone), (code if not s.sms_provider and s.environment != 'production' else None)
    sent_to = mask(user.email)
    if s.mail_enabled and not reserved_address(user.email):
        message = EmailMessage(); message['Subject'] = f'Your signing code for {row.code}'
        message['From'] = f'NexaHORECA BIDNET <{s.mail_from_email}>'; message['To'] = user.email
        message.set_content(f'Hello {user.full_name},\n\nYour one-time code to sign contract {row.code} is {code}. It works once and expires in {SIGN_MINUTES} minutes.\n\n'
                            'If you did not ask for it, do not share it with anyone and tell the buyer.\n')
        try:
            submit(message, s); return sent_to, None
        except Exception: logging.getLogger(__name__).exception('BIDNET signing code email could not be sent')
    if s.environment != 'production':
        logging.getLogger(__name__).warning('Email is not configured. BIDNET signing code for %s on %s: %s', user.email, row.code, code)
        return sent_to, code
    return sent_to, None


def check_code(db, row, user, code):
    import hmac
    now = utcnow()
    found = db.scalar(select(m.SignCode).where(m.SignCode.contract_id == row.id, m.SignCode.user_id == user.id, m.SignCode.used_at.is_(None),
                                               m.SignCode.expires_at > now).order_by(m.SignCode.created_at.desc()).with_for_update())
    if not found or found.attempts >= SIGN_TRIES: fail(422, 'bidnet_sign_code_expired', 'Ask for a new signing code: the last one expired, was used or had too many wrong tries.')
    if not hmac.compare_digest(found.code_hash, code_hash(row, user, (code or '').strip())):
        found.attempts += 1; left = SIGN_TRIES - found.attempts; db.commit()
        fail(422, 'bidnet_sign_code_wrong', f'That code is not right. {left} tries left.')
    found.used_at = now
    return found.channel or 'email'


def respond(db, row, data, files, user, client):
    """Accept (e-sign) or reject. Accepting needs the authorised-signatory declaration, the signer's name and title and
    the one-time code; the signature records who, when, from where and the fingerprint of the version signed."""
    from app.documents import storage
    if int(data.version) != row.version: fail(409, 'edit_conflict', 'This record changed since you opened it. Reload it before saving again.')
    if row.status != 'sent': fail(409, 'bidnet_contract_state', 'This contract is not waiting for your answer.')
    comments = (data.comments or '').strip()[:2000]
    signer, title = (data.signer_name or '').strip()[:150], (data.signer_title or '').strip()[:120]
    if data.decision not in ('accept', 'reject'): fail(422, 'bidnet_response', 'Accept or reject the contract.')
    if len(signer) < 3 or len(title) < 2: fail(422, 'bidnet_signer', 'Give your full name and designation.')
    if data.decision == 'reject' and len(comments) < 10: fail(422, 'bidnet_response_reason', 'Give a reason for rejecting (at least 10 characters).')
    if len(files) > 5: fail(422, 'bidnet_attachments', 'Attach at most 5 files.')
    checked = [(storage.validate(filename, raw), raw) for raw, filename in files if raw]
    now = utcnow(); v = version_of(db, row)
    signature = None
    if data.decision == 'accept':
        if not data.authorised: fail(422, 'bidnet_authorised', 'Confirm that you are authorised to sign for your company.')
        channel = check_code(db, row, user, data.code)
        sent_to = mask_phone(supplier_phone(db, row)) if channel == 'sms' else mask(user.email)
        signature = {'name': signer, 'title': title, 'user_id': str(user.id), 'email': user.email, 'at': now.isoformat(), 'ip': client.get('ip', ''),
                     'user_agent': (client.get('user_agent') or '')[:300], 'method': f'{channel}_otp', 'sent_to': sent_to,
                     'version_number': v.number, 'document_sha256': contract_digest(row, v)}
    attachments = [{'id': uuid.uuid4().hex, 'filename': name, 'mime': mime, 'sha256': sha, 'size': len(raw), 'key': storage.write(user.company_id, raw),
                    'uploaded_by': str(user.id), 'uploaded_at': now.isoformat()} for (name, mime, sha), raw in checked]
    text = (f"E-signed by {signer} ({title}) with a one-time code sent by {'SMS' if signature['method'] == 'sms_otp' else 'email'} to {signature['sent_to']}" if signature else f'Rejected by {signer} ({title})') \
        + (f': “{comments}”' if comments else '') + (f'; {len(attachments)} file(s) attached' if attachments else '')
    row.response = {**row.response, 'decision': data.decision, 'comments': comments, 'by': str(user.id), 'at': now.isoformat(), 'signer': {'name': signer, 'title': title},
                    'history': [*row.response.get('history', []), {'at': now.isoformat(), 'text': text}],
                    'attachments': [*row.response.get('attachments', []), *attachments], **({'signature': signature} if signature else {})}
    if signature:
        row.status = 'accepted'; row.version += 1; db.flush()
        sync_po(db, row, v, user)
    else:
        db.flush()
        cm.not_accepted(db, row, 'non_acceptance', f'Rejected by {signer} ({title}): {comments}', user)


def sync_po(db, row, v, user):
    """On signature, bring the draft PO in line with the signed contract: adjusted quantities of awarded items and the
    agreed extra items. Only then can the PO be released."""
    from app.procurement import common as pc
    po = po_of(db, row, lock=True)
    if not po: return
    if po.status != 'draft': fail(409, 'bidnet_po_released', f'Purchase order {po.code} was released before signature. Ask the buyer to resolve it.')
    by_source = po_line_map(db, po)
    for line in v.lines:
        if line.get('extra'): continue
        target = by_source.get(str(line['source_line_id']))
        if not target: fail(409, 'bidnet_po_line', f"{line.get('item')} is not on purchase order {po.code}. Ask the buyer to resolve it.")
        qty = D(line['quantity'])
        if qty != target.quantity:
            target.quantity, target.base_quantity = qty, qty * target.factor
            target.net_amount = pc.money(db, user, qty * target.unit_price * (1 - target.discount_percent / 100))
            target.tax_amount = pc.money(db, user, target.net_amount * target.tax_rate / 100)
            target.data = {**target.data, 'contract_id': str(row.id), 'bid_quantity': line.get('bid_quantity')}
    for line in v.lines:
        if not (line.get('extra') and line.get('quote_state') == 'accepted'): continue
        product = pc.product(db, uuid.UUID(line['product_id']), user)
        added = pc.line(db, user, po, product, db.get(master.Uom, uuid.UUID(line['uom_id'])), D(line['quantity']), D(line['factor']),
                        unit_price=D(line['unit_price']), tax=D(line['tax_rate']))
        added.data = {**added.data, 'contract_id': str(row.id), 'contract_extra': True, 'contract_line_id': line['line_id']}
    db.flush()
    rows = list(db.scalars(select(pm.Line).where(pm.Line.document_id == po.id)))
    net, tax = sum((x.net_amount for x in rows), D(0)), sum((x.tax_amount for x in rows), D(0))
    data = po.data or {}
    charges = D(str(data.get('freight', 0))) + D(str(data.get('other_charges', 0)))
    po.total_amount = net + charges + tax + pc.money(db, user, charges * D(str(data.get('charges_tax_rate', 0))) / 100)
    po.data = {**data, 'contract_id': str(row.id), 'contract_code': row.code, 'contract_version': v.number, 'contract_signed_at': utcnow().isoformat(),
               'landed_cost': str(po.total_amount)}
    po.version += 1
    pc.event(db, user, po, 'po.contract_signed', note=f'Updated to signed contract {row.code} version {v.number}',
             data={'contract_id': str(row.id), 'version': v.number, 'total': str(po.total_amount)})


def supplier_cases(db, user):
    supplier_id = supplier_of(db, user)
    auctions = select(am.Participant.auction_id).where(am.Participant.supplier_id == supplier_id, am.Participant.participation != 'revoked')
    rows = db.scalars(select(m.Case).where(m.Case.company_id == user.company_id,
                                           (m.Case.supplier_id == supplier_id) | ((m.Case.kind == 'clarification') & m.Case.auction_id.in_(auctions)))
                      .order_by(m.Case.created_at.desc()).limit(200))
    out = []
    for r in rows:
        view = case_out(db, r, 'supplier', supplier_id)
        if view['own'] or any(x['side'] == 'buyer' for x in view['messages']): out.append(view)  # other suppliers' clarifications only once answered
    return {'items': out}


def supplier_case(db, ident, user):
    supplier_id = supplier_of(db, user)
    row = company_record(db, m.Case, ident, user.company_id, lock=True)
    if row.supplier_id != supplier_id: fail(404, 'record_not_found', 'This record does not exist in your company.')
    return row, supplier_id
