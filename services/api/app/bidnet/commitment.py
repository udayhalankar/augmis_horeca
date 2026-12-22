"""What happens around the winner's commitment, following SAP Ariba practice:

* The winning bid is binding (always): a firm offer for the bid validity period of the auction's rules.
* The supplier has a response deadline, with reminders and escalation.
* If the supplier rejects, or the deadline passes, the contract becomes "not accepted" (reason recorded), its draft PO
  is cancelled (kept, never deleted) and a deviation is recorded on the supplier. The buyer then either awards the
  next-ranked supplier at that supplier's own bid price (fresh compliance check and fresh award approval) or runs a new
  event (a new approved revision of the auction).
* Withdrawing an award cancels its contract and PO together.
* Deviations are recorded and shown in evaluations; whether to choose such a supplier is the buyer's decision. Blocking
  a supplier stays a manual supplier-master action for severe offences."""
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal as D
from types import SimpleNamespace
from sqlalchemy import select
from app.core.security import fail
from app.db.models import User, utcnow
from app.masters import models as master
from app.masters.service import check_version, company_record
from app.procurement import models as pm
from app.auctions import models as am
from app.sales import common as c
from . import models as m, rules as rl

DEVIATION = {'non_acceptance': 'Did not accept a won award', 'missed_deadline': 'Missed the response deadline on a won award',
             'withdrawn_after_award': 'Withdrew after award', 'other': 'Other deviation'}


def auction_of(db, row): return db.get(am.Auction, row.auction_id)


def rules_of(db, row): return rl.for_auction(db, auction_of(db, row))


def bid_valid_until(db, item):
    """Closing date of bidding plus the bid validity period."""
    values = rl.for_auction(db, item)
    closed = db.scalar(select(am.Round.closed_at).where(am.Round.auction_id == item.id, am.Round.revision == item.revision))
    start = (closed or datetime.fromisoformat(item.config['closes_at'])).date()
    return start + timedelta(days=int(values['bid_validity_days']))


def history(row, text):
    return [*row.response.get('history', []), {'at': utcnow().isoformat(), 'text': text}]


# ---- Deviations ---------------------------------------------------------------------------------------------

def record(db, company_id, supplier_id, kind, note, actor=None, auction_id=None, contract_id=None, at=None):
    row = m.Deviation(company_id=company_id, supplier_id=supplier_id, kind=kind, note=note[:2000], occurred_at=at or utcnow(),
                      recorded_by=actor.id if actor else None, auction_id=auction_id, contract_id=contract_id)
    db.add(row); db.flush()
    return row


def deviations(db, company_id, supplier_id, months=None, active_only=True):
    query = select(m.Deviation).where(m.Deviation.company_id == company_id, m.Deviation.supplier_id == uuid.UUID(str(supplier_id)))
    if active_only: query = query.where(m.Deviation.status == 'active')
    if months: query = query.where(m.Deviation.occurred_at >= utcnow() - timedelta(days=30 * int(months)))
    return list(db.scalars(query.order_by(m.Deviation.occurred_at.desc())))


def deviation_out(db, d):
    auction = db.get(am.Auction, d.auction_id) if d.auction_id else None
    contract = db.get(m.Contract, d.contract_id) if d.contract_id else None
    by = db.get(User, d.recorded_by) if d.recorded_by else None
    return c.encode({'id': d.id, 'kind': d.kind, 'label': DEVIATION[d.kind], 'note': d.note, 'at': d.occurred_at, 'status': d.status,
                     'withdrawn_reason': d.withdrawn_reason, 'auction_code': auction.code if auction else None, 'contract_code': contract.code if contract else None,
                     'recorded_by': by.full_name if by else 'System', 'version': d.version})


def summary(db, company_id, supplier_id):
    """Deviations within the company's counting window, for evaluations."""
    months = rl.company_rules(db, company_id)['deviation_months']['value']
    rows = deviations(db, company_id, supplier_id, months)
    return {'count': len(rows), 'months': months, 'items': [deviation_out(db, d) for d in rows]}


