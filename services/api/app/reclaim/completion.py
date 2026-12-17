"""RECLAIM after a provider is chosen: payment, proof of completion, acceptance, and disputes.

1. After choosing a provider, the requester deposits the agreed price with RECLAIM, which holds it (simulated until a payment
   partner is connected). Only then are contact details exchanged and can the provider start. Once a provider is chosen the request cannot be cancelled.
2. When the work is done, the provider uploads proof (photos, PDFs) and marks the job complete.
3. The requester has review_days (7) to download the proof and accept, or raise a dispute. Without either, completion is
   accepted automatically. Proof files are removed when that window ends, unless the case is in dispute.
4. On acceptance the payment is released to the provider: in full for subscription services (the provider pays a monthly
   fee instead), less RECLAIM's commission for commission services.
5. A dispute stops the clock. Staff assign it to an arbitrator, who sees both sides and the files and decides how much of the
   payment the provider receives; the rest is refunded to the requester. The decision is final."""
import uuid
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import Response
from PIL import Image, UnidentifiedImageError
from pydantic import Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.models import AuditEvent, Permission, Role, User, utcnow
from app.db.session import get_db
from app.masters.schemas import Input
from app.masters.service import audit, check_version, cipher, company_record
from app.sales import common as c
from . import models as m
from . import notify
from .accounts import DOCUMENT_TYPES, checked_image, name_of, usable
from .contact_guard import contact_in
from .history import history_out, log

router = APIRouter(prefix='/api/v1/reclaim', tags=['RECLAIM completion'])
portal, review, arbitrate = (require_permission(p) for p in ('reclaim.portal', 'reclaim.review', 'reclaim.arbitrate'))
staff_view = require_permission('reclaim.view')
AT_WORK = ('accepted', 'delivered', 'disputed', 'closed')     # a provider has been chosen
FILE_LIMIT, FILE_SIZE, KEEP_UNTIL_DELIVERED = 8, 10 * 1024 * 1024, timedelta(days=90)
CENT = Decimal('0.01')
DISPUTE_TEXT = {'waiting': 'Waiting for SevaSutra to assign an arbitrator', 'assigned': 'An arbitrator is looking at it', 'decided': 'Decided'}


class Reason(Input):
    reason: str = Field(min_length=20, max_length=2000)

    @model_validator(mode='after')
    def no_contacts(self):
        what = contact_in(self.reason)
        if what: raise ValueError(f'This seems to contain {what}. Keep contact details out; the arbitrator can see both accounts.')
        return self


class Reply(Input):
    reply: str = Field(min_length=10, max_length=2000)


class Assign(Input):
    arbitrator_id: uuid.UUID
    version: int


class Decision(Input):
    provider_amount: Decimal = Field(ge=0, max_digits=12, decimal_places=2)   # of the payment, before commission; the rest is refunded
    decision: str = Field(min_length=20, max_length=3000)                     # both sides see it
    version: int


# ---------- payment ----------

def payment_of(db, case_id): return db.scalar(select(m.Payment).where(m.Payment.case_id == case_id))


def take_payment(db, case, response, user):
    """The requester pays the agreed price; RECLAIM holds it. Simulated: no money moves until a payment partner is connected."""
    service = db.get(m.Service, case.service_id)
    pct = db.get(m.Settings, case.company_id).commission_percent if service.model == 'commission' else Decimal('0.00')
    row = m.Payment(company_id=case.company_id, case_id=case.id, response_id=response.id, payer_account_id=case.account_id, provider_account_id=response.account_id,
                    amount=response.price, commission_percent=pct, status='held', method='simulated', reference=f'SIM-{uuid.uuid4().hex[:12].upper()}', paid_by=user.id, settled_how='')
    db.add(row); db.flush()
    return row


