"""Supplier compliance at evaluation time, in the way sourcing suites (SAP Ariba and others) do it: a checklist of
qualification evidence per bidder, a company policy that says which checks are required and what happens when one
fails (a score penalty, or exclusion from award), and the checklist frozen with the evaluation when the award is sent
for approval.

The evidence is what the app already verifies: supplier onboarding documents (PAN, business registration, GST,
compliance declaration), supplier certificates in Documents (ISO, FSSAI and similar, with expiry dates) and, from the
auction itself, technical qualification and acceptance of this revision's terms. Bank proof is never shown here."""
import uuid
from sqlalchemy import select
from app.core.security import fail
from app.masters import models as master
from app.masters.service import check_version
from app.auctions import models as am, participants as ap
from app.sales import common as c
from . import models as m

CHECKS = {
    'gst': 'GST registration certificate',
    'registration': 'Business registration (incorporation / shop licence)',
    'pan': 'PAN card',
    'compliance': 'Compliance declaration (onboarding)',
    'certificate': 'Quality / food-safety certificate (ISO, FSSAI…)',
    'qualification': 'Technical qualification for this auction',
    'terms': "Accepted this auction's terms",
}
ONBOARDING = ('gst', 'registration', 'pan', 'compliance')
KIND_LABEL = {'gst': 'GST certificate', 'registration': 'Business registration', 'pan': 'PAN card', 'compliance': 'Compliance declaration'}
DEFAULT = {'checks': ['gst', 'registration', 'pan', 'certificate', 'terms'], 'mode': 'penalty', 'penalty': 30}
CONTRACT_DEFAULT = {'quantity_tolerance': 10, 'extras_cap': 20}  # % of each awarded quantity; % of the award value
RELAXED = {'checks': ['terms'], 'mode': 'penalty', 'penalty': 0}
KINDS = ('gst', 'registration', 'pan', 'compliance', 'certificate')


def settings_row(db, company_id, lock=False):
    query = select(m.Settings).where(m.Settings.company_id == company_id)
    return db.scalar(query.with_for_update() if lock else query)


def policy(db, company_id):
    row = settings_row(db, company_id)
    stored = dict(row.compliance) if row else {}
    saved = stored.pop('saved', None)
    relaxed = bool(stored.pop('relaxed', False))
    return {**DEFAULT, **stored, 'relaxed': relaxed, 'can_restore': bool(saved), 'version': row.version if row else 0}


def contract_policy(db, company_id):
    row = settings_row(db, company_id)
    return {**CONTRACT_DEFAULT, **(row.contract if row else {})}


def _store(db, user, version, compliance=None, contract=None):
    row = settings_row(db, user.company_id, lock=True)
    if row:
        check_version(row, version)
        if compliance is not None: row.compliance = compliance
        if contract is not None: row.contract = contract
        row.updated_by = user.id; row.version += 1
    else:
        if version not in (0, None): fail(409, 'edit_conflict', 'This record changed since you opened it. Reload it before saving again.')
        db.add(m.Settings(company_id=user.company_id, compliance=compliance if compliance is not None else dict(DEFAULT),
                          contract=contract if contract is not None else dict(CONTRACT_DEFAULT), updated_by=user.id))
    db.flush()


def view(db, user):
    return {**policy(db, user.company_id), 'labels': CHECKS, 'contract': contract_policy(db, user.company_id)}


