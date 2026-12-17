"""What a RECLAIM user should see first on Home: things waiting for them (until done) and recent news (for NEWS_DAYS),
worked out from the requests themselves, so nothing is missed even with email switched off. Items newer than the
person's last visit are marked new."""
import uuid
from datetime import timedelta, timezone
from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.db.models import User, utcnow
from app.db.session import get_db
from app.masters.schemas import Input
from app.sales import common as c
from . import models as m
from .accounts import usable
from .service import PlaceNames

router = APIRouter(prefix='/api/v1/reclaim', tags=['RECLAIM updates'])
portal = require_permission('reclaim.portal')
NEWS_DAYS, NEW_REQUESTS = 14, 3     # newest requests shown one by one; the rest as one line pointing to Work


def rupees(x): return f'₹{x:,.0f}' if x is not None else ''
def when(d): return d.strftime('%d %b %Y') if d else ''
IST = timezone(timedelta(hours=5, minutes=30))


def meeting_item(case, href):
    """A web meeting that has not ended (meetings are taken to last up to three hours)."""
    if not case.meeting_url or not case.meeting_at or case.status != 'accepted' or case.meeting_at < utcnow() - timedelta(hours=3): return None
    return item('meeting', True, 'Web meeting ' + case.meeting_at.astimezone(IST).strftime('%d %b, %I:%M %p IST'), f'“{case.title}”. Open it to join at that time.',
                f'{href}#meeting', min(case.meeting_at, utcnow()), case)


def chosen_at(db, case):
    """When the requester chose a provider for this case (from its history)."""
    return db.scalar(select(m.CaseEvent.created_at).where(m.CaseEvent.case_id == case.id, m.CaseEvent.kind == 'chosen').order_by(m.CaseEvent.created_at.desc()).limit(1))


def item(kind, action, title, text, href, at, case=None):
    key = f"{kind}:{case.id if case else ''}:{int(at.timestamp()) if at else ''}"      # changes when the news does, so new news shows again
    return {'key': key, 'kind': kind, 'action': action, 'title': title, 'text': text, 'href': href, 'at': at, 'case_code': case.code if case else ''}


