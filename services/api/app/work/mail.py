from datetime import timedelta
from email.message import EmailMessage
from email.utils import formataddr
from sqlalchemy import select
from app.core.config import get_settings
from app.db.models import User, utcnow
from app.services.mail import submit, reserved_address
from . import models as m, service as v

def deliver(db,limit=25,transport=None,company_id=None):
    settings=get_settings();now=utcnow()
    query=select(m.Notification).where(m.Notification.email_status.in_(['queued','retry','not_configured']),m.Notification.next_attempt<=now)
    if company_id:query=query.where(m.Notification.company_id==company_id)
    rows=list(db.scalars(query.order_by(m.Notification.created_at,m.Notification.id).limit(limit).with_for_update(skip_locked=True)))
    for row in rows:
        recipient=db.get(User,row.recipient_id)
        source_access=recipient and recipient.is_active and v.allowed(recipient,row.required_permission)
        if not recipient or recipient.company_id!=row.company_id or not source_access or (not row.external_recipient and not v.eligible(recipient,row.required_permission)) or not v.notification_allowed(db,row,recipient):
            row.email_status='suppressed_access';row.last_error='Recipient no longer holds the required access.';continue
        if not transport and reserved_address(recipient.email):
            row.email_status='suppressed_demo';row.last_error='Sample addresses never receive email.';continue
        if not transport and not settings.mail_enabled:
            row.email_status='not_configured';row.last_error='Email is not enabled; the in-app notification is available.'
            row.next_attempt=now+timedelta(minutes=5);continue
        row.attempts+=1
        try:
            message=EmailMessage();message['From']=formataddr((settings.mail_from_name,settings.mail_from_email))
            message['To']=recipient.email;message['Subject']=row.title;message['Message-ID']=f'<work-{row.id}@nexahoreca.local>'
            message.set_content(row.body+'\n\n'+settings.frontend_base_url.rstrip('/')+row.source_path)
            if transport:transport(message)
            else:submit(message,settings)
            row.email_status='submitted';row.submitted_at=now;row.last_error=''
        except Exception:
            row.email_status='retry' if row.attempts<8 else 'failed';row.last_error='SMTP submission failed; check the configured provider.'
            row.next_attempt=now+timedelta(seconds=min(3600,30*2**row.attempts))
    db.commit();return len(rows)

def sweep():
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        deliver(db)
        deliver_supplier(db)


def deliver_supplier(db,limit=25,transport=None):
    from app.masters.models import Supplier
    from app.procurement.models import Document
    settings=get_settings();now=utcnow()
    rows=list(db.scalars(select(m.SupplierNotice).where(m.SupplierNotice.status.in_(['queued','retry','not_configured']),m.SupplierNotice.next_attempt<=now).order_by(m.SupplierNotice.created_at,m.SupplierNotice.id).limit(limit).with_for_update(skip_locked=True)))
    for row in rows:
        supplier=db.get(Supplier,row.supplier_id);po=db.get(Document,row.purchase_order_id)
        if not supplier or not po or supplier.company_id!=row.company_id or po.company_id!=row.company_id or po.kind!='po' or po.supplier_id!=supplier.id or not supplier.is_active or supplier.status!='approved' or po.status in ('draft','pending_approval','cancelled','rejected','supplier_rejected'):
            row.status='suppressed_access';row.last_error='The supplier or approved Purchase Order is no longer available.';continue
        if not supplier.email:row.status='retry';row.next_attempt=now+timedelta(minutes=5);row.last_error='Supplier email is missing.';continue
        if not transport and reserved_address(supplier.email):row.status='suppressed_demo';row.last_error='Sample addresses never receive email.';continue
        if not transport and not settings.mail_enabled:row.status='not_configured';row.next_attempt=now+timedelta(minutes=5);continue
        row.attempts+=1
        try:
            message=EmailMessage();message['From']=formataddr((settings.mail_from_name,settings.mail_from_email));message['To']=supplier.email;message['Subject']=row.title;message['Message-ID']=f'<supplier-notice-{row.id}@nexahoreca.local>'
            message.set_content(row.body+'\n\n'+settings.frontend_base_url.rstrip('/')+'/supplier')
            if transport:transport(message)
            else:submit(message,settings)
            row.status='submitted';row.submitted_at=now;row.last_error=''
        except Exception:
            row.status='retry' if row.attempts<8 else 'failed';row.next_attempt=now+timedelta(seconds=min(3600,30*2**row.attempts));row.last_error='SMTP submission failed; check local provider configuration.'
    db.commit();return len(rows)