def settle(db, case, provider_gross, how):
    """Close the case and divide the held payment: provider_gross to the provider (less commission), the rest back to the requester."""
    p = payment_of(db, case.id)
    if p and p.status == 'held':
        provider_gross = min(Decimal(provider_gross), p.amount).quantize(CENT)
        p.commission = (provider_gross * p.commission_percent / 100).quantize(CENT, ROUND_HALF_UP)
        p.provider_amount, p.refund_amount = provider_gross - p.commission, p.amount - provider_gross
        p.status = 'released' if p.refund_amount == 0 else 'refunded' if provider_gross == 0 else 'split'
        p.settled_at, p.settled_how = utcnow(), how
    case.status, case.closed_at, case.completed_how = 'closed', utcnow(), how; case.version += 1
    return p


def payment_out(p):
    if not p: return None
    expected = (p.amount * (100 - p.commission_percent) / 100).quantize(CENT, ROUND_HALF_UP)
    return {'amount': p.amount, 'status': p.status, 'method': p.method, 'reference': p.reference, 'paid_at': p.created_at, 'commission_percent': p.commission_percent,
            'provider_expected': expected, 'provider_amount': p.provider_amount, 'commission': p.commission, 'refund_amount': p.refund_amount,
            'settled_at': p.settled_at, 'settled_how': p.settled_how}


# ---------- what both sides see ----------

def chosen_response(db, case): return db.get(m.Response, case.accepted_response_id) if case.accepted_response_id else None


def open_dispute(db, case_id, lock=False):
    q = select(m.Dispute).where(m.Dispute.case_id == case_id, m.Dispute.status != 'decided')
    return db.scalar(q.with_for_update() if lock else q)


def last_dispute(db, case_id): return db.scalar(select(m.Dispute).where(m.Dispute.case_id == case_id).order_by(m.Dispute.created_at.desc()))


def file_out(db, f, case):
    return {'id': f.id, 'kind': f.kind, 'filename': f.filename, 'content_type': f.content_type, 'size': f.size, 'created_at': f.created_at, 'expires_at': f.expires_at,
            'available': f.encrypted is not None, 'downloaded_at': f.downloaded_at, 'by': 'requester' if f.account_id == case.account_id else 'provider'}


def dispute_out(d, side=None):
    if not d: return None
    return {'id': d.id, 'code': d.code, 'raised_by': d.side, 'mine': d.side == side, 'reason': d.reason, 'reply': d.reply, 'status': d.status, 'status_text': DISPUTE_TEXT[d.status],
            'provider_amount': d.provider_amount, 'decision': d.decision, 'decided_at': d.decided_at, 'created_at': d.created_at, 'version': d.version}


def job_out(db, case, side):
    """Payment, proof and dispute for a case with a chosen provider, as one side (requester / provider) or staff sees it."""
    if case.status not in AT_WORK: return None
    files = list(db.scalars(select(m.CaseFile).where(m.CaseFile.case_id == case.id).order_by(m.CaseFile.created_at)))
    proof = [f for f in files if f.kind == 'proof']
    dispute = open_dispute(db, case.id) or last_dispute(db, case.id)
    out = {'payment': payment_out(payment_of(db, case.id)), 'files': [file_out(db, f, case) for f in files], 'dispute': dispute_out(dispute, side),
           'delivered_at': case.delivered_at, 'review_until': case.review_until, 'completed_how': case.completed_how}
    from .during import during_out, released
    out.update(during_out(db, case, side))
    live = dispute and dispute.status != 'decided'
    working = case.status == 'accepted' and released(db, case)
    if side == 'provider':
        out['can'] = {'upload_proof': working, 'deliver': working and bool(proof) and case.service_started_at is not None, 'dispute': working,
                      'reply': bool(live and dispute.side == 'requester'), 'evidence': case.status == 'disputed',
                      'start': working and case.service_started_at is None, 'meeting': working}
    elif side == 'requester':
        missing = [f.filename for f in proof if f.encrypted is not None and not f.downloaded_at]
        out['can'] = {'complete': case.status == 'delivered' and not missing, 'dispute': working or case.status == 'delivered',
                      'reply': bool(live and dispute.side == 'provider'), 'evidence': case.status == 'disputed', 'meeting': working}
        out['not_downloaded'] = missing
    return out


