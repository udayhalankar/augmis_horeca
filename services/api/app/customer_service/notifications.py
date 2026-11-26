"""Transactional outbox. SMTP acceptance is recorded, not claimed as inbox delivery."""
from datetime import timedelta
from email.message import EmailMessage
from email.utils import formataddr
from sqlalchemy import select, or_
from app.core.config import get_settings
from app.db.models import User, utcnow
from app.masters.service import cipher
from app.sales.common import permitted
from . import models as m

def queue(db,case,event,tracking_url=None):
    settings=get_settings()
    if event.public and not tracking_url:
        first=db.scalar(select(m.Notification).where(m.Notification.company_id==case.company_id,m.Notification.case_id==case.id,
            m.Notification.recipient==case.email).order_by(m.Notification.created_at,m.Notification.id).limit(1))
        if first:
            # Reuse the encrypted initial receipt rather than exposing/storing
            # a plaintext recovery key. Rebase onto the current deployment URL.
            body=cipher().decrypt(first.encrypted_body).decode()
            marker='Track your case: '
            original=body.rsplit(marker,1)[-1].splitlines()[0] if marker in body else ''
            fragment=original.partition('#')[2]
            if fragment.startswith(str(case.id)+':'):
                tracking_url=settings.frontend_base_url.rstrip('/')+'/support/track#'+fragment
    users=list(db.scalars(select(User).where(User.company_id==case.company_id,User.is_active)))
    permissions={'billing':'finance.view','late_delivery':'logistics.all.view','short_delivery':'logistics.all.view',
        'wrong_item':'wms.view','damage':'wms.view','quality':'srm.internal'}
    recipients={u.email for u in users if permitted(u,'service.write') or u.id==case.assigned_to or permitted(u,permissions[case.category])}
    if event.public: recipients.add(case.email)
    for email in sorted(recipients):
        # The customer gets only public information; internal notes never enter their email.
        is_customer=email.casefold()==case.email.casefold()
        if is_customer and not event.public:continue
        link=tracking_url if is_customer and tracking_url else settings.frontend_base_url.rstrip('/')+('/support' if is_customer else '/service')
        from app.sales.models import SalesOrder
        order=db.get(SalesOrder,case.order_id)
        items='\n'.join(f'- {line["name"]}: {line["quantity"]} {line["base_uom"]}; {line["issue"]}' for line in case.lines)
        message=f'{case.code}: {case.subject}\nOrder: {order.code}\nCategory: {case.category.replace("_"," ")}\nStatus: {case.status.replace("_"," ")}\n\n{case.description}\n{items}\n\n{event.message}\n\nTrack your case: {link}\n\nNexaHORECA Customer Service'
        db.add(m.Notification(company_id=case.company_id,case_id=case.id,event_id=event.id,recipient=email,
            subject=f'{case.code} — {event.kind.replace("_"," ")}',encrypted_body=cipher().encrypt(message.encode()),next_attempt=utcnow()))

    # Existing complaint outbox stays canonical; add in-app copies for internal staff only.
    from app.work.service import notice
    for person in users:
        if person.email in recipients and person.email.casefold()!=case.email.casefold():
            notice(db,case.company_id,person,f'service:{event.id}',f'{case.code}: {event.kind.replace("_"," ")}',
                f'{case.subject} · {case.status.replace("_"," ")}. Open Customer Service for the complaint and order details.',
                '/service','service.view',email=False)

def deliver(db,limit=25,transport=None,company_id=None):
    settings=get_settings();now=utcnow()
    stmt=select(m.Notification).where(m.Notification.status.in_(['queued','retry','not_configured']),m.Notification.next_attempt<=now)
    if company_id:stmt=stmt.where(m.Notification.company_id==company_id)
    rows=list(db.scalars(stmt.order_by(m.Notification.created_at,m.Notification.id).limit(limit).with_for_update(skip_locked=True)))
    for row in rows:
        reserved=row.recipient.rsplit('@',1)[-1].lower()
        if not transport and (reserved in ('example.com','example.net','example.org') or reserved.endswith(('.example.com','.example.net','.example.org'))):
            row.status='suppressed_demo';row.last_error='Reserved example address: sample mail is never sent.';continue
        if not settings.mail_enabled and not transport:
            row.status='not_configured';row.last_error='Configure MAIL_ENABLED and the local Resend SMTP settings.'
            row.next_attempt=now+timedelta(minutes=5);continue
        row.attempts+=1
        try:
            message=EmailMessage();message['From']=formataddr((settings.mail_from_name,settings.mail_from_email))
            message['To']=row.recipient;message['Subject']=row.subject
            message['Message-ID']=f'<service-{row.id}@nexahoreca.local>'
            message.set_content(cipher().decrypt(row.encrypted_body).decode())
            if transport:transport(message)
            else:
                from app.services.mail import submit
                submit(message,settings)
            row.status='submitted';row.submitted_at=now;row.last_error=''
        except Exception:
            # SMTP exceptions can contain recipients and server responses. Do not persist/log secrets or bodies.
            row.status='retry' if row.attempts<8 else 'failed';row.last_error='Mail submission failed; check provider configuration.'
            row.next_attempt=now+timedelta(seconds=min(3600,30*2**row.attempts))
    db.commit();return len(rows)

def sweep():
    from app.db.session import SessionLocal
    from .service import sla_sweep
    with SessionLocal() as db:
        sla_sweep(db);db.commit();deliver(db)
