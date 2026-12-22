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
from . import models as m

# ---- Team, roles and duties ---------------------------------------------------------------------------------

LANES = ('Procurement', 'Manager', 'Legal', 'Finance')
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
    if data.lane not in LANES: fail(422, 'bidnet_lane', 'Choose Procurement, Manager, Legal or Finance.')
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

DEFAULT_CHAIN = {'id': None, 'name': 'Default chain', 'match': 'all', 'conditions': [], 'priority': 1000, 'is_active': True,
                 'steps': [{'name': 'Procurement review', 'lane': 'Procurement', 'kind': 'review', 'parallel': False},
                           {'name': 'Manager approval', 'lane': 'Manager', 'kind': 'approval', 'parallel': False}]}
FIELDS = {'amount': ('>=', '<'), 'category': ('in', 'not_in'), 'region': ('is', 'is_not'), 'payment_terms_changed': ('is',)}
STATE_REGION = {**dict.fromkeys(['delhi', 'haryana', 'punjab', 'chandigarh', 'himachal pradesh', 'jammu and kashmir', 'ladakh', 'uttarakhand', 'uttar pradesh', 'rajasthan'], 'North'),
                **dict.fromkeys(['karnataka', 'kerala', 'tamil nadu', 'andhra pradesh', 'telangana', 'puducherry', 'lakshadweep'], 'South'),
                **dict.fromkeys(['west bengal', 'odisha', 'bihar', 'jharkhand', 'assam', 'sikkim', 'meghalaya', 'tripura', 'mizoram', 'manipur', 'nagaland', 'arunachal pradesh', 'andaman and nicobar islands'], 'East'),
                **dict.fromkeys(['maharashtra', 'gujarat', 'goa', 'madhya pradesh', 'chhattisgarh', 'dadra and nagar haveli and daman and diu'], 'West')}
CITY_REGION = {**dict.fromkeys(['mumbai', 'pune', 'thane', 'nagpur', 'ahmedabad', 'surat', 'vadodara', 'goa', 'indore', 'bhopal', 'bhiwandi', 'nashik'], 'West'),
               **dict.fromkeys(['bengaluru', 'bangalore', 'chennai', 'hyderabad', 'kochi', 'coimbatore', 'mysuru', 'visakhapatnam'], 'South'),
               **dict.fromkeys(['delhi', 'new delhi', 'noida', 'gurgaon', 'gurugram', 'jaipur', 'lucknow', 'chandigarh', 'agra', 'dehradun'], 'North'),
               **dict.fromkeys(['kolkata', 'bhubaneswar', 'patna', 'guwahati', 'ranchi'], 'East')}


def check_chain(data):
    if not data.name.strip(): fail(422, 'bidnet_chain_name', 'Give the chain a name.')
    if not data.steps: fail(422, 'bidnet_chain_steps', 'A chain needs at least one step.')
    for step in data.steps:
        if not step.name.strip() or step.lane not in LANES or step.kind not in ('review', 'approval'):
            fail(422, 'bidnet_chain_step', 'Each step needs a name, a lane (Procurement, Manager, Legal or Finance) and a kind (review or approval).')
    for cond in data.conditions:
        if cond.op not in FIELDS.get(cond.field, ()): fail(422, 'bidnet_chain_condition', f'Unsupported condition: {cond.field} {cond.op}.')
        if cond.field == 'amount':
            try: D(cond.value)
            except Exception: fail(422, 'bidnet_chain_condition', 'Amount conditions need a number.')
        if cond.field == 'payment_terms_changed' and cond.value not in ('true', 'false'): fail(422, 'bidnet_chain_condition', 'Use yes or no.')


def chain_out(row):
    return c.encode({'id': row.id, 'name': row.name, 'match': row.match, 'steps': row.steps, 'conditions': row.conditions, 'priority': row.priority,
                     'is_active': row.is_active, 'version': row.version})


def chains(db, user):
    rows = db.scalars(select(m.ApprovalChain).where(m.ApprovalChain.company_id == user.company_id).order_by(m.ApprovalChain.priority, m.ApprovalChain.created_at))
    return {'items': [chain_out(r) for r in rows], 'default': DEFAULT_CHAIN, 'lanes': LANES, 'can_manage': c.permitted(user, 'auctions.manage')}


