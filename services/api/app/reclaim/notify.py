"""RECLAIM notifications by email and WhatsApp.

Events: a new request (to every provider who may respond, including when it later widens to a nearby city), a response
(to the requester), the requester's choice (to the chosen provider, and a courtesy note to the others), proof of completion
and reminders (to the requester), completion and payment release (to the provider), disputes (to the other side, then to the
assigned arbitrator) and the arbitrator's decision (to both).

Messages are written to an outbox in the same database change as the event, then sent by a background loop that retries
failures. They carry only what the person may already see in RECLAIM and a link back; contact details stay in RECLAIM.

WhatsApp goes through Meta's WhatsApp Cloud API (POST https://graph.facebook.com/<version>/<phone number id>/messages) with
templates approved in WhatsApp Manager, named parameters, and only to people who opted in. Without WHATSAPP_ACCESS_TOKEN and
WHATSAPP_PHONE_NUMBER_ID, WhatsApp messages are recorded as skipped."""
import logging
from email.message import EmailMessage
import httpx
from sqlalchemy import select
from app.core.config import get_settings
from app.db.models import User, utcnow
from app.db.session import SessionLocal
from app.services.mail import reserved_address, submit
from . import models as m

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 5
# WhatsApp templates to create in WhatsApp Manager (category Utility, parameter format Named). Body texts are in docs/RECLAIM-NOTIFICATIONS.md.
TEMPLATES = {'new_request': 'reclaim_new_request', 'response': 'reclaim_response', 'chosen': 'reclaim_chosen'}


def rupees(x): return f'₹{x:,.0f}' if x is not None else 'not given'


def link(path): return f"{get_settings().frontend_base_url.rstrip('/')}{path}"


def recipients(db, account):
    """Email addresses (owner and active team members) and the account's WhatsApp number when the person opted in."""
    emails = list(db.scalars(select(User.email).join(m.Member, m.Member.user_id == User.id)
                             .where(m.Member.account_id == account.id, m.Member.status == 'active', User.is_active, User.email.not_like('%.invalid')))) if account.notify_email else []
    return emails, (account.phone if account.notify_whatsapp else None)


def queue(db, account, case, event, subject, lines, params):
    """Write the messages for one person or business. Nothing is sent here."""
    emails, phone = recipients(db, account)
    body = '\n'.join(lines + ['', f"Open SevaSutra: {params['link']}", '', 'You receive this because you use SevaSutra. Change your notifications on your Account page.'])
    common = dict(company_id=account.company_id, account_id=account.id, case_id=case.id if case else None, event=event, subject=subject[:200], body=body,
                  params=params, status='pending', attempts=0, last_error='')
    for email in emails: db.add(m.Notification(channel='email', recipient=email, **common))
    if phone and event in TEMPLATES: db.add(m.Notification(channel='whatsapp', recipient=phone, **common))


def already_told(db, case_id, account_id, event):
    return db.scalar(select(m.Notification.id).where(m.Notification.case_id == case_id, m.Notification.account_id == account_id, m.Notification.event == event).limit(1))


def new_request(db, case):
    """Tell every provider who may respond now, once each. Called when a request goes live and on each sweep, as it widens."""
    from .cases import can_see
    service = db.get(m.Service, case.service_id); city = db.get(m.City, case.city_id)
    providers = db.scalars(select(m.Account).where(m.Account.company_id == case.company_id, m.Account.provider_status == 'approved', m.Account.status == 'active',
                                                   m.Account.id != case.account_id))
    for p in providers:
        if str(case.service_id) not in (p.service_ids or []) or already_told(db, case.id, p.id, 'new_request') or not can_see(db, p, case, service): continue
        when = case.preferred_date.strftime('%d %b %Y') if case.preferred_date else 'flexible'
        queue(db, p, case, 'new_request', f'New request: {service.name} in {city.name}',
              [f'A new request matches your services in {city.name}.', '', f'{case.title}', f'Where: {case.locality}, {city.name}', f'Date: {when}', f'Budget: {rupees(case.budget)}', '',
               'Accept it as posted, or offer your own terms, in SevaSutra.'],
              {'service': service.name, 'city': city.name, 'date': when, 'budget': rupees(case.budget), 'link': link(f'/reclaim-portal/work/{case.id}')})


def response(db, case, r):
    requester = db.get(m.Account, case.account_id); p = db.get(m.Account, r.account_id)
    from .accounts import name_of
    what = 'accepts your budget and date' if r.kind == 'accept' else f'offers {rupees(r.price)}' + (f" on {r.available_on.strftime('%d %b %Y')}" if r.available_on else '')
    queue(db, requester, case, 'response', f'{name_of(p)} responded to your request {case.code}',
          [f'{name_of(p)} {what} for “{case.title}”.', '', 'Compare the responses and choose a provider in SevaSutra.'],
          {'provider': name_of(p), 'request': case.title[:60], 'offer': what, 'link': link(f'/reclaim-portal/requests/{case.id}#responses')})