def save_policy(db, data, user):
    if any(k not in CHECKS for k in data.checks): fail(422, 'bidnet_compliance_check', 'Unknown compliance check.')
    if data.mode not in ('penalty', 'exclude'): fail(422, 'bidnet_compliance_mode', 'Choose a score penalty or exclusion from award.')
    if not 0 <= data.penalty <= 100: fail(422, 'bidnet_compliance_penalty', 'The penalty must be 0 to 100 points.')
    value = {'checks': [k for k in CHECKS if k in data.checks], 'mode': data.mode, 'penalty': int(data.penalty)}
    contract = None
    if data.quantity_tolerance is not None or data.extras_cap is not None:
        contract = {**contract_policy(db, user.company_id)}
        if data.quantity_tolerance is not None:
            if not 0 <= data.quantity_tolerance <= 50: fail(422, 'bidnet_quantity_tolerance', 'The allowed quantity change is 0 to 50%.')
            contract['quantity_tolerance'] = data.quantity_tolerance
        if data.extras_cap is not None:
            if not 0 <= data.extras_cap <= 100: fail(422, 'bidnet_extras_cap', 'The cap on extra items is 0 to 100% of the award.')
            contract['extras_cap'] = data.extras_cap
    _store(db, user, data.version, value, contract)
    return view(db, user)


def relax(db, data, user):
    """Testing aid: keep only the terms-acceptance check, without penalty. The current policy is kept for Restore."""
    current = policy(db, user.company_id)
    if current['relaxed']: fail(409, 'bidnet_policy_relaxed', 'The policy is already relaxed for testing.')
    saved = {k: current[k] for k in ('checks', 'mode', 'penalty')}
    _store(db, user, data.version, {**RELAXED, 'relaxed': True, 'saved': saved})
    return view(db, user)


def restore(db, data, user):
    row = settings_row(db, user.company_id)
    saved = (row.compliance or {}).get('saved') if row else None
    if not saved: fail(409, 'bidnet_policy_restore', 'There is no earlier policy to restore.')
    _store(db, user, data.version, dict(saved))
    return view(db, user)


# ---- Documents the supplier uploads in BIDNET (verified by a buyer before they count) -----------------------

def doc_out(d, buyer=True):
    out = {'id': str(d.id), 'kind': d.kind, 'label': KIND_LABEL.get(d.kind, 'Certificate'), 'title': d.title, 'filename': d.file.get('filename'), 'size': d.file.get('size'),
           'expires_on': d.expires_on.isoformat() if d.expires_on else None, 'status': d.status, 'review_note': d.review_note,
           'uploaded_at': d.created_at.isoformat(), 'version': d.version}
    if buyer: out['supplier_id'] = str(d.supplier_id)
    return out


def upload(db, supplier_id, kind, title, expires_on, auction_id, raw, filename, user):
    from app.documents import storage
    if kind not in KINDS: fail(422, 'bidnet_document_kind', 'Choose the document type.')
    if not raw: fail(422, 'bidnet_document_file', 'Choose a file.')
    day = c.today(db, user)
    if expires_on and expires_on < day: fail(422, 'bidnet_document_expired', 'This document has already expired.')
    if kind == 'certificate' and not (title or '').strip(): fail(422, 'bidnet_document_title', 'Name the certificate (for example FSSAI licence, ISO 22000).')
    name, mime, sha = storage.validate(filename, raw)
    row = m.SupplierDocument(company_id=user.company_id, supplier_id=supplier_id, auction_id=auction_id, kind=kind,
                             title=((title or '').strip() or KIND_LABEL.get(kind, kind))[:200], expires_on=expires_on, uploaded_by=user.id,
                             file={'filename': name, 'mime': mime, 'sha256': sha, 'size': len(raw), 'key': storage.write(user.company_id, raw)})
    db.add(row); db.flush()
    return row


def supplier_documents(db, company_id, supplier_id):
    return list(db.scalars(select(m.SupplierDocument).where(m.SupplierDocument.company_id == company_id, m.SupplierDocument.supplier_id == supplier_id)
                           .order_by(m.SupplierDocument.created_at.desc())))


def pending_documents(db, user):
    rows = db.scalars(select(m.SupplierDocument).where(m.SupplierDocument.company_id == user.company_id, m.SupplierDocument.status == 'pending')
                      .order_by(m.SupplierDocument.created_at))
    return [{**doc_out(r), 'supplier': db.get(master.Supplier, r.supplier_id).name} for r in rows]


