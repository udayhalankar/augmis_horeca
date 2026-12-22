"""BIDNET sourcing rules at three levels, the way sourcing suites (SAP Ariba and others) do it with event templates.

* Company (global): an admin sets each rule's value, the range a buyer or an auction may use, and may lock a rule.
* Buyer: the buying entity's own defaults, within the company range. In phase 1 the only buyer entity is the company
  itself; registered customers become buyer entities in phase 2.
* Auction: values set at auction set-up, within range. They are frozen into the published auction (bidders accept them
  with the terms), so later changes to company or buyer rules never change a published auction.

Which value wins: auction, then buyer, then company, except that a locked company rule always wins.

Some controls are deliberately not rules and cannot be switched off: the winning bid is binding; an auction PO is
released only after the supplier's signed acceptance; re-awarding needs fresh approval and a fresh compliance check;
deviations are always recorded; nothing is deleted."""
from decimal import Decimal as D, InvalidOperation
from sqlalchemy import select
from app.core.security import fail
from app.masters.service import check_version
from . import models as m

LEVELS_ALL = ('company', 'buyer', 'auction')
LEVELS_ENTITY = ('company', 'buyer')

# key: label, kind, default, hard minimum, hard maximum, levels, group, help
CATALOG = {
    'bid_validity_days': ('Bid validity (days)', 'int', 30, 7, 180, LEVELS_ALL, 'Bid commitment',
                          'The winning bid is a firm offer for this many days after bidding closes.'),
    'deposit_mode': ('Bid deposit (EMD)', 'choice', 'off', ('off', 'optional', 'required'), None, LEVELS_ALL, 'Bid commitment',
                     'Off; optional (recorded if a bidder pays one); or required before a bidder may bid. Recorded only: the money is collected outside the system.'),
    'deposit_above': ('Deposit required for auctions starting at or above (₹)', 'money', '0', '0', '100000000000', LEVELS_ALL, 'Bid commitment',
                      'With "required", only auctions whose total starting value reaches this amount need a deposit.'),
    'deposit_basis': ('Deposit basis', 'choice', 'percent', ('fixed', 'percent'), None, LEVELS_ALL, 'Bid commitment',
                      'A fixed amount, or a percentage of the auction starting value.'),
    'deposit_value': ('Deposit amount (₹ or %)', 'money', '2', '0', '100000000000', LEVELS_ALL, 'Bid commitment', ''),
    'respond_days': ('Days the supplier has to sign', 'int', 2, 1, 30, LEVELS_ALL, 'Supplier response',
                     'Default response window when the contract or PO is sent to the supplier.'),
    'reminders': ('Remind the supplier', 'bool', True, None, None, LEVELS_ALL, 'Supplier response',
                  'Halfway through the response window and 24 hours before the deadline.'),
    'escalate_to': ('Also escalate a missed deadline to', 'user', None, None, None, LEVELS_ENTITY, 'Supplier response',
                    'The buyer who drafted the contract is always told; this person is told as well.'),
    'next_bidder': ('Allow "Award to next bidder"', 'bool', True, None, None, LEVELS_ALL, 'If the supplier does not sign',
                    'The next-ranked supplier at its own bid price, with a fresh compliance check and a fresh award approval.'),
    'next_bidder_depth': ('Lowest rank that may be awarded', 'int', 3, 2, 10, LEVELS_ALL, 'If the supplier does not sign', ''),
    'deviation_penalty': ('Score deduction per recorded deviation (points)', 'int', 0, 0, 50, LEVELS_ALL, 'Supplier deviations',
                          'Off (0) by default. Deviations are always recorded and shown; this deducts points in evaluation.'),
    'deviation_months': ('Deviations count for (months)', 'int', 12, 1, 36, ('company',), 'Supplier deviations', ''),
    'quantity_tolerance': ('Quantity change allowed (± % of bid)', 'int', 10, 0, 50, LEVELS_ALL, 'Contract', ''),
    'extras_cap': ('Cap on extra items (% of the award)', 'int', 20, 0, 100, LEVELS_ALL, 'Contract', ''),
}
NUMERIC = ('int', 'money')