def chosen(db, case, accepted, declined):
    from .accounts import name_of
    p = db.get(m.Account, accepted.account_id)
    queue(db, p, case, 'chosen', f'You were chosen for {case.code}',
          [f'The requester chose you for “{case.title}” at {rupees(accepted.price)}.',
           'We will tell you when they have deposited the payment with SevaSutra. Then their contact details are shared and you can start.'],
          {'request': case.title[:60], 'price': rupees(accepted.price), 'link': link(f'/reclaim-portal/work/{case.id}')})
    for r in declined:
        queue(db, db.get(m.Account, r.account_id), case, 'not_chosen', f'Another provider was chosen for {case.code}',
              [f'Thank you for responding to “{case.title}”. The requester chose another provider this time.'], {'link': link('/reclaim-portal/work')})


def suggestion(db, account, name, kind, action, note):
    what = 'service' if kind == 'service' else 'place'
    if action == 'approve':
        lines = [f'SevaSutra approved the {what} you suggested, “{name}”. It is now in SevaSutra\'s list and in your own list of {what}s.']
    else:
        lines = [f'SevaSutra did not add the {what} you suggested, “{name}”.', f'Reason: {note}']
    queue(db, account, None, 'suggestion', f'Your suggested {what}: {name}', lines, {'link': link('/reclaim-portal/offer')})


def reviewed(db, case, review):
    stars = '★' * review.stars + '☆' * (5 - review.stars)
    queue(db, db.get(m.Account, review.provider_account_id), case, 'reviewed', f'New rating for {case.code}: {stars}',
          [f'The requester rated your work on “{case.title}”: {stars}.', *([f'“{review.comment}”'] if review.comment else []), '',
           'It is shown on your profile. You can reply once, in SevaSutra.'], {'link': link(f'/reclaim-portal/work/{case.id}#review')})


def deposited(db, case, accepted):
    queue(db, db.get(m.Account, accepted.account_id), case, 'deposited', f'Payment deposited for {case.code}: you can start',
          [f'The requester deposited {rupees(accepted.price)} with SevaSutra for “{case.title}”. SevaSutra holds it until they accept the work, then releases it to you.',
           'Their contact details are now in SevaSutra. Tap Start service when you begin; when done, upload proof and mark the job complete.'],
          {'request': case.title[:60], 'price': rupees(accepted.price), 'link': link(f'/reclaim-portal/work/{case.id}')})


def delivered(db, case, accepted, days):
    from .accounts import name_of
    p = db.get(m.Account, accepted.account_id); until = case.review_until.strftime('%d %b %Y')
    queue(db, db.get(m.Account, case.account_id), case, 'delivered', f'{name_of(p)} has completed {case.code}: please check the proof',
          [f'{name_of(p)} says “{case.title}” is done and has sent proof of completion.', '',
           f'Download the proof and accept the work, or raise a problem, by {until}. Files are removed after that date,',
           f'and if you do nothing the work is accepted and the payment released to {name_of(p)}.'],
          {'link': link(f'/reclaim-portal/requests/{case.id}')})


def reminder(db, case, accepted):
    from .accounts import name_of
    p = db.get(m.Account, accepted.account_id); until = case.review_until.strftime('%d %b %Y')
    queue(db, db.get(m.Account, case.account_id), case, 'reminder', f'Reminder: check the proof for {case.code} by {until}',
          [f'{name_of(p)} sent proof of completion for “{case.title}”.', f'Download it and accept the work, or raise a problem, by {until}. After that the files are removed and the work is accepted.'],
          {'link': link(f'/reclaim-portal/requests/{case.id}')})


def completed(db, case, accepted, payment, how):
    why = 'The requester accepted your work.' if how == 'accepted' else 'The review period ended without a problem being raised, so the work is accepted.'
    money = [f'{rupees(payment.provider_amount)} is released to you ({rupees(payment.amount)} less {rupees(payment.commission)} SevaSutra commission).' if payment.commission
             else f'{rupees(payment.provider_amount)} is released to you.'] if payment else []
    queue(db, db.get(m.Account, accepted.account_id), case, 'completed', f'{case.code} is complete', [why, *money], {'link': link(f'/reclaim-portal/work/{case.id}')})
    if how == 'automatic':
        queue(db, db.get(m.Account, case.account_id), case, 'completed', f'{case.code} is complete',
              [f'The review period for “{case.title}” has ended, so the work is accepted and the payment released to the provider.'], {'link': link(f'/reclaim-portal/requests/{case.id}')})


def meeting(db, case, accepted, side, when):
    if side == 'provider': other, path = db.get(m.Account, case.account_id), f'/reclaim-portal/requests/{case.id}'
    else: other, path = db.get(m.Account, accepted.account_id), f'/reclaim-portal/work/{case.id}'
    queue(db, other, case, 'meeting', f'Web meeting for {case.code}: {when}',
          [f'A web meeting for “{case.title}” is set for {when}.', 'Open SevaSutra at that time and tap Join meeting.'], {'link': link(path)})


def started(db, case, accepted):
    from .accounts import name_of
    p = db.get(m.Account, accepted.account_id)
    queue(db, db.get(m.Account, case.account_id), case, 'started', f'{name_of(p)} has started {case.code}',
          [f'{name_of(p)} has started “{case.title}”.', 'You can see where they are in SevaSutra until they mark the work complete.'], {'link': link(f'/reclaim-portal/requests/{case.id}')})