def add_manual(db, supplier_id, data, user):
    if data.kind not in ('withdrawn_after_award', 'other'): fail(422, 'bidnet_deviation_kind', 'Record a withdrawal after award or another deviation.')
    if len(data.note.strip()) < 10: fail(422, 'bidnet_deviation_note', 'Describe what happened (at least 10 characters).')
    company_record(db, master.Supplier, supplier_id, user.company_id)
    return record(db, user.company_id, supplier_id, data.kind, data.note.strip(), user)


def withdraw_deviation(db, row, data, user):
    check_version(row, data.version)
    if row.status != 'active': fail(409, 'bidnet_deviation_state', 'This deviation was already withdrawn.')
    if len(data.reason.strip()) < 10: fail(422, 'bidnet_deviation_reason', 'Say why it is withdrawn (at least 10 characters).')
    row.status, row.withdrawn_reason = 'withdrawn', data.reason.strip(); row.version += 1; db.flush()


# ---- Bid deposits (recorded only) -----------------------------------------------------------------------------

def starting_value(item): return sum((D(str(lot['starting_price'])) for lot in item.config['lots']), D(0))


def deposit_terms(db, item): return rl.deposit_due(rl.for_auction(db, item), starting_value(item))


def deposit_reason(db, participant, item):
    """Eligibility: when the auction's rules require a deposit, a received deposit must be recorded for the bidder."""
    due = deposit_terms(db, item)
    if not due or not due['required']: return None
    got = db.scalar(select(m.Deposit.id).where(m.Deposit.auction_id == item.id, m.Deposit.revision == item.revision,
                                               m.Deposit.supplier_id == participant.supplier_id, m.Deposit.status == 'received'))
    return None if got else f"A bid deposit of INR {D(due['amount']):,.2f} must be recorded by the buyer before you can bid."


def deposits(db, item):
    rows = db.scalars(select(m.Deposit).where(m.Deposit.auction_id == item.id, m.Deposit.revision == item.revision).order_by(m.Deposit.created_at))
    return {'terms': deposit_terms(db, item), 'items': [c.encode({'id': d.id, 'supplier_id': d.supplier_id, 'supplier': db.get(master.Supplier, d.supplier_id).name,
            'amount': d.amount, 'reference': d.reference, 'received_on': d.received_on, 'status': d.status, 'note': d.note, 'version': d.version}) for d in rows],
            'suppliers': [{'id': str(p.supplier_id), 'name': db.get(master.Supplier, p.supplier_id).name} for p in db.scalars(select(am.Participant).where(
                am.Participant.auction_id == item.id, am.Participant.revision == item.revision, am.Participant.participation != 'revoked'))]}


def add_deposit(db, item, data, user):
    if not deposit_terms(db, item): fail(409, 'bidnet_deposit_off', 'This auction does not take bid deposits.')
    if not db.scalar(select(am.Participant.id).where(am.Participant.auction_id == item.id, am.Participant.revision == item.revision, am.Participant.supplier_id == data.supplier_id)):
        fail(422, 'bidnet_deposit_supplier', 'Record deposits for invited suppliers of this revision.')
    if data.amount <= 0 or len(data.reference.strip()) < 3: fail(422, 'bidnet_deposit', 'Give the amount and the payment reference (UTR, DD number...).')
    if db.scalar(select(m.Deposit.id).where(m.Deposit.auction_id == item.id, m.Deposit.revision == item.revision, m.Deposit.supplier_id == data.supplier_id)):
        fail(409, 'bidnet_deposit_exists', 'A deposit is already recorded for this supplier.')
    db.add(m.Deposit(company_id=user.company_id, auction_id=item.id, revision=item.revision, supplier_id=data.supplier_id, amount=data.amount,
                     reference=data.reference.strip(), received_on=data.received_on, note=data.note.strip(), recorded_by=user.id)); db.flush()


def update_deposit(db, row, data, user):
    check_version(row, data.version)
    if data.status not in ('received', 'refunded', 'forfeit_recorded'): fail(422, 'bidnet_deposit_status', 'Choose received, refunded or forfeit recorded.')
    if data.status != row.status and len((data.note or '').strip()) < 5: fail(422, 'bidnet_deposit_note', 'Add a note (at least 5 characters) for the change.')
    row.status = data.status; row.note = (data.note or row.note).strip(); row.version += 1; db.flush()