def _number(kind, value):
    try: return int(value) if kind == 'int' else D(str(value))
    except (TypeError, ValueError, InvalidOperation): return None


def check_value(key, value, low=None, high=None):
    """Validate one value against the catalogue (and a company range); returns the stored form."""
    label, kind, _, hard_min, hard_max, *_ = CATALOG[key]
    if kind == 'bool':
        if not isinstance(value, bool): fail(422, 'bidnet_rule_value', f'{label}: choose yes or no.')
        return value
    if kind == 'choice':
        if value not in hard_min: fail(422, 'bidnet_rule_value', f'{label}: choose one of {", ".join(hard_min)}.')
        return value
    if kind == 'user':
        return str(value) if value else None
    number = _number(kind, value)
    low = _number(kind, low if low is not None else hard_min); high = _number(kind, high if high is not None else hard_max)
    if number is None or number < low or number > high:
        fail(422, 'bidnet_rule_range', f'{label} must be between {low} and {high}.')
    if kind == 'money' and number != number.quantize(D('0.01')): fail(422, 'bidnet_rule_value', f'{label}: at most 2 decimals.')
    return number if kind == 'int' else format(number, 'f')


def settings_row(db, company_id, lock=False):
    query = select(m.Settings).where(m.Settings.company_id == company_id)
    return db.scalar(query.with_for_update() if lock else query)


def company_rules(db, company_id):
    """{key: {'value', 'min', 'max', 'locked'}} with catalogue defaults filled in."""
    row = settings_row(db, company_id)
    stored = (row.rules if row else None) or {}
    out = {}
    for key, (_, kind, default, hard_min, hard_max, *_rest) in CATALOG.items():
        entry = stored.get(key) or {}
        out[key] = {'value': entry.get('value', default), 'locked': bool(entry.get('locked')),
                    'min': entry.get('min', hard_min if kind in NUMERIC else None), 'max': entry.get('max', hard_max if kind in NUMERIC else None)}
    return out


def buyer_row(db, company_id, buyer_id, lock=False):
    query = select(m.BuyerRules).where(m.BuyerRules.company_id == company_id, m.BuyerRules.buyer_id == buyer_id)
    return db.scalar(query.with_for_update() if lock else query)


def resolve(db, company_id, buyer_id=None, overrides=None):
    """Effective values and where each came from. Raises when an auction value breaks a lock or a range."""
    company = company_rules(db, company_id)
    buyer = (buyer_row(db, company_id, buyer_id).values if buyer_id and buyer_row(db, company_id, buyer_id) else {})
    values, sources = {}, {}
    for key, spec in CATALOG.items():
        levels, rule = spec[5], company[key]
        value, source = rule['value'], 'company'
        if not rule['locked'] and 'buyer' in levels and key in buyer:
            value, source = buyer[key], 'buyer'
        if overrides and key in overrides and overrides[key] is not None:
            if 'auction' not in levels: fail(422, 'bidnet_rule_level', f'{spec[0]} is set by the company, not per auction.')
            given = check_value(key, overrides[key], rule['min'], rule['max'])
            if rule['locked'] and given != value: fail(422, 'bidnet_rule_locked', f'{spec[0]} is locked by the company at {value}.')
            if given != value: value, source = given, 'auction'
        values[key], sources[key] = value, source
    return values, sources


def snapshot(db, company_id, buyer_id, overrides):
    values, sources = resolve(db, company_id, buyer_id, overrides)
    return {'values': values, 'sources': sources, 'buyer_id': str(buyer_id) if buyer_id else None}


def for_auction(db, item):
    """The rules frozen into a published auction; auctions published before rules existed use today's company rules."""
    frozen = (item.config or {}).get('rules')
    if frozen and frozen.get('values'):
        values = dict(frozen['values'])
        for key, spec in CATALOG.items(): values.setdefault(key, spec[2])
        return values
    return resolve(db, item.company_id, item.config.get('buyer_id') if item.config else None)[0]