def review(db, row, data, user):
    from app.db.models import utcnow
    check_version(row, data.version)
    if row.status != 'pending': fail(409, 'bidnet_document_state', 'This document was already reviewed.')
    note = (data.note or '').strip()
    if data.decision == 'reject' and len(note) < 5: fail(422, 'bidnet_document_note', 'Say why the document is rejected (at least 5 characters); the supplier sees it.')
    if data.decision == 'verify' and row.kind != 'certificate':  # one current document per kind; the earlier one is superseded
        for old in db.scalars(select(m.SupplierDocument).where(m.SupplierDocument.supplier_id == row.supplier_id, m.SupplierDocument.kind == row.kind,
                                                                m.SupplierDocument.status == 'verified', m.SupplierDocument.id != row.id)):
            old.status = 'superseded'; old.version += 1
    row.status = 'verified' if data.decision == 'verify' else 'rejected'
    row.reviewed_by, row.reviewed_at, row.review_note = user.id, utcnow(), note
    row.version += 1; db.flush()


def file_of(row):
    from app.documents import storage
    return storage.read(row.file['key'], sha=row.file['sha256']), row.file['mime'], row.file['filename']


def _onboarding_docs(db, supplier):
    from app.onboarding import models as om
    enrollment = db.scalar(select(om.Enrollment).where(om.Enrollment.company_id == supplier.company_id, om.Enrollment.supplier_id == supplier.id))
    if not enrollment: return None, []
    application = db.get(om.Application, enrollment.application_id)
    docs = list(db.scalars(select(om.Document).where(om.Document.application_id == application.id, om.Document.status != 'superseded',
                                                     om.Document.kind != 'bank_proof').order_by(om.Document.created_at)))
    return application, docs


def _certificates(db, supplier):
    from app.documents import models as dm
    rows = db.execute(select(dm.Document, dm.Revision).join(dm.Revision, (dm.Revision.document_id == dm.Document.id) & (dm.Revision.number == dm.Document.current_revision))
                      .join(dm.Category, dm.Category.id == dm.Document.category_id).where(
        dm.Document.company_id == supplier.company_id, dm.Document.entity_type == 'supplier', dm.Document.entity_id == supplier.id,
        dm.Document.is_active, dm.Category.code == 'SUPPLIER_CERTIFICATE').order_by(dm.Document.created_at)).all()
    return rows