# ---- PO, award and contract together ----------------------------------------------------------------------

def cancel_po(db, row, user, reason):
    """Cancel the contract's PO (draft only), kept for audit."""
    from app.procurement import common as pc
    if not row.purchase_order_id: return None
    po = db.scalar(select(pm.Document).where(pm.Document.id == row.purchase_order_id).with_for_update())
    if po.status == 'cancelled': return po
    if po.status != 'draft': fail(409, 'bidnet_po_released', f'Purchase order {po.code} was already released; cancel it in Procurement (an approver must withdraw it).')
    po.status = 'cancelled'; po.version += 1
    po.data = {**(po.data or {}), 'cancelled_reason': reason[:500], 'cancelled_by_contract': str(row.id)}
    pc.event(db, user, po, 'po.cancelled', note=reason[:500])
    return po


def release_source(db, item, user):
    """After a withdrawn award the requisition (and RFQ source) go back to sourcing, so the next step can use them."""
    from app.procurement import common as pc
    req = db.get(pm.Document, item.requisition_id)
    if req and req.status == 'awarded': req.status = 'sourcing'; req.version += 1
    source = db.get(pm.Document, item.source_id) if item.source_id else None
    if source and source.kind == 'rfq' and source.status == 'awarded': source.status = 'published'; source.version += 1


def withdraw_award(db, row, user, reason, outcome='cancelled'):
    """Award, contract and PO end together. The auction goes back to closed so a next award or a new revision can follow."""
    award = db.get(am.Award, row.award_id)
    item = auction_of(db, row)
    cancel_po(db, row, user, reason)
    if award.status == 'approved': award.status = 'withdrawn'; award.version += 1
    if item.status == 'awarded': item.status = 'closed'; item.version += 1
    release_source(db, item, user)
    from app.auctions import service as av
    av.event(db, item, user, 'award_withdrawn', reason[:500])
    row.status = outcome; row.version += 1
    db.flush()


def not_accepted(db, row, kind, reason, actor=None):
    """The winner did not sign: record why, cancel the draft PO, record a deviation (within the bid validity), tell the buyer."""
    from app.work.service import notice
    item = auction_of(db, row)
    valid_until = row.response.get('bid_valid_until') or bid_valid_until(db, item).isoformat()
    within = date.today() <= date.fromisoformat(valid_until)
    system = actor or db.get(User, row.created_by)
    award = db.get(am.Award, row.award_id)
    cancel_po(db, row, system, f'Supplier did not accept contract {row.code}: {reason}')
    if award.status == 'approved': award.status = 'withdrawn'; award.version += 1
    if item.status == 'awarded': item.status = 'closed'; item.version += 1
    release_source(db, item, system)
    if within: record(db, row.company_id, row.supplier_id, kind, f'{row.code}: {reason}', actor if actor and not actor_is_supplier(db, actor) else None, item.id, row.id)
    row.status = 'not_accepted'
    row.response = {**row.response, 'not_accepted': {'kind': kind, 'reason': reason, 'at': utcnow().isoformat(), 'within_validity': within},
                    'history': history(row, f"Not accepted ({DEVIATION[kind].lower()}): {reason}" + ('' if within else ' · after bid validity, no deviation recorded'))}
    row.version += 1
    values = rl.for_auction(db, item)
    people = {row.created_by} | ({uuid.UUID(values['escalate_to'])} if values.get('escalate_to') else set())
    for person in filter(None, (db.get(User, p) for p in people)):
        notice(db, row.company_id, person, f'bidnet.contract.{row.id}.not_accepted', f'{row.code} not accepted by the supplier',
               f'{reason}. Award the next bidder or run a new event.', path=f'/bidnet/contracts?id={row.id}', permission='auctions.view')
    db.flush()


def actor_is_supplier(db, user):
    return bool(db.scalar(select(pm.SupplierAccess.id).where(pm.SupplierAccess.user_id == user.id, pm.SupplierAccess.is_active)))