def job(db, user, ident, lock=False):
    """The case with a chosen provider, and which side the signed-in account is on."""
    member, account = usable(db, user)
    q = select(m.Case).where(m.Case.id == ident, m.Case.company_id == account.company_id)
    case = db.scalar(q.with_for_update().execution_options(populate_existing=True) if lock else q)
    chosen = case and chosen_response(db, case)
    side = None if not case or case.status not in AT_WORK else 'requester' if case.account_id == account.id else 'provider' if chosen and chosen.account_id == account.id else None
    if not side: fail(404, 'record_not_found', 'This job is not available to you.')
    return account, case, chosen, side


def view_for(db, user, case, side):
    from .cases import requester_view, work_case
    return requester_view(db, case) if side == 'requester' else work_case(case.id, user, db)


# ---------- portal: requester and chosen provider ----------

@router.post('/portal/requests/{ident}/pay')
def pay(ident: uuid.UUID, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    """The requester deposits the agreed price with RECLAIM. It is held until the work is accepted, then released to the provider."""
    account, case, chosen, side = job(db, user, ident, lock=True)
    if side != 'requester' or case.status != 'accepted' or payment_of(db, case.id): fail(409, 'nothing_to_pay', 'There is nothing to deposit for this request.')
    p = take_payment(db, case, chosen, user); case.version += 1
    log(db, case, 'paid', f'₹{p.amount:,.2f} deposited with SevaSutra by {user.full_name}, held until the work is accepted (reference {p.reference}). Contact details exchanged.', 'requester', user)
    notify.deposited(db, case, chosen)
    audit(db, user, request.state.request_id, 'reclaim.payment.held', 'reclaim_cases', case.id, None, {'amount': p.amount, 'reference': p.reference})
    db.commit()
    return view_for(db, user, case, side)


@router.post('/portal/jobs/{ident}/files')
async def upload(ident: uuid.UUID, request: Request, kind: Literal['proof', 'evidence'] = Query(), file: UploadFile = File(), user: User = Depends(portal), db: Session = Depends(get_db)):
    account, case, chosen, side = job(db, user, ident)
    if kind == 'proof' and not (side == 'provider' and case.status == 'accepted'): fail(409, 'proof_locked', 'Proof of completion is added by the provider before they mark the job complete.')
    if kind == 'evidence' and case.status != 'disputed': fail(409, 'no_dispute', 'Evidence is added while a dispute is open.')
    if db.scalar(select(func.count()).select_from(m.CaseFile).where(m.CaseFile.case_id == case.id, m.CaseFile.account_id == account.id, m.CaseFile.kind == kind)) >= FILE_LIMIT:
        fail(409, 'file_limit', f'Add at most {FILE_LIMIT} files. Remove one first.' if kind == 'proof' else f'Add at most {FILE_LIMIT} files.')
    content = await file.read(FILE_SIZE + 1)
    if len(content) > FILE_SIZE: fail(413, 'file_size', 'Each file must be at most 10 MB.')
    if content.startswith(b'%PDF-'): content_type = 'application/pdf'
    else:
        try: content, content_type = checked_image(content)
        except (ValueError, UnidentifiedImageError, OSError, Image.DecompressionBombError): fail(422, 'file_type', 'Upload a PDF or a photo (JPEG, PNG, HEIC, GIF, WebP or BMP).')
    c.lock(db, user)
    case = db.scalar(select(m.Case).where(m.Case.id == case.id).with_for_update().execution_options(populate_existing=True))
    row = m.CaseFile(company_id=case.company_id, case_id=case.id, account_id=account.id, uploaded_by=user.id, kind=kind, content_type=content_type, size=len(content),
                     filename=f'{case.code}-{kind}-{uuid.uuid4().hex[:6]}{DOCUMENT_TYPES[content_type]}', encrypted=cipher().encrypt(content), expires_at=utcnow() + KEEP_UNTIL_DELIVERED)
    db.add(row); db.flush()
    log(db, case, f'file_{kind}', f'{user.full_name} added {"proof of completion" if kind == "proof" else "evidence for the dispute"}: {row.filename}.', side, user)
    audit(db, user, request.state.request_id, f'reclaim.file.{kind}', 'reclaim_cases', case.id, None, {'file': row.filename, 'size': row.size})
    db.commit()
    return view_for(db, user, case, side)


@router.delete('/portal/jobs/{ident}/files/{file_id}')
def remove_file(ident: uuid.UUID, file_id: uuid.UUID, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    account, case, chosen, side = job(db, user, ident, lock=True)
    row = db.scalar(select(m.CaseFile).where(m.CaseFile.id == file_id, m.CaseFile.case_id == case.id, m.CaseFile.account_id == account.id))
    if not row: fail(404, 'record_not_found', 'This file does not exist.')
    if row.kind != 'proof' or case.status != 'accepted': fail(409, 'file_locked', 'Files cannot be removed once the job is marked complete or in dispute.')
    db.delete(row)
    log(db, case, 'file_removed', f'{user.full_name} removed {row.filename}.', side, user)
    audit(db, user, request.state.request_id, 'reclaim.file.removed', 'reclaim_cases', case.id, None, {'file': row.filename}); db.commit()
    return view_for(db, user, case, side)


def file_response(row):
    if row.encrypted is None: fail(410, 'file_removed', 'This file was removed when its download period ended.')
    return Response(cipher().decrypt(row.encrypted), media_type=row.content_type, headers={'Content-Disposition': f'attachment; filename="{row.filename}"', 'Cache-Control': 'no-store'})


@router.get('/portal/jobs/{ident}/files/{file_id}')
def download(ident: uuid.UUID, file_id: uuid.UUID, user: User = Depends(portal), db: Session = Depends(get_db)):
    account, case, chosen, side = job(db, user, ident)
    row = db.scalar(select(m.CaseFile).where(m.CaseFile.id == file_id, m.CaseFile.case_id == case.id))
    if not row: fail(404, 'record_not_found', 'This file does not exist.')
    out = file_response(row)
    if side == 'requester' and row.kind == 'proof' and not row.downloaded_at:
        row.downloaded_at = utcnow(); log(db, case, 'downloaded', f'{user.full_name} downloaded {row.filename}.', side, user); db.commit()
    return out


@router.post('/portal/work/{ident}/delivered')
def delivered(ident: uuid.UUID, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    """The provider says the work is done; the requester's review window starts."""
    account, case, chosen, side = job(db, user, ident, lock=True)
    if side != 'provider' or case.status != 'accepted': fail(409, 'case_locked', 'Only a job in progress can be marked complete.')
    proof = list(db.scalars(select(m.CaseFile).where(m.CaseFile.case_id == case.id, m.CaseFile.kind == 'proof')))
    if not case.service_started_at: fail(409, 'start_first', 'Start the service first. SevaSutra shares your location with the requester while you work.')
    if not proof: fail(409, 'proof_required', 'Upload proof of completion first: photos of the work done, a receipt or a report.')
    days = db.get(m.Settings, case.company_id).review_days
    case.status, case.delivered_at, case.review_until, case.reminded = 'delivered', utcnow(), utcnow() + timedelta(days=days), []; case.version += 1
    for f in proof: f.expires_at = case.review_until
    log(db, case, 'delivered', f'{user.full_name} marked the work complete with {len(proof)} proof file{"s" if len(proof) > 1 else ""}. Location sharing ended. '
        f'The requester has until {case.review_until:%d %b %Y} to accept or raise a problem.', side, user)
    notify.delivered(db, case, chosen, days)
    audit(db, user, request.state.request_id, 'reclaim.case.delivered', 'reclaim_cases', case.id, None, {'files': len(proof), 'review_until': case.review_until.isoformat()})
    db.commit()
    return view_for(db, user, case, side)


@router.post('/portal/requests/{ident}/complete')
def complete(ident: uuid.UUID, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    """The requester accepts the work; the payment is released to the provider."""
    account, case, chosen, side = job(db, user, ident, lock=True)
    if side != 'requester' or case.status != 'delivered': fail(409, 'case_locked', 'Completion can be accepted once the provider has sent proof.')
    if job_out(db, case, 'requester')['not_downloaded']: fail(409, 'download_first', 'Download each proof file first, so you have a copy before it is removed.')
    p = settle(db, case, payment_of(db, case.id).amount if payment_of(db, case.id) else 0, 'accepted')
    log(db, case, 'completed', f'{user.full_name} accepted the work.' + (f' ₹{p.provider_amount:,.2f} released to the provider.' if p else ''), side, user)
    notify.completed(db, case, chosen, p, 'accepted')
    audit(db, user, request.state.request_id, 'reclaim.case.completed', 'reclaim_cases', case.id, None, {'how': 'accepted', 'payment': payment_out(p)})
    db.commit()
    return view_for(db, user, case, side)


@router.post('/portal/jobs/{ident}/dispute')
def raise_dispute(ident: uuid.UUID, data: Reason, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    account, case, chosen, side = job(db, user, ident, lock=True)
    allowed = ('accepted', 'delivered') if side == 'requester' else ('accepted',)
    if case.status not in allowed: fail(409, 'case_locked', 'A dispute can be raised while the job is in progress or, for the requester, before completion is accepted.')
    c.lock(db, user)
    code = f'DP-{db.scalar(select(func.count()).select_from(m.Dispute).where(m.Dispute.company_id == case.company_id)) + 1:05d}'
    d = m.Dispute(company_id=case.company_id, code=code, case_id=case.id, raised_by=user.id, side=side, reason=data.reason.strip(), reply='', status='waiting', decision='', version=1)
    db.add(d); case.status = 'disputed'; case.version += 1; db.flush()
    log(db, case, 'disputed', f'{user.full_name} ({side}) raised a problem ({code}): {d.reason}', side, user)
    notify.disputed(db, case, chosen, d)
    audit(db, user, request.state.request_id, 'reclaim.dispute.raised', 'reclaim_cases', case.id, None, {'dispute': code, 'side': side})
    db.commit()
    return view_for(db, user, case, side)


@router.post('/portal/jobs/{ident}/dispute/reply')
def reply(ident: uuid.UUID, data: Reply, request: Request, user: User = Depends(portal), db: Session = Depends(get_db)):
    account, case, chosen, side = job(db, user, ident, lock=True)
    d = open_dispute(db, case.id, lock=True)
    if not d or d.side == side: fail(409, 'no_reply', 'Only the other side of an open dispute can reply.')
    what = contact_in(data.reply)
    if what: fail(422, 'contact_details', f'This seems to contain {what}. Keep contact details out.')
    d.reply = data.reply.strip(); d.version += 1
    log(db, case, 'dispute_reply', f'{user.full_name} ({side}) replied: {d.reply}', side, user)
    audit(db, user, request.state.request_id, 'reclaim.dispute.reply', 'reclaim_cases', case.id, None, {'dispute': d.code}); db.commit()
    return view_for(db, user, case, side)


# ---------- staff: assign disputes ----------

def arbitrators(db, company_id):
    return list(db.scalars(select(User).join(User.roles).join(Role.permissions)
                           .where(User.company_id == company_id, User.is_active, Permission.code == 'reclaim.arbitrate').distinct().order_by(User.full_name)))


def dispute_row(db, d):
    case = db.get(m.Case, d.case_id); chosen = chosen_response(db, case); p = payment_of(db, case.id)
    arb = db.get(User, d.arbitrator_id) if d.arbitrator_id else None
    return {**dispute_out(d), 'case_id': case.id, 'case_code': case.code, 'title': case.title, 'service': db.get(m.Service, case.service_id).name,
            'requester': name_of(db.get(m.Account, case.account_id)), 'provider': name_of(db.get(m.Account, chosen.account_id)) if chosen else '',
            'amount': p.amount if p else None, 'arbitrator': {'id': arb.id, 'name': arb.full_name} if arb else None, 'assigned_at': d.assigned_at}


@router.get('/admin/disputes')
def disputes(status: str = Query(default='waiting', pattern='^(waiting|assigned|decided|all)$'), user: User = Depends(staff_view), db: Session = Depends(get_db)):
    mine = m.Dispute.company_id == user.company_id
    counts = dict(db.execute(select(m.Dispute.status, func.count()).where(mine).group_by(m.Dispute.status)).all())
    rows = db.scalars(select(m.Dispute).where(mine, *(() if status == 'all' else (m.Dispute.status == status,))).order_by(m.Dispute.created_at.desc()).limit(200))
    return c.encode({'items': [dispute_row(db, d) for d in rows], 'counts': counts,
                     'arbitrators': [{'id': u.id, 'name': u.full_name, 'email': u.email, 'open': db.scalar(select(func.count()).select_from(m.Dispute).where(m.Dispute.arbitrator_id == u.id, m.Dispute.status == 'assigned'))}
                                     for u in arbitrators(db, user.company_id)]})


@router.post('/admin/disputes/{ident}/assign')
def assign(ident: uuid.UUID, data: Assign, request: Request, user: User = Depends(review), db: Session = Depends(get_db)):
    c.lock(db, user)
    d = company_record(db, m.Dispute, ident, user.company_id, lock=True); check_version(d, data.version)
    if d.status == 'decided': fail(409, 'invalid_status', 'This dispute has been decided.')
    arb = next((u for u in arbitrators(db, user.company_id) if u.id == data.arbitrator_id), None)
    if not arb: fail(422, 'not_arbitrator', 'Choose a person with the RECLAIM Arbitrator role.')
    case = db.get(m.Case, d.case_id)
    parties = {case.account_id, chosen_response(db, case).account_id}
    if db.scalar(select(m.Member.id).where(m.Member.user_id == arb.id, m.Member.account_id.in_(parties)).limit(1)): fail(422, 'conflict_of_interest', 'This arbitrator belongs to one of the two accounts.')
    d.arbitrator_id, d.assigned_by, d.assigned_at, d.status = arb.id, user.id, utcnow(), 'assigned'; d.version += 1
    log(db, case, 'assigned', f'SevaSutra assigned {d.code} to an independent arbitrator.', 'staff', user)
    notify.assigned(db, case, d, arb)
    audit(db, user, request.state.request_id, 'reclaim.dispute.assigned', 'reclaim_cases', case.id, None, {'dispute': d.code, 'arbitrator': arb.full_name})
    db.commit()
    return c.encode(dispute_row(db, d))


@router.get('/admin/cases/{ident}/files/{file_id}')
def staff_file(ident: uuid.UUID, file_id: uuid.UUID, request: Request, user: User = Depends(staff_view), db: Session = Depends(get_db)):
    case = company_record(db, m.Case, ident, user.company_id)
    row = db.scalar(select(m.CaseFile).where(m.CaseFile.id == file_id, m.CaseFile.case_id == case.id))
    if not row: fail(404, 'record_not_found', 'This file does not exist.')
    audit(db, user, request.state.request_id, 'reclaim.file.viewed', 'reclaim_cases', case.id, None, {'file': row.filename}); db.commit()
    return file_response(row)


# ---------- arbitrators ----------

def my_dispute(db, user, ident, lock=False):
    q = select(m.Dispute).where(m.Dispute.id == ident, m.Dispute.company_id == user.company_id, m.Dispute.arbitrator_id == user.id)
    d = db.scalar(q.with_for_update().execution_options(populate_existing=True) if lock else q)
    if not d: fail(404, 'record_not_found', 'This dispute is not assigned to you.')
    return d


@router.get('/arbitration/disputes')
def my_disputes(user: User = Depends(arbitrate), db: Session = Depends(get_db)):
    rows = db.scalars(select(m.Dispute).where(m.Dispute.company_id == user.company_id, m.Dispute.arbitrator_id == user.id).order_by(m.Dispute.status, m.Dispute.assigned_at.desc()).limit(200))
    return c.encode({'items': [dispute_row(db, d) for d in rows]})


@router.get('/arbitration/disputes/{ident}')
def dispute_detail(ident: uuid.UUID, user: User = Depends(arbitrate), db: Session = Depends(get_db)):
    from .cases import public_case, response_out
    d = my_dispute(db, user, ident); case = db.get(m.Case, d.case_id); chosen = chosen_response(db, case)
    req, prov = db.get(m.Account, case.account_id), db.get(m.Account, chosen.account_id)
    party = lambda a: {'name': name_of(a), 'code': a.code, 'city': a.city_name or '', 'since': a.created_at}
    return c.encode({**dispute_row(db, d), 'case': {**public_case(db, case), 'address': case.address}, 'agreed': response_out(db, chosen),
                     'requester_account': party(req), 'provider_account': party(prov), 'job': job_out(db, case, 'staff'), 'history': history_out(db, case, 'staff'), 'version': d.version})


@router.get('/arbitration/disputes/{ident}/files/{file_id}')
def arbitrator_file(ident: uuid.UUID, file_id: uuid.UUID, user: User = Depends(arbitrate), db: Session = Depends(get_db)):
    d = my_dispute(db, user, ident)
    row = db.scalar(select(m.CaseFile).where(m.CaseFile.id == file_id, m.CaseFile.case_id == d.case_id))
    if not row: fail(404, 'record_not_found', 'This file does not exist.')
    return file_response(row)


@router.post('/arbitration/disputes/{ident}/decision')
def decide(ident: uuid.UUID, data: Decision, request: Request, user: User = Depends(arbitrate), db: Session = Depends(get_db)):
    d = my_dispute(db, user, ident, lock=True); check_version(d, data.version)
    if d.status != 'assigned': fail(409, 'invalid_status', 'This dispute has been decided.')
    case = db.scalar(select(m.Case).where(m.Case.id == d.case_id).with_for_update()); p = payment_of(db, case.id)
    if p and data.provider_amount > p.amount: fail(422, 'amount_too_high', f'The provider can receive at most the amount paid, ₹{p.amount:,.2f}.')
    d.provider_amount, d.decision, d.decided_at, d.status = data.provider_amount, data.decision.strip(), utcnow(), 'decided'; d.version += 1
    p = settle(db, case, data.provider_amount, 'arbitration')
    log(db, case, 'decided', f'The arbitrator decided {d.code}: ' + (f'₹{p.provider_amount:,.2f} to the provider, ₹{p.refund_amount:,.2f} refunded to the requester. ' if p else '') + d.decision, 'arbitrator', user)
    for f in db.scalars(select(m.CaseFile).where(m.CaseFile.case_id == case.id, m.CaseFile.encrypted.is_not(None))):   # both sides may keep copies for a while
        f.expires_at = utcnow() + timedelta(days=db.get(m.Settings, case.company_id).review_days)
    notify.decided(db, case, chosen_response(db, case), d, p)
    audit(db, user, request.state.request_id, 'reclaim.dispute.decided', 'reclaim_cases', case.id, None, {'dispute': d.code, 'provider_amount': d.provider_amount, 'payment': payment_out(p)})
    db.commit()
    return dispute_detail(d.id, user, db)


# ---------- background: reminders, automatic acceptance, removing old files ----------

def tick(db):
    now = utcnow()
    for case in db.scalars(select(m.Case).where(m.Case.status == 'delivered').with_for_update(skip_locked=True)):
        chosen = chosen_response(db, case)
        if case.review_until <= now:
            p = payment_of(db, case.id)
            settle(db, case, p.amount if p else 0, 'automatic')
            log(db, case, 'completed', 'The review period ended without a problem being raised, so the work was accepted automatically.' + (f' ₹{p.provider_amount:,.2f} released to the provider.' if p else ''))
            notify.completed(db, case, chosen, p, 'automatic')
            db.add(AuditEvent(company_id=case.company_id, actor_id=None, request_id=str(uuid.uuid4()), action='reclaim.case.completed', entity_type='reclaim_cases',
                              entity_id=str(case.id), after_data=c.encode({'how': 'automatic', 'payment': payment_out(p)})))
            continue
        settings = db.get(m.Settings, case.company_id)
        due = [d for d in settings.reminder_days or [] if d not in (case.reminded or []) and case.delivered_at + timedelta(days=d) <= now]
        if due:
            notify.reminder(db, case, chosen); case.reminded = sorted({*(case.reminded or []), *due})
    for f in db.scalars(select(m.CaseFile).join(m.Case, m.Case.id == m.CaseFile.case_id)
                        .where(m.CaseFile.encrypted.is_not(None), m.CaseFile.expires_at <= now, m.Case.status != 'disputed')):
        f.encrypted, f.removed_at = None, now
    db.commit()