def check(db, item, supplier_id, rules=None):
    """The compliance checklist and document list for one bidder of this auction revision."""
    rules = rules or policy(db, item.company_id)
    supplier = db.get(master.Supplier, uuid.UUID(str(supplier_id)))
    day = c.today(db, supplier)
    application, docs = _onboarding_docs(db, supplier)
    certificates = _certificates(db, supplier)
    uploaded = [d for d in supplier_documents(db, supplier.company_id, supplier.id) if d.status in ('pending', 'verified', 'rejected')]
    current_upload = {d.kind: d for d in reversed(uploaded) if d.status == 'verified' and not (d.expires_on and d.expires_on < day)}
    participant = db.scalar(select(am.Participant).where(am.Participant.auction_id == item.id, am.Participant.revision == item.revision,
                                                         am.Participant.supplier_id == supplier.id, am.Participant.participation != 'revoked')
                            .order_by(am.Participant.created_at.desc()))
    results = []
    for key, label in CHECKS.items():
        ok, detail = False, ''
        if key in ONBOARDING:
            found = [d for d in docs if d.kind == key]
            current = [d for d in found if d.status == 'verified' and not (d.expires_on and d.expires_on < day)]
            if key == 'gst' and application and not application.data.get('gst_registered'): detail = 'Supplier declared it is not GST-registered'
            elif key in current_upload: ok, detail = True, 'Verified (uploaded in BIDNET)' + (f' · valid to {current_upload[key].expires_on.isoformat()}' if current_upload[key].expires_on else '')
            elif current: ok, detail = True, 'Verified' + (f' · valid to {current[-1].expires_on.isoformat()}' if current[-1].expires_on else '')
            elif found: detail = 'Expired' if any(d.expires_on and d.expires_on < day for d in found) else f'Not verified ({found[-1].status})'
            else: detail = next((f'Uploaded, awaiting verification' for d in uploaded if d.kind == key and d.status == 'pending'), 'Not uploaded' if application else 'Supplier has no onboarding record')
        elif key == 'certificate':
            current = [(d, r) for d, r in certificates if not (r.expires_on and r.expires_on < day)]
            extra = [d.title for d in uploaded if d.kind == 'certificate' and d.status == 'verified' and not (d.expires_on and d.expires_on < day)]
            if current or extra: ok, detail = True, ', '.join([d.title for d, _ in current] + extra)[:200]
            elif any(d.kind == 'certificate' and d.status == 'pending' for d in uploaded): detail = 'Uploaded, awaiting verification'
            else: detail = 'Expired' if certificates else 'None on file'
        elif key == 'qualification':
            ok = bool(participant and participant.qualification == 'qualified'); detail = 'Qualified' if ok else (participant.qualification if participant else 'Not invited')
        elif key == 'terms':
            ok = bool(participant and participant.acceptance.get('terms_digest') == ap.terms_digest(item))
            detail = f"Accepted {participant.acceptance.get('accepted_at', '')[:10]}" if ok else 'Not accepted for this revision'
        results.append({'key': key, 'label': label, 'required': key in rules['checks'], 'ok': ok, 'detail': detail})
    documents = [{'source': 'onboarding', 'id': str(d.id), 'title': KIND_LABEL.get(d.kind, d.kind), 'filename': d.filename, 'status': d.status,
                  'expires_on': d.expires_on.isoformat() if d.expires_on else None, 'expired': bool(d.expires_on and d.expires_on < day)} for d in docs]
    documents += [{'source': 'certificate', 'id': str(d.id), 'title': d.title, 'filename': r.filename, 'status': 'on file',
                   'expires_on': r.expires_on.isoformat() if r.expires_on else None, 'expired': bool(r.expires_on and r.expires_on < day)} for d, r in certificates]
    documents += [{'source': 'bidnet', 'id': str(d.id), 'title': d.title, 'filename': d.file.get('filename'), 'status': d.status,
                   'expires_on': d.expires_on.isoformat() if d.expires_on else None, 'expired': bool(d.expires_on and d.expires_on < day), 'version': d.version}
                  for d in uploaded]
    failed = [r['label'] for r in results if r['required'] and not r['ok']]
    return {'passed': not failed, 'failed': failed, 'checks': results, 'documents': documents}


def document(db, item, supplier_id, source, doc_id):
    """A compliance document of a supplier who bid in this auction: (raw, mime, filename)."""
    from app.documents import models as dm, storage
    supplier = db.get(master.Supplier, supplier_id)
    bid = db.scalar(select(am.Bid.id).where(am.Bid.auction_id == item.id, am.Bid.revision == item.revision, am.Bid.supplier_id == supplier_id).limit(1))
    if not supplier or supplier.company_id != item.company_id or not bid: fail(404, 'bidnet_document', 'This document is unavailable.')
    if source == 'onboarding':
        from app.onboarding.routes import file_response
        _, docs = _onboarding_docs(db, supplier)
        doc = next((d for d in docs if d.id == doc_id), None)
        if not doc: fail(404, 'bidnet_document', 'This document is unavailable.')
        return file_response(doc)
    if source == 'bidnet':
        row = db.get(m.SupplierDocument, doc_id)
        if not row or row.supplier_id != supplier.id: fail(404, 'bidnet_document', 'This document is unavailable.')
        return file_of(row)
    if source == 'certificate':
        found = next(((d, r) for d, r in _certificates(db, supplier) if d.id == doc_id), None)
        if not found: fail(404, 'bidnet_document', 'This document is unavailable.')
        _, revision = found
        return storage.read(revision.storage_key, sha=revision.sha256), revision.content_type, revision.filename
    fail(404, 'bidnet_document', 'This document is unavailable.')