def save_chain(db, data, user, ident=None):
    check_chain(data)
    values = dict(name=data.name.strip(), match=data.match, steps=[s.model_dump() for s in data.steps], conditions=[x.model_dump() for x in data.conditions],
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


def rank(offers, weights, scores):
    total_weight = sum(weights.values())
    eligible = [o for o in offers if o['eligible']]
    lowest = min((D(o['net_total']) for o in eligible), default=None)
    out = []
    for o in eligible:
        given = scores.get(o['supplier_id'], {})
        parts = {'price': float(lowest / D(o['net_total']) * 100) if lowest else 0.0}
        for key in SCORE_FIELDS: parts[key] = float(given.get(key) or 0)
        score = sum(parts[k] * weights[k] for k in CRITERIA) / total_weight if total_weight else 0.0
        out.append({**o, 'parts': parts, 'score': round(score, 2), 'entered': given})
    out.sort(key=lambda r: (-r['score'], D(r['net_total'])))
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
    ranked = rank(view['offers'], weights, scores)
    return c.encode({'auction': {'id': item.id, 'code': item.code, 'title': item.title, 'status': item.status, 'version': item.version,
                                 'revision': item.revision, 'starting_price': starting_price(item)},
                     'offers': view['offers'], 'ranked': ranked, 'awards': view['awards'], 'issue': view['issue'], 'can_recommend': view['can_recommend'],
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
    if top and chosen['bid_id'] != top['bid_id'] and len(row.comment) < 10:
        fail(422, 'bidnet_comment', 'Explain in at least 10 characters why you are not recommending the top-scored supplier.')
    justification = row.comment or f"Top weighted score {chosen['score']:.1f} (price {row.weights['price']}%, technical {row.weights['technical']}%, commercial {row.weights['commercial']}%, delivery {row.weights['delivery']}%)."
    award = aw.recommend(db, item, SimpleNamespace(version=item.version, bid_id=row.selected_bid_id, justification=justification), user)
    row.award_id = uuid.UUID(str(award['id'])); row.version += 1
    db.flush()
    return scorecard(db, item, user)


# ---- Contracts ----------------------------------------------------------------------------------------------

def next_code(db, model, user, prefix, width=4, where=()):
    year = utcnow().year
    start = f'{prefix}-{year}-'
    count = db.scalar(select(func.count()).select_from(model).where(model.company_id == user.company_id, model.code.like(start + '%'), *where)) or 0
    return f'{start}{count + 1:0{width}d}'


def price_lines(lines, charges_tax_rate):
    """Recalculate net and tax from quantities and unit prices. Returns lines, subtotal, tax."""
    out, net, tax = [], D(0), D(0)
    for line in lines:
        amount = money(D(line['quantity']) * D(line['unit_price']))
        gst = money(amount * D(line['tax_rate']) / 100)
        out.append({**line, 'net_amount': str(amount), 'tax_amount': str(gst)}); net += amount; tax += gst
    return out, net, tax


def totals(lines, terms):
    priced, net, tax = price_lines(lines, terms['charges_tax_rate'])
    charges = D(terms.get('freight') or 0) + D(terms.get('other_charges') or 0)
    charges_tax = money(charges * D(terms['charges_tax_rate']) / 100)
    return priced, net + charges, tax + charges_tax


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
    return {'number': v.number, 'label': v.label, 'terms': v.terms, 'lines': v.lines, 'documents': [{k: d[k] for k in ('id', 'filename', 'size', 'uploaded_at') if k in d} for d in v.documents],
            'subtotal': v.subtotal, 'tax': v.tax, 'total': v.total, 'change_reason': v.change_reason, 'created_by': name_of(db, v.created_by), 'created_at': v.created_at}


def step_out(db, s):
    return {'id': s.id, 'number': s.number, 'position': s.position, 'stage': s.stage, 'name': s.name, 'lane': s.lane, 'kind': s.kind, 'state': s.state,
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
    if member.lane != step.lane: return f'This step is for the {step.lane} lane; you are in {member.lane}.'
    if step.kind == 'approval' and member.approval_limit < version_of(db, row).subtotal: return 'The contract value is above your approval limit.'
    if any(s.decided_by == user.id and s.id != step.id for s in steps_of(db, row)): return 'You have already decided another step of this version.'
    return ''


def contract_detail(db, row, user):
    versions = list(db.scalars(select(m.ContractVersion).where(m.ContractVersion.contract_id == row.id).order_by(m.ContractVersion.number)))
    history = list(db.scalars(select(m.ContractStep).where(m.ContractStep.contract_id == row.id).order_by(m.ContractStep.number, m.ContractStep.position)))
    current = [s for s in steps_of(db, row) if s.state == 'current']
    mine = next((s for s in current if not can_decide(db, row, s, user)), None)
    award = db.get(am.Award, row.award_id)
    bid = db.get(am.Bid, award.bid_id)
    cases = db.scalars(select(m.Case).where(m.Case.contract_id == row.id).order_by(m.Case.created_at.desc()))
    return c.encode({**contract_summary(db, row), 'chain_name': row.chain_name, 'response': {k: v for k, v in row.response.items() if k != 'signed'},
                     'signed_copy': {k: row.response['signed'][k] for k in ('filename', 'size')} if row.response.get('signed') else None,
                     'award_amount': (bid.breakdown or {}).get('delivered_net', bid.total), 'created_by': name_of(db, row.created_by),
                     'versions': [version_out(db, v) for v in versions], 'steps': [step_out(db, s) for s in history],
                     'my_step': step_out(db, mine) if mine else None,
                     'why_not': can_decide(db, row, current[0], user) if current and not mine else '',
                     'cases': [{'id': x.id, 'code': x.code, 'subject': x.subject, 'status': x.status} for x in cases],
                     'can_edit': row.status in ('draft', 'changes_requested', 'rejected') and c.permitted(user, 'auctions.write'),
                     'can_send': row.status == 'approved' and c.permitted(user, 'auctions.write')})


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
    if award.status != 'approved': fail(409, 'bidnet_award_not_approved', 'Contracts are drafted from approved awards only.')
    if db.scalar(select(m.Contract.id).where(m.Contract.award_id == award.id)): fail(409, 'bidnet_contract_exists', 'A contract already exists for this award.')
    item = db.get(am.Auction, award.auction_id); bid = db.get(am.Bid, award.bid_id); breakdown = bid.breakdown or {}
    if not breakdown.get('lots'): fail(409, 'bidnet_award_prices', 'The winning bid has no item prices to start the contract from.')
    lines = []
    for lot in breakdown['lots']:
        for line in lot['lines']:
            lines.append({'source_line_id': line['id'], 'product_id': line.get('product_id'), 'product_code': line.get('product_code', ''), 'item': line.get('product', ''),
                          'description': line.get('description') or '', 'quantity': str(line['quantity']), 'uom': line.get('uom', ''),
                          'unit_price': str(line['unit_price']), 'tax_rate': str(line['tax_rate'])})
    warehouse = db.get(master.Warehouse, uuid.UUID(item.config['warehouse_id']))
    address = warehouse.address or {}
    terms = {'currency': 'INR', 'effective_on': date.today().isoformat(), 'deliver_to': ', '.join(x for x in [warehouse.name, address.get('line1', ''), address.get('city', '')] if x),
             'delivery_on': item.config.get('required_on'), 'delivery': f"Deliver by {item.config.get('required_on')}",
             'payment': f"{item.config.get('payment_term_days')} days", 'warranty': '', 'freight': str(breakdown.get('freight', '0')),
             'other_charges': str(breakdown.get('other_charges', '0')), 'charges_tax_rate': str(breakdown.get('charges_tax_rate', '0'))}
    priced, subtotal, tax = totals(lines, terms)
    c.lock(db, user)
    row = m.Contract(company_id=user.company_id, code=next_code(db, m.Contract, user, 'CT'), auction_id=item.id, award_id=award.id, supplier_id=award.supplier_id,
                     purchase_order_id=award.purchase_order_id, created_by=user.id, response={})
    db.add(row); db.flush()
    db.add(m.ContractVersion(company_id=user.company_id, contract_id=row.id, number=1, label='Initial draft from the award', terms=terms, lines=priced,
                             documents=[], subtotal=subtotal, tax=tax, total=subtotal + tax, created_by=user.id))
    db.flush()
    return contract_detail(db, row, user)


def edit_contract(db, ident, data, user):
    require_duty(db, user, 'draft')
    row = own_contract(db, ident, user, True); check_version(row, data.version)
    if row.status not in ('draft', 'changes_requested', 'rejected'): fail(409, 'bidnet_contract_locked', 'Only drafts, or contracts sent back for changes, can be edited.')
    current = version_of(db, row)
    by_id = {l['source_line_id']: l for l in current.lines}
    if sorted(by_id) != sorted(str(l.source_line_id) for l in data.lines): fail(422, 'bidnet_contract_lines', 'Keep every awarded item; change only quantities and prices.')
    lines = []
    for l in data.lines:
        if l.quantity <= 0 or l.unit_price < 0: fail(422, 'bidnet_contract_line', 'Quantities must be above zero and prices cannot be negative.')
        lines.append({**by_id[str(l.source_line_id)], 'quantity': format(l.quantity, 'f'), 'unit_price': format(l.unit_price, 'f')})
    terms = {**current.terms, **{k: v.strip() if isinstance(v, str) else v for k, v in data.terms.model_dump().items()}}
    for key in ('freight', 'other_charges'):
        if D(str(terms[key])) < 0: fail(422, 'bidnet_contract_charges', 'Charges cannot be negative.')
        terms[key] = str(terms[key])
    priced, subtotal, tax = totals(lines, terms)
    award_amount = D(str((db.get(am.Bid, db.get(am.Award, row.award_id).bid_id).breakdown or {}).get('delivered_net', '0')))
    reason = data.change_reason.strip()
    if subtotal != award_amount and len(reason) < 10: fail(422, 'bidnet_change_reason', 'The value differs from the winning bid: give a reason (at least 10 characters) for approvers.')
    submitted = bool(steps_of(db, row))
    if submitted:
        row.current += 1
        db.add(m.ContractVersion(company_id=user.company_id, contract_id=row.id, number=row.current, label=data.label.strip() or 'Terms updated', terms=terms, lines=priced,
                                 documents=list(current.documents), subtotal=subtotal, tax=tax, total=subtotal + tax, change_reason=reason, created_by=user.id))
        row.status = 'draft'
    else:
        current.terms, current.lines, current.subtotal, current.tax, current.total, current.change_reason = terms, priced, subtotal, tax, subtotal + tax, reason
        if data.label.strip(): current.label = data.label.strip()
    row.version += 1; db.flush()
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
        doc = row.response.get('signed')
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
    chain = pick_chain(db, user, contract_facts(db, row, version))
    position = 0
    for number, stage in enumerate(stages(chain['steps']), 1):
        for step in stage:
            position += 1
            db.add(m.ContractStep(company_id=user.company_id, contract_id=row.id, number=row.current, position=position, stage=number, name=step['name'],
                                  lane=step['lane'], kind=step['kind'], state='current' if number == 1 else 'waiting'))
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
    if data.action == 'approve':
        step.state = 'approved'
        if all(s.state == 'approved' for s in steps if s.stage == step.stage):
            following = [s for s in steps if s.stage == step.stage + 1]
            for s in following: s.state = 'current'
            if not following: row.status = 'approved'
    else:
        step.state = 'rejected' if data.action == 'reject' else 'changes_requested'
        for s in steps:
            if s.state in ('current', 'waiting') and s.id != step.id: s.state = 'skipped'
        row.status = 'rejected' if data.action == 'reject' else 'changes_requested'
    row.version += 1; db.flush()
    return contract_detail(db, row, user)


def send_contract(db, ident, data, user):
    require_duty(db, user, 'draft')
    row = own_contract(db, ident, user, True); check_version(row, data.version)
    if row.status != 'approved': fail(409, 'bidnet_contract_state', 'Only fully approved contracts can be sent to the supplier.')
    days = data.respond_in_days
    if not 1 <= days <= 30: fail(422, 'bidnet_respond_by', 'Give the supplier 1 to 30 days to respond.')
    row.respond_by = utcnow() + timedelta(days=days); row.status = 'sent'
    row.response = {'history': [*row.response.get('history', []), {'at': utcnow().isoformat(), 'text': f'Version {row.current} sent to the supplier by {user.full_name}'}]}
    row.version += 1; db.flush()
    return contract_detail(db, row, user)


# ---- Clarifications and disputes ----------------------------------------------------------------------------

SLA_HOURS = {'clarification': 24, 'technical': 48, 'dispute': 24}
PREFIX = {'clarification': 'Q', 'technical': 'Q', 'dispute': 'D'}


def case_out(db, row, viewer='buyer', supplier_id=None):
    msgs = db.scalars(select(m.CaseMessage).where(m.CaseMessage.case_id == row.id).order_by(m.CaseMessage.created_at, m.CaseMessage.id))
    own = viewer == 'buyer' or supplier_id == row.supplier_id
    messages = []
    for x in msgs:
        if viewer == 'supplier' and (x.side == 'internal' or (not own and x.side == 'supplier')): continue
        author = 'You' if viewer == 'supplier' and x.side == 'supplier' else name_of(db, x.author_id)
        if viewer == 'supplier' and x.side == 'buyer': author = 'Buyer'
        messages.append({'id': x.id, 'side': x.side, 'from': author, 'at': x.created_at, 'body': x.body})
    auction = db.get(am.Auction, row.auction_id) if row.auction_id else None
    contract = db.get(m.Contract, row.contract_id) if row.contract_id else None
    out = {'id': row.id, 'code': row.code, 'kind': row.kind, 'subject': row.subject, 'status': row.status, 'waiting_on': row.waiting_on, 'due_at': row.due_at,
           'auction_code': auction.code if auction else None, 'contract_code': contract.code if contract else None, 'contract_id': row.contract_id,
           'converted_to': row.converted_to, 'version': row.version, 'created_at': row.created_at, 'messages': messages, 'own': own}
    if viewer == 'buyer' or own: out['supplier'] = db.get(master.Supplier, row.supplier_id).name
    return c.encode(out)


def cases(db, user, status='open'):
    query = select(m.Case).where(m.Case.company_id == user.company_id)
    if status: query = query.where(m.Case.status == status)
    rows = db.scalars(query.order_by(m.Case.due_at.asc().nulls_last(), m.Case.created_at.desc()).limit(200))
    return {'items': [case_out(db, r) for r in rows]}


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
    if side == 'buyer': require_duty(db, user, 'answer')
    auction, contract, supplier_id = link_case(db, data, user, supplier_id)
    c.lock(db, user)
    prefix = PREFIX[data.kind]
    count = db.scalar(select(func.count()).select_from(m.Case).where(m.Case.company_id == user.company_id, m.Case.code.like(prefix + '-%'))) or 0
    row = m.Case(company_id=user.company_id, code=f'{prefix}-{count + 1:03d}', kind=data.kind, subject=data.subject.strip()[:300], auction_id=auction.id,
                 contract_id=contract.id if contract else None, supplier_id=supplier_id, created_by=user.id,
                 waiting_on='supplier' if side == 'buyer' else 'buyer', due_at=utcnow() + timedelta(hours=SLA_HOURS[data.kind]))
    db.add(row); db.flush()
    db.add(m.CaseMessage(company_id=user.company_id, case_id=row.id, side=side, author_id=user.id, body=data.body.strip(), attachments=[]))
    db.flush()
    return row


def post_message(db, row, data, user, side):
    check_version(row, data.version)
    if row.status != 'open': fail(409, 'bidnet_case_closed', 'This thread is closed.')
    if not data.body.strip(): fail(422, 'bidnet_case_text', 'Write a message.')
    if side in ('buyer', 'internal'): require_duty(db, user, 'answer')
    db.add(m.CaseMessage(company_id=row.company_id, case_id=row.id, side=side, author_id=user.id, body=data.body.strip(), attachments=[]))
    if side == 'buyer': row.waiting_on, row.due_at = 'supplier', utcnow() + timedelta(hours=SLA_HOURS[row.kind])
    elif side == 'supplier': row.waiting_on, row.due_at = 'buyer', utcnow() + timedelta(hours=SLA_HOURS[row.kind])
    row.version += 1; db.flush()


def close_case(db, row, data, user):
    check_version(row, data.version); require_duty(db, user, 'answer')
    if row.status != 'open': fail(409, 'bidnet_case_closed', 'This thread is already closed.')
    row.status, row.waiting_on, row.due_at = 'closed', 'nobody', None; row.version += 1; db.flush()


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
    tasks = []
    for row in db.scalars(select(m.Contract).where(m.Contract.company_id == user.company_id, m.Contract.supplier_id == supplier_id, m.Contract.status == 'sent')):
        tasks.append({'kind': 'contract', 'id': row.id, 'text': f'Accept or reject {row.code}', 'due_at': row.respond_by})
    for x in db.scalars(select(m.Case).where(m.Case.company_id == user.company_id, m.Case.supplier_id == supplier_id, m.Case.status == 'open', m.Case.waiting_on == 'supplier')):
        tasks.append({'kind': 'case', 'id': x.id, 'text': f'Reply to {x.code} · {x.subject}', 'due_at': x.due_at})
    contracts = [contract_summary(db, r) for r in db.scalars(select(m.Contract).where(m.Contract.company_id == user.company_id, m.Contract.supplier_id == supplier_id,
                                                                                      m.Contract.status.in_(('sent', 'accepted', 'declined'))).order_by(m.Contract.created_at.desc()))]
    return c.encode({'supplier': db.get(master.Supplier, supplier_id).name, 'invitations': invitations, 'auctions': auctions, 'results': results,
                     'tasks': tasks, 'contracts': contracts})


def supplier_contract(db, ident, user):
    supplier_id = supplier_of(db, user)
    row = own_contract(db, ident, user)
    if row.supplier_id != supplier_id or row.status not in ('sent', 'accepted', 'declined'): fail(404, 'record_not_found', 'This record does not exist in your company.')
    return row


def supplier_contract_view(db, row, user):
    v = version_of(db, row); item = db.get(am.Auction, row.auction_id)
    po = db.get(pm.Document, row.purchase_order_id) if row.purchase_order_id else None
    return c.encode({'id': row.id, 'code': row.code, 'status': row.status, 'version': row.version, 'auction_code': item.code, 'auction_title': item.title,
                     'purchase_order_code': po.code if po else None, 'buyer': db.get(Company, row.company_id).name,
                     'terms': v.terms, 'lines': v.lines, 'subtotal': v.subtotal, 'tax': v.tax, 'total': v.total, 'respond_by': row.respond_by,
                     'history': row.response.get('history', []), 'decision': row.response.get('decision'),
                     'signed_copy': {'filename': row.response['signed']['filename']} if row.response.get('signed') else None})


def respond(db, row, decision, comments, version, raw, filename, user):
    from app.documents import storage
    if int(version) != row.version: fail(409, 'edit_conflict', 'This record changed since you opened it. Reload it before saving again.')
    if row.status != 'sent': fail(409, 'bidnet_contract_state', 'This contract is not waiting for your answer.')
    comments = (comments or '').strip()[:2000]
    if decision not in ('accept', 'reject'): fail(422, 'bidnet_response', 'Accept or reject the contract.')
    if decision == 'reject' and len(comments) < 10: fail(422, 'bidnet_response_reason', 'Give a reason for rejecting (at least 10 characters).')
    signed = None
    if decision == 'accept':
        if not raw: fail(422, 'bidnet_signed_copy', 'Attach the signed copy to accept.')
        name, mime, sha = storage.validate(filename, raw)
        signed = {'filename': name, 'mime': mime, 'sha256': sha, 'size': len(raw), 'key': storage.write(user.company_id, raw), 'uploaded_at': utcnow().isoformat()}
    text = f"{'Accepted' if decision == 'accept' else 'Rejected'} by {user.full_name}" + (f': “{comments}”' if comments else '') + (f'; signed copy {signed["filename"]}' if signed else '')
    row.response = {**row.response, 'decision': decision, 'comments': comments, 'by': str(user.id), 'at': utcnow().isoformat(),
                    'history': [*row.response.get('history', []), {'at': utcnow().isoformat(), 'text': text}], **({'signed': signed} if signed else {})}
    row.status = 'accepted' if decision == 'accept' else 'declined'; row.version += 1; db.flush()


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