def deposit_due(values, starting_value):
    """The deposit a bidder must (or may) record for this auction, or None when none applies."""
    if values['deposit_mode'] == 'off': return None
    start = D(str(starting_value))
    if values['deposit_mode'] == 'required' and start < D(str(values['deposit_above'])): return None
    amount = D(str(values['deposit_value']))
    if values['deposit_basis'] == 'percent': amount = (start * amount / 100).quantize(D('0.01'))
    return {'required': values['deposit_mode'] == 'required', 'amount': format(amount, 'f')}


def catalog_out():
    return [{'key': k, 'label': v[0], 'kind': v[1], 'default': v[2], 'choices': list(v[3]) if v[1] == 'choice' else None,
             'hard_min': v[3] if v[1] in NUMERIC else None, 'hard_max': v[4] if v[1] in NUMERIC else None, 'levels': list(v[5]), 'group': v[6], 'help': v[7]}
            for k, v in CATALOG.items()]


def view(db, user, buyer_id):
    row = settings_row(db, user.company_id); brow = buyer_row(db, user.company_id, buyer_id)
    values, sources = resolve(db, user.company_id, buyer_id)
    return {'catalog': catalog_out(), 'company': company_rules(db, user.company_id), 'company_version': row.version if row else 0,
            'buyer': (brow.values if brow else {}), 'buyer_version': brow.version if brow else 0, 'buyer_id': str(buyer_id),
            'effective': values, 'sources': sources}


def save_company(db, data, user):
    """Admin: values, ranges and locks for every rule."""
    current = company_rules(db, user.company_id)
    out = {}
    for key, spec in CATALOG.items():
        given = data.rules.get(key)
        if given is None: out[key] = current[key]; continue
        kind = spec[1]
        low, high = given.get('min', current[key]['min']), given.get('max', current[key]['max'])
        if kind in NUMERIC:
            low = check_value(key, low); high = check_value(key, high)
            if _number(kind, low) > _number(kind, high): fail(422, 'bidnet_rule_range', f'{spec[0]}: the lowest allowed value is above the highest.')
        value = check_value(key, given.get('value', current[key]['value']), low if kind in NUMERIC else None, high if kind in NUMERIC else None)
        if kind == 'user' and value:
            from .service import active_member
            import uuid
            if not active_member(db, user.company_id, uuid.UUID(value)): fail(422, 'bidnet_rule_user', 'Escalate to an active BIDNET team member.')
        out[key] = {'value': value, 'locked': bool(given.get('locked', current[key]['locked'])),
                    **({'min': low, 'max': high} if kind in NUMERIC else {})}
    row = settings_row(db, user.company_id, lock=True)
    if row:
        check_version(row, data.version)
        row.rules, row.updated_by = out, user.id; row.version += 1
    else:
        if data.version not in (0, None): fail(409, 'edit_conflict', 'This record changed since you opened it. Reload it before saving again.')
        from .compliance import DEFAULT, CONTRACT_DEFAULT
        db.add(m.Settings(company_id=user.company_id, compliance=dict(DEFAULT), contract=dict(CONTRACT_DEFAULT), rules=out, updated_by=user.id))
    db.flush()


def save_buyer(db, data, user, buyer_id):
    """Buyer defaults: only rules the company has not locked, within the company range. Empty clears a default."""
    company = company_rules(db, user.company_id)
    out = {}
    for key, value in data.values.items():
        if key not in CATALOG: fail(422, 'bidnet_rule_unknown', 'Unknown rule.')
        spec = CATALOG[key]
        if value is None: continue
        if 'buyer' not in spec[5]: fail(422, 'bidnet_rule_level', f'{spec[0]} is set by the company only.')
        if company[key]['locked']: fail(422, 'bidnet_rule_locked', f'{spec[0]} is locked by the company.')
        out[key] = check_value(key, value, company[key]['min'], company[key]['max'])
    row = buyer_row(db, user.company_id, buyer_id, lock=True)
    if row:
        check_version(row, data.version)
        row.values, row.updated_by = out, user.id; row.version += 1
    else:
        if data.version not in (0, None): fail(409, 'edit_conflict', 'This record changed since you opened it. Reload it before saving again.')
        db.add(m.BuyerRules(company_id=user.company_id, buyer_id=buyer_id, values=out, updated_by=user.id))
    db.flush()