def supplier_users(db, row):
    ids = db.scalars(select(pm.SupplierAccess.user_id).where(pm.SupplierAccess.company_id == row.company_id, pm.SupplierAccess.supplier_id == row.supplier_id,
                                                           pm.SupplierAccess.is_active))
    return [u for u in (db.get(User, i) for i in ids) if u and u.is_active]


def sweep_company(db, company_id, now=None):
    """Reminders, missed deadlines on contracts sent to suppliers, and unanswered extra-item quotes."""
    from app.work.service import notice
    now = now or utcnow()
    for row in db.scalars(select(m.Contract).where(m.Contract.company_id == company_id, m.Contract.status.in_(('sent', 'extras_quote')),
                                                  m.Contract.respond_by.is_not(None)).with_for_update(skip_locked=True)):
        if row.status == 'extras_quote':
            if now >= row.respond_by:
                from .service import version_of, price_lines
                v = version_of(db, row)
                v.lines = price_lines([{**l, 'quote_state': 'declined', 'supplier_note': 'No quote by the deadline'} if l.get('quote_state') == 'requested' else l for l in v.lines])[0]
                row.status, row.respond_by = 'extras_quoted', None
                row.response = {**row.response, 'history': history(row, 'The supplier did not quote the extra items by the deadline; treated as declined')}
                row.version += 1
            continue
        if now >= row.respond_by:
            not_accepted(db, row, 'missed_deadline', 'The response deadline passed without a signature'); continue
        if not rules_of(db, row)['reminders']: continue
        sent_at = datetime.fromisoformat(row.response.get('sent_at')) if row.response.get('sent_at') else None
        done = set(row.response.get('reminders', []))
        due = []
        if sent_at and 'half' not in done and now >= sent_at + (row.respond_by - sent_at) / 2: due.append('half')
        if 'day' not in done and now >= row.respond_by - timedelta(hours=24): due.append('day')
        if not due: continue
        for person in supplier_users(db, row):
            notice(db, row.company_id, person, f'bidnet.contract.{row.id}.reminder.{due[-1]}', f'Reminder: sign {row.code}',
                   f'Please accept or reject contract {row.code} by {row.respond_by.isoformat()[:16]}. The winning bid is binding.', path=f'/bidnet/supplier/po?id={row.id}', permission='auctions.bid')
        row.response = {**row.response, 'reminders': sorted(done | set(due)), 'history': history(row, 'Reminder sent to the supplier')}
        row.version += 1
    db.flush()


def sweep():
    from app.db.session import SessionLocal
    from app.db.models import Company
    with SessionLocal() as db:
        companies = list(db.scalars(select(m.Contract.company_id).where(m.Contract.status.in_(('sent', 'extras_quote'))).distinct()))
    for company in companies:
        with SessionLocal() as db:
            if not db.scalar(select(Company.id).where(Company.id == company, Company.is_active)): continue
            sweep_company(db, company); db.commit()


def next_candidates(db, row, user):
    """Ranked eligible offers of the same auction revision below the withdrawn award, within the allowed depth."""
    from app.auctions import live
    item = auction_of(db, row)
    values = rl.for_auction(db, item)
    latest, ranks = live.standings(db, item, live.historical_eligible(db, item))
    used = {a.supplier_id for a in db.scalars(select(am.Award).where(am.Award.auction_id == item.id, am.Award.revision == item.revision))}
    out = []
    for supplier_id, position in sorted(ranks.items(), key=lambda x: x[1]):
        if supplier_id in used or position > int(values['next_bidder_depth']): continue
        bid = latest[supplier_id]
        out.append({'supplier_id': str(supplier_id), 'supplier': db.get(master.Supplier, supplier_id).name, 'rank': position, 'bid_id': str(bid.id), 'total': str(bid.total),
                    'deviations': summary(db, row.company_id, supplier_id)['count']})
    return out