def disputed(db, case, accepted, d):
    if d.side == 'requester': other, path, who = db.get(m.Account, accepted.account_id), f'/reclaim-portal/work/{case.id}', 'The requester'
    else: other, path, who = db.get(m.Account, case.account_id), f'/reclaim-portal/requests/{case.id}', 'The provider'
    queue(db, other, case, 'disputed', f'A problem was raised on {case.code}',
          [f'{who} raised a problem with “{case.title}”. The payment stays with SevaSutra until an independent arbitrator decides.', '',
           'Give your side of the story and add any photos or documents in SevaSutra.'], {'link': link(path)})


def assigned(db, case, d, arbitrator):
    if not arbitrator.email: return
    db.add(m.Notification(company_id=case.company_id, account_id=None, case_id=case.id, event='assigned', channel='email', recipient=arbitrator.email,
                          subject=f'Dispute {d.code} is assigned to you', status='pending', attempts=0, last_error='', params={},
                          body='\n'.join([f'SevaSutra assigned dispute {d.code} ({case.code}, “{case.title}”) to you.', '', 'Read both sides, look at the files and record your decision.', '',
                                          f"Open it: {link(f'/reclaim/arbitration/{d.id}')}"])))


def decided(db, case, accepted, d, payment):
    lines = ['The arbitrator has decided the dispute about “' + case.title + '”.', '', d.decision, '']
    if payment:
        lines += [f'Provider receives: {rupees(payment.provider_amount)}' + (f' (after {rupees(payment.commission)} commission)' if payment.commission else ''),
                  f'Refunded to the requester: {rupees(payment.refund_amount)}']
    for a, path in ((db.get(m.Account, case.account_id), f'/reclaim-portal/requests/{case.id}'), (db.get(m.Account, accepted.account_id), f'/reclaim-portal/work/{case.id}')):
        queue(db, a, case, 'decided', f'Decision on the dispute about {case.code}', lines, {'link': link(path)})


# ---------- sending ----------

def send_email(n):
    s = get_settings()
    if not s.mail_enabled: return 'skipped', 'Email sending is not set up on the server.'
    if reserved_address(n.recipient): return 'skipped', 'Test address; not sent.'
    msg = EmailMessage(); msg['Subject'] = n.subject; msg['From'] = f'SevaSutra <{s.mail_from_email}>'; msg['To'] = n.recipient; msg.set_content(n.body)
    submit(msg, s)
    return 'sent', ''


def send_whatsapp(n, transport=None):
    s = get_settings()
    if not (s.whatsapp_access_token and s.whatsapp_phone_number_id): return 'skipped', 'WhatsApp is not set up on the server.'
    params = [{'type': 'text', 'parameter_name': key, 'text': str(value)[:1000]} for key, value in n.params.items()]
    body = {'messaging_product': 'whatsapp', 'recipient_type': 'individual', 'to': n.recipient, 'type': 'template',
            'template': {'name': TEMPLATES[n.event], 'language': {'code': s.whatsapp_template_language}, 'components': [{'type': 'body', 'parameters': params}]}}
    with httpx.Client(timeout=20, transport=transport) as client:
        r = client.post(f'https://graph.facebook.com/{s.whatsapp_api_version}/{s.whatsapp_phone_number_id}/messages',
                        headers={'Authorization': f'Bearer {s.whatsapp_access_token}'}, json=body)
    if r.status_code >= 400:
        try: detail = r.json().get('error', {}).get('message', '')
        except ValueError: detail = ''
        raise RuntimeError(f'WhatsApp answered {r.status_code}: {detail}'[:250])
    return 'sent', ''


def send_pending(limit=50, transport=None, db=None):
    """Send what is waiting. Each message is tried up to MAX_ATTEMPTS times; an error never stops the others."""
    if db is None:
        with SessionLocal() as own: return send_pending(limit, transport, own)
    rows = list(db.scalars(select(m.Notification).where(m.Notification.status == 'pending').order_by(m.Notification.created_at)
                           .limit(limit).with_for_update(skip_locked=True)))
    for n in rows:
        try:
            n.status, n.last_error = send_email(n) if n.channel == 'email' else send_whatsapp(n, transport)
            if n.status == 'sent': n.sent_at = utcnow()
        except Exception as e:
            n.attempts += 1; n.last_error = f'{type(e).__name__}: {e}'[:300]
            if n.attempts >= MAX_ATTEMPTS: n.status = 'failed'
            logger.warning('RECLAIM notification %s not sent (attempt %s)', n.id, n.attempts)
        db.commit()
    return len(rows)


def sweep():
    """Tell providers about requests that have widened to their city since; remind requesters, accept completed work whose
    review period ended and remove expired files; then send everything waiting."""
    from .completion import tick
    with SessionLocal() as db:
        for case in db.scalars(select(m.Case).where(m.Case.status == 'open')):
            new_request(db, case)
        db.commit()
        tick(db)
    send_pending()