def updates_for(db, account):
    from .cases import can_see
    from .completion import open_dispute, payment_of
    from .profiles import can_review, review_of
    out, since = [], utcnow() - timedelta(days=NEWS_DAYS)
    services = {s.id: s for s in db.scalars(select(m.Service).where(m.Service.company_id == account.company_id))}
    cities = PlaceNames(db)

    # ---- as requester ----
    mine = list(db.scalars(select(m.Case).where(m.Case.account_id == account.id, m.Case.status.not_in(('cancelled',))).order_by(m.Case.created_at.desc()).limit(200)))
    for case in mine:
        req = f'/reclaim-portal/requests/{case.id}'
        if case.status == 'open':
            sent = list(db.scalars(select(m.Response).where(m.Response.case_id == case.id, m.Response.status == 'sent').order_by(m.Response.created_at.desc())))
            if sent:
                out.append(item('responses', True, f'{len(sent)} response{"s" if len(sent) > 1 else ""} to your request', f'“{case.title}”. Compare them and choose a provider.',
                                f'{req}#responses', sent[0].created_at, case))
        elif case.status == 'returned':
            out.append(item('returned', True, 'SevaSutra asked you to change your request', f'“{case.title}”: {case.review_note}', req, case.created_at, case))
        elif case.status == 'accepted' and not payment_of(db, case.id):
            out.append(item('pay', True, 'Deposit the payment to go ahead', f'“{case.title}”: your chosen provider starts once you deposit the agreed price with SevaSutra. It is released to them only when you accept the work.', req, case.created_at, case))
        elif case.status == 'accepted':
            if case.service_started_at:
                out.append(item('started', False, 'Your provider has started', f'“{case.title}”. See where they are until they finish.', f'{req}#live', case.service_started_at, case))
            meet = meeting_item(case, req)
            if meet: out.append(meet)
        elif case.status == 'delivered':
            out.append(item('proof', True, 'Work completed: check the proof', f'“{case.title}”. Download the proof and accept, or raise a problem, by {when(case.review_until)}.',
                            f'{req}#proof', case.delivered_at, case))
        elif case.status == 'disputed':
            out.append(dispute_item(db, open_dispute(db, case.id), 'requester', case, req))
        elif case.status == 'closed' and can_review(db, case) and case.closed_at > since:   # until they rate, or open it from Home
            out.append(item('rate', True, 'Rate your provider', f'“{case.title}” is completed. Tell other families how it went: stars and a comment.',
                            f'{req}#review', case.closed_at, case))
        elif case.status == 'closed' and not case.completion_seen_at:   # until the requester opens it
            p = payment_of(db, case.id)
            text = {'arbitration': 'The arbitrator decided the dispute' + (f': {rupees(p.refund_amount)} refunded to you.' if p and p.refund_amount else '.'),
                    'automatic': 'The review period ended, so the work was accepted.'}.get(case.completed_how, 'You accepted the work.')
            out.append(item('completed', False, 'Request completed', f'“{case.title}”. {text}', req, case.closed_at, case))

    # ---- as provider ----
    if account.provider_status == 'approved' and account.status == 'active':
        responses = list(db.scalars(select(m.Response).where(m.Response.account_id == account.id).order_by(m.Response.created_at.desc()).limit(300)))
        answered = {r.case_id for r in responses}
        offered = [uuid.UUID(x) for x in account.service_ids or []]
        fresh = db.scalars(select(m.Case).where(m.Case.company_id == account.company_id, m.Case.status == 'open', m.Case.account_id != account.id,
                                                m.Case.service_id.in_(offered)).order_by(m.Case.published_at.desc()).limit(200)) if offered else []
        shown, latest = 0, None
        for case in fresh:
            if case.id in answered or not can_see(db, account, case, services[case.service_id]): continue
            shown += 1
            if shown > NEW_REQUESTS: continue
            latest = latest or case.published_at
            out.append(item('new_request', True, f'New request: {services[case.service_id].name} in {cities.get(case.city_id, "")}',
                            f'“{case.title}”. ' + (f'Budget {rupees(case.budget)}, ' if case.budget else '') + (f'on {when(case.preferred_date)}.' if case.preferred_date else 'date flexible.'),
                            f'/reclaim-portal/work/{case.id}', case.published_at, case))
        if shown > NEW_REQUESTS:
            more = shown - NEW_REQUESTS
            out.append(item('more_requests', True, f'{more} more new request{"s" if more > 1 else ""} for you', 'See every open request in your services and cities.',
                            '/reclaim-portal/work', latest))
        for r in responses:
            case = db.get(m.Case, r.case_id); work = f'/reclaim-portal/work/{case.id}'
            p = payment_of(db, case.id)
            if r.status == 'accepted':
                if case.status == 'accepted' and not p:
                    out.append(item('chosen', False, 'You were chosen: waiting for the deposit', f'“{case.title}” at {rupees(r.price)}. You can start once the requester deposits the payment with SevaSutra.', work, chosen_at(db, case) or r.created_at, case))
                elif case.status == 'accepted':
                    step = 'Upload proof and mark it complete when done.' if case.service_started_at else 'Tap Start service when you begin; then upload proof and mark it complete.'
                    out.append(item('chosen', True, 'You were chosen', f'“{case.title}” at {rupees(r.price)}. {step}', work, p.created_at if p else r.created_at, case))
                    meet = meeting_item(case, work)
                    if meet: out.append(meet)
                elif case.status == 'delivered':
                    out.append(item('awaiting', False, 'Waiting for the requester to accept', f'“{case.title}”. Accepted automatically on {when(case.review_until)} if they do nothing.',
                                    work, case.delivered_at, case))
                elif case.status == 'disputed':
                    out.append(dispute_item(db, open_dispute(db, case.id), 'provider', case, work))
                elif case.status == 'closed' and case.closed_at and case.closed_at > since:
                    paid = f' {rupees(p.provider_amount)} released to you.' if p and p.provider_amount else ''
                    title = 'Dispute decided' if case.completed_how == 'arbitration' else 'Work accepted'
                    out.append(item('released', False, title, f'“{case.title}”.{paid}', work, case.closed_at, case))
                rated = review_of(db, case.id) if case.status == 'closed' else None
                if rated and rated.created_at > since:
                    stars = '★' * rated.stars + '☆' * (5 - rated.stars)
                    out.append(item('reviewed', not rated.reply, f'New rating {stars}', f'“{case.title}”.' + (' Reply once if you like.' if not rated.reply else ''),
                                    f'{work}#review', rated.created_at, case))
            elif r.status == 'declined' and case.status in ('accepted', 'delivered', 'disputed', 'closed'):
                at = chosen_at(db, case) or (p.created_at if p else None)
                if at and at > since:
                    out.append(item('not_chosen', False, 'Another provider was chosen', f'“{case.title}”. Thank you for responding.', work, at, case))
    return sorted(out, key=lambda x: (not x['action'], x['kind'] == 'more_requests', -(x['at'].timestamp() if x['at'] else 0)))


def dispute_item(db, d, side, case, href):
    if d and d.side != side and not d.reply:
        return item('dispute', True, 'A problem was raised: give your side', f'“{case.title}”. The arbitrator reads both sides.', f'{href}#dispute', d.created_at, case)
    text = 'Waiting for SevaSutra to assign an arbitrator.' if d and d.status == 'waiting' else 'An arbitrator is looking at it.'
    return item('dispute', False, 'Dispute in progress', f'“{case.title}”. {text}', f'{href}#dispute', d.created_at if d else case.created_at, case)


@router.get('/portal/updates')
def updates(user: User = Depends(portal), db: Session = Depends(get_db)):
    member, account = usable(db, user)
    opened = set(member.updates_opened or [])
    items = [x for x in updates_for(db, account) if x['key'] not in opened]
    seen = member.updates_seen_at
    for x in items: x['new'] = bool(x['at'] and (seen is None or x['at'] > seen))
    return c.encode({'items': items, 'new': sum(x['new'] for x in items), 'to_do': sum(x['action'] for x in items)})


@router.post('/portal/updates/seen')
def seen(user: User = Depends(portal), db: Session = Depends(get_db)):
    """Home was opened: what is there now is no longer new."""
    member, account = usable(db, user)
    member.updates_seen_at = utcnow(); db.commit()
    return {'ok': True}


class Opened(Input):
    key: str = Field(min_length=3, max_length=120)


@router.post('/portal/updates/opened')
def opened(data: Opened, user: User = Depends(portal), db: Session = Depends(get_db)):
    """An update was opened from Home: it is not shown there again."""
    member, account = usable(db, user)
    keys = [k for k in (member.updates_opened or []) if k != data.key][-499:] + [data.key]   # the newest 500 are enough
    member.updates_opened = keys; db.commit()
    return {'ok': True}