def award_next(db, row, data, user):
    """Award the next-ranked supplier at its own bid price: fresh compliance check, fresh award approval."""
    from app.auctions import awards as aw
    from . import compliance as cp
    check_version(row, data.version)
    if row.status != 'not_accepted': fail(409, 'bidnet_contract_state', 'Award the next bidder only after the winner did not accept.')
    if row.response.get('next_step'): fail(409, 'bidnet_next_step', 'The next step for this contract was already chosen.')
    item = auction_of(db, row); values = rl.for_auction(db, item)
    if not values['next_bidder']: fail(409, 'bidnet_next_bidder_off', "This auction's rules do not allow awarding the next bidder. Run a new event.")
    if date.today() > bid_valid_until(db, item): fail(409, 'bidnet_bid_validity', 'The bids are no longer valid (bid validity has passed). Run a new event.')
    pick = next((x for x in next_candidates(db, row, user) if x['supplier_id'] == str(data.supplier_id)), None)
    if not pick: fail(422, 'bidnet_next_bidder', f"Choose a ranked supplier of this auction down to rank {values['next_bidder_depth']} that has not been awarded before.")
    result = cp.check(db, item, pick['supplier_id'])
    policy = cp.policy(db, item.company_id)
    if not result['passed'] and policy['mode'] == 'exclude':
        fail(422, 'bidnet_not_compliant', f"{pick['supplier']} fails required compliance checks ({', '.join(result['failed'])}) and cannot be awarded.")
    note = data.justification.strip()
    if len(note) < 10: fail(422, 'bidnet_comment', 'Explain the award to the next bidder (at least 10 characters).')
    justification = (f"Re-award after {row.code} was not accepted by the winner. Rank {pick['rank']} at its own bid price INR {D(pick['total']):,.2f}. {note}"
                     + (f" Compliance not met: {', '.join(result['failed'])}." if not result['passed'] else '')
                     + (f" {pick['deviations']} recorded deviation(s)." if pick['deviations'] else ''))
    db.refresh(item)
    award = aw.recommend(db, item, SimpleNamespace(version=item.version, bid_id=uuid.UUID(pick['bid_id']), justification=justification), user)
    row.response = {**row.response, 'next_step': {'kind': 'next_bidder', 'award_id': str(award['id']), 'supplier': pick['supplier'], 'by': user.full_name, 'at': utcnow().isoformat()},
                    'history': history(row, f"{user.full_name} awarded the next bidder ({pick['supplier']}, rank {pick['rank']}); sent for a fresh award approval")}
    row.version += 1; db.flush()
    from app.approvals.service import sync as approval_sync
    approval_sync(db, row.company_id)  # the fresh award approval appears in the common approval inbox
    return award


def new_event(db, row, data, user):
    check_version(row, data.version)
    if row.status != 'not_accepted': fail(409, 'bidnet_contract_state', 'Run a new event only after the winner did not accept.')
    if row.response.get('next_step'): fail(409, 'bidnet_next_step', 'The next step for this contract was already chosen.')
    if len(data.justification.strip()) < 10: fail(422, 'bidnet_comment', 'Say why a new event is needed (at least 10 characters).')
    item = auction_of(db, row)
    row.response = {**row.response, 'next_step': {'kind': 'new_event', 'by': user.full_name, 'at': utcnow().isoformat(), 'note': data.justification.strip()},
                    'history': history(row, f'{user.full_name} chose to run a new event: {data.justification.strip()}')}
    from app.auctions import service as av
    av.event(db, item, user, 'new_event_after_non_acceptance', data.justification.strip()[:500])
    row.version += 1; db.flush()


def on_po_cancelled(db, po, user):
    """A PO of an auction award cancelled in Procurement ends its contract and award too."""
    award_id = (po.data or {}).get('auction_award_id')
    if not award_id: return
    row = db.scalar(select(m.Contract).where(m.Contract.award_id == uuid.UUID(award_id)).with_for_update())
    if not row or row.status in ('cancelled', 'not_accepted'): return
    award = db.get(am.Award, row.award_id); item = auction_of(db, row)
    if award.status == 'approved': award.status = 'withdrawn'; award.version += 1
    if item.status == 'awarded': item.status = 'closed'; item.version += 1
    release_source(db, item, user)
    row.status = 'cancelled'; row.version += 1
    row.response = {**row.response, 'history': history(row, f'Cancelled with purchase order {po.code} by {user.full_name}')}
    db.flush()
