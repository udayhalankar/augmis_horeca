import uuid
from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.session import get_db
from app.masters.service import company_record, check_version
from app.masters import models as master
from app.auctions import service as av
from app.sales import common as c
from types import SimpleNamespace
from . import models as m, schemas as s, service as v, compliance as cp

router = APIRouter(prefix='/api/v1/bidnet', tags=['BIDNET'], dependencies=[Depends(require_permission('auctions.view'))])
portal = APIRouter(prefix='/api/v1/supplier/bidnet', tags=['BIDNET supplier'], dependencies=[Depends(require_permission('srm.portal'))])

VIEW, WRITE, AWARD, MANAGE = (require_permission(x) for x in ('auctions.view', 'auctions.write', 'auctions.award', 'auctions.manage'))


def done(db, value):
    db.commit()
    return value


def file_response(raw, mime, filename):
    from urllib.parse import quote
    return Response(raw, media_type=mime, headers={'Content-Disposition': "attachment; filename*=UTF-8''" + quote(filename), 'Cache-Control': 'no-store',
                                                   'X-Content-Type-Options': 'nosniff', 'Content-Security-Policy': "sandbox; default-src 'none'"})


async def read_upload(file):
    from app.documents import storage
    try: raw = await file.read(storage.LIMIT + 1)
    finally: await file.close()
    return raw


@router.get('/overview')
def overview(user=Depends(VIEW), db: Session = Depends(get_db)):
    return done(db, v.overview(db, user))


# ---- Settings (compliance policy) ----

@router.get('/settings')
def settings(user=Depends(VIEW), db: Session = Depends(get_db)):
    return done(db, {**cp.view(db, user), 'can_manage': c.permitted(user, 'auctions.manage')})


@router.put('/settings')
def save_settings(data: s.SettingsInput, user=Depends(MANAGE), db: Session = Depends(get_db)):
    return done(db, {**cp.save_policy(db, data, user), 'can_manage': True})


@router.post('/settings/relax')
def relax_settings(data: s.Versioned, user=Depends(MANAGE), db: Session = Depends(get_db)):
    return done(db, {**cp.relax(db, data, user), 'can_manage': True})


@router.post('/settings/restore')
def restore_settings(data: s.Versioned, user=Depends(MANAGE), db: Session = Depends(get_db)):
    return done(db, {**cp.restore(db, data, user), 'can_manage': True})


# ---- Sourcing rules (company, buyer, auction) ----

from . import rules as rl, commitment as cm


@router.get('/rules')
def rules(user=Depends(VIEW), db: Session = Depends(get_db)):
    return done(db, {**rl.view(db, user, user.company_id), 'can_manage': c.permitted(user, 'auctions.manage'), 'can_buyer': c.permitted(user, 'auctions.write'),
                     'buyer_name': user.company.name if getattr(user, 'company', None) else ''})


@router.put('/rules/company')
def save_company_rules(data: s.CompanyRules, user=Depends(MANAGE), db: Session = Depends(get_db)):
    rl.save_company(db, data, user)
    return done(db, rl.view(db, user, user.company_id))


@router.put('/rules/buyer')
def save_buyer_rules(data: s.BuyerRulesInput, user=Depends(WRITE), db: Session = Depends(get_db)):
    rl.save_buyer(db, data, user, user.company_id)  # phase 1: the company is the buyer entity
    return done(db, rl.view(db, user, user.company_id))


# ---- Winner did not sign / withdrawals / deviations / deposits ----

@router.post('/contracts/{ident}/next-bidder')
def next_bidder(ident: uuid.UUID, data: s.NextBidder, user=Depends(AWARD), db: Session = Depends(get_db)):
    c.lock(db, user)
    row = v.own_contract(db, ident, user, True)
    cm.award_next(db, row, data, user)
    return done(db, v.contract_detail(db, row, user))


@router.post('/contracts/{ident}/new-event')
def new_event(ident: uuid.UUID, data: s.NewEvent, user=Depends(AWARD), db: Session = Depends(get_db)):
    row = v.own_contract(db, ident, user, True)
    cm.new_event(db, row, data, user)
    return done(db, v.contract_detail(db, row, user))


@router.post('/contracts/{ident}/withdraw')
def withdraw(ident: uuid.UUID, data: s.Withdraw, user=Depends(AWARD), db: Session = Depends(get_db)):
    row = v.own_contract(db, ident, user, True); check_version(row, data.version)
    if row.status not in v.WITHDRAWABLE: fail(409, 'bidnet_contract_state', 'This contract has already ended.')
    if len(data.reason.strip()) < 10: fail(422, 'bidnet_withdraw_reason', 'Say why the award is withdrawn (at least 10 characters).')
    cm.withdraw_award(db, row, user, data.reason.strip())
    row.response = {**row.response, 'history': cm.history(row, f'Award withdrawn by {user.full_name}; contract and PO cancelled: {data.reason.strip()}')}
    return done(db, v.contract_detail(db, row, user))


@router.get('/suppliers/{ident}/deviations')
def supplier_deviations(ident: uuid.UUID, user=Depends(VIEW), db: Session = Depends(get_db)):
    supplier = company_record(db, master.Supplier, ident, user.company_id)
    return done(db, {'supplier': supplier.name, **cm.summary(db, user.company_id, ident),
                     'all': [cm.deviation_out(db, d) for d in cm.deviations(db, user.company_id, ident, active_only=False)]})


@router.post('/suppliers/{ident}/deviations')
def add_deviation(ident: uuid.UUID, data: s.DeviationInput, user=Depends(AWARD), db: Session = Depends(get_db)):
    return done(db, cm.deviation_out(db, cm.add_manual(db, ident, data, user)))


@router.post('/deviations/{ident}/withdraw')
def withdraw_deviation(ident: uuid.UUID, data: s.DeviationWithdraw, user=Depends(MANAGE), db: Session = Depends(get_db)):
    row = company_record(db, m.Deviation, ident, user.company_id, lock=True)
    cm.withdraw_deviation(db, row, data, user)
    return done(db, cm.deviation_out(db, row))


@router.get('/auctions/{ident}/deposits')
def deposits(ident: uuid.UUID, user=Depends(VIEW), db: Session = Depends(get_db)):
    return done(db, cm.deposits(db, av.own(db, ident, user)))


@router.post('/auctions/{ident}/deposits')
def add_deposit(ident: uuid.UUID, data: s.DepositInput, user=Depends(WRITE), db: Session = Depends(get_db)):
    item = av.own(db, ident, user)
    cm.add_deposit(db, item, data, user)
    return done(db, cm.deposits(db, item))


@router.post('/deposits/{ident}')
def update_deposit(ident: uuid.UUID, data: s.DepositUpdate, user=Depends(WRITE), db: Session = Depends(get_db)):
    row = company_record(db, m.Deposit, ident, user.company_id, lock=True)
    cm.update_deposit(db, row, data, user)
    return done(db, cm.deposits(db, av.own(db, row.auction_id, user)))


# ---- Compliance documents uploaded by suppliers ----

@router.get('/compliance/documents')
def compliance_documents(user=Depends(VIEW), db: Session = Depends(get_db)):
    return done(db, {'items': cp.pending_documents(db, user), 'kinds': {k: cp.CHECKS[k] for k in cp.KINDS}})


@router.post('/compliance/documents/{ident}/review')
def review_document(ident: uuid.UUID, data: s.DocumentReview, user=Depends(AWARD), db: Session = Depends(get_db)):
    row = company_record(db, m.SupplierDocument, ident, user.company_id, lock=True)
    cp.review(db, row, data, user)
    return done(db, cp.doc_out(row))


@router.get('/compliance/documents/{ident}/file')
def compliance_file(ident: uuid.UUID, user=Depends(VIEW), db: Session = Depends(get_db)):
    return file_response(*cp.file_of(company_record(db, m.SupplierDocument, ident, user.company_id)))


# ---- Scoring ----

@router.get('/auctions/{ident}/scorecard')
def scorecard(ident: uuid.UUID, user=Depends(VIEW), db: Session = Depends(get_db)):
    c.lock(db, user)
    return done(db, v.scorecard(db, av.own(db, ident, user), user))


@router.put('/auctions/{ident}/scorecard')
def save_scorecard(ident: uuid.UUID, data: s.ScorecardInput, user=Depends(WRITE), db: Session = Depends(get_db)):
    c.lock(db, user)
    return done(db, v.save_scorecard(db, av.own(db, ident, user), data, user))


@router.get('/auctions/{ident}/suppliers/{supplier_id}/documents/{source}/{doc_id}')
def supplier_document(ident: uuid.UUID, supplier_id: uuid.UUID, source: str, doc_id: uuid.UUID, user=Depends(VIEW), db: Session = Depends(get_db)):
    result = cp.document(db, av.own(db, ident, user), supplier_id, source, doc_id)
    return result if isinstance(result, Response) else file_response(*result)


@router.post('/auctions/{ident}/scorecard/submit')
def submit_scorecard(ident: uuid.UUID, data: s.ScorecardSubmit, request: Request, user=Depends(AWARD), db: Session = Depends(get_db)):
    return c.command(db, user, request.state.request_id, f'bidnet.{ident}.submit', data, lambda: v.submit_scorecard(db, av.own(db, ident, user), data, user))


# ---- Contracts ----

@router.get('/contracts')
def contracts(status: str = '', user=Depends(VIEW), db: Session = Depends(get_db)):
    return done(db, v.contracts(db, user, status))


@router.post('/contracts')
def create_contract(data: s.ContractCreate, user=Depends(WRITE), db: Session = Depends(get_db)):
    return done(db, v.create_contract(db, data, user))


@router.get('/contracts/{ident}')
def contract(ident: uuid.UUID, user=Depends(VIEW), db: Session = Depends(get_db)):
    return done(db, v.contract_detail(db, v.own_contract(db, ident, user), user))


@router.put('/contracts/{ident}')
def edit_contract(ident: uuid.UUID, data: s.ContractEdit, user=Depends(WRITE), db: Session = Depends(get_db)):
    return done(db, v.edit_contract(db, ident, data, user))


@router.post('/contracts/{ident}/documents')
async def attach(ident: uuid.UUID, file: UploadFile = File(), user=Depends(WRITE), db: Session = Depends(get_db)):
    raw = await read_upload(file)
    v.require_duty(db, user, 'draft')
    return done(db, v.attach(db, ident, raw, file.filename, user))


@router.post('/contracts/{ident}/documents/{doc_id}/remove')
def detach(ident: uuid.UUID, doc_id: str, data: s.Versioned, user=Depends(WRITE), db: Session = Depends(get_db)):
    v.require_duty(db, user, 'draft')
    return done(db, v.detach(db, ident, doc_id, data, user))


@router.get('/contracts/{ident}/documents/{doc_id}')
def download(ident: uuid.UUID, doc_id: str, user=Depends(VIEW), db: Session = Depends(get_db)):
    return file_response(*v.document_file(db, v.own_contract(db, ident, user), doc_id))


@router.post('/contracts/{ident}/submit')
def submit_contract(ident: uuid.UUID, data: s.Versioned, user=Depends(WRITE), db: Session = Depends(get_db)):
    return done(db, v.submit_contract(db, ident, data, user))


@router.post('/contracts/{ident}/decision')
def decide(ident: uuid.UUID, data: s.StepDecision, user=Depends(VIEW), db: Session = Depends(get_db)):
    return done(db, v.decide(db, ident, data, user))


@router.post('/contracts/{ident}/quotes/request')
def request_quotes(ident: uuid.UUID, data: s.SendContract, user=Depends(WRITE), db: Session = Depends(get_db)):
    return done(db, v.request_quotes(db, ident, data, user))


@router.post('/contracts/{ident}/quotes/decide')
def decide_quotes(ident: uuid.UUID, data: s.QuoteDecision, user=Depends(WRITE), db: Session = Depends(get_db)):
    return done(db, v.decide_quotes(db, ident, data, user))


@router.post('/contracts/{ident}/send')
def send(ident: uuid.UUID, data: s.SendContract, user=Depends(WRITE), db: Session = Depends(get_db)):
    return done(db, v.send_contract(db, ident, data, user))


# ---- Clarifications and disputes ----

@router.get('/cases')
def cases(status: str = 'open', user=Depends(VIEW), db: Session = Depends(get_db)):
    if status not in ('', 'open', 'closed', 'converted'): fail(422, 'bidnet_case_status', 'Unknown status.')
    return done(db, v.cases(db, user, status))


@router.post('/cases')
def open_case(data: s.CaseCreate, user=Depends(WRITE), db: Session = Depends(get_db)):
    return done(db, v.case_out(db, v.open_case(db, data, user)))


@router.get('/cases/{ident}')
def case(ident: uuid.UUID, user=Depends(VIEW), db: Session = Depends(get_db)):
    return done(db, v.case_out(db, company_record(db, m.Case, ident, user.company_id)))


async def read_files(files):
    return [(await read_upload(f), f.filename or '') for f in files or []]


@router.post('/cases/{ident}/messages')
async def message(ident: uuid.UUID, body: str = Form(max_length=8000), version: int = Form(), internal: bool = Form(default=False),
                  files: list[UploadFile] = File(default=[]), user=Depends(WRITE), db: Session = Depends(get_db)):
    raw = await read_files(files)
    row = company_record(db, m.Case, ident, user.company_id, lock=True)
    v.post_message(db, row, SimpleNamespace(body=body, version=version), user, 'internal' if internal else 'buyer', raw)
    return done(db, v.case_out(db, row))


@router.get('/cases/{ident}/files/{file_id}')
def case_file(ident: uuid.UUID, file_id: str, user=Depends(VIEW), db: Session = Depends(get_db)):
    return file_response(*v.case_file(db, company_record(db, m.Case, ident, user.company_id), file_id))


@router.post('/cases/{ident}/reopen')
def reopen(ident: uuid.UUID, data: s.Reopen, user=Depends(WRITE), db: Session = Depends(get_db)):
    row = company_record(db, m.Case, ident, user.company_id, lock=True)
    v.reopen_case(db, row, data, user, 'buyer')
    return done(db, v.case_out(db, row))


@router.post('/cases/{ident}/escalate')
def escalate(ident: uuid.UUID, data: s.Escalate, user=Depends(WRITE), db: Session = Depends(get_db)):
    row = company_record(db, m.Case, ident, user.company_id, lock=True)
    v.escalate_case(db, row, data, user)
    return done(db, v.case_out(db, row))


@router.post('/cases/{ident}/tag')
def tag(ident: uuid.UUID, data: s.CaseTag, user=Depends(WRITE), db: Session = Depends(get_db)):
    row = company_record(db, m.Case, ident, user.company_id, lock=True)
    v.tag_case(db, row, data, user)
    return done(db, v.case_out(db, row))


@router.post('/cases/{ident}/close')
def close(ident: uuid.UUID, data: s.Versioned, user=Depends(WRITE), db: Session = Depends(get_db)):
    row = company_record(db, m.Case, ident, user.company_id, lock=True)
    v.close_case(db, row, data, user)
    return done(db, v.case_out(db, row))


@router.post('/cases/{ident}/change-request')
def change_request(ident: uuid.UUID, data: s.ChangeRequest, user=Depends(WRITE), db: Session = Depends(get_db)):
    row = company_record(db, m.Case, ident, user.company_id, lock=True)
    contract = v.change_request(db, row, data, user)
    return done(db, {'case': v.case_out(db, row), 'contract': v.contract_detail(db, contract, user)})


# ---- Approval chains ----

@router.get('/chains')
def chains(user=Depends(VIEW), db: Session = Depends(get_db)):
    return done(db, v.chains(db, user))


@router.post('/chains')
def create_chain(data: s.ChainInput, user=Depends(MANAGE), db: Session = Depends(get_db)):
    return done(db, v.save_chain(db, data, user))


@router.put('/chains/{ident}')
def edit_chain(ident: uuid.UUID, data: s.ChainInput, user=Depends(MANAGE), db: Session = Depends(get_db)):
    return done(db, v.save_chain(db, data, user, ident))


@router.post('/chains/test')
def test_chain(data: s.ChainTest, user=Depends(VIEW), db: Session = Depends(get_db)):
    facts = {'amount': data.amount, 'categories': [data.category] if data.category else [], 'region': data.region, 'payment_terms_changed': data.payment_terms_changed}
    chain = v.pick_chain(db, user, facts)
    return done(db, {'chain': chain, 'stages': v.stages(chain['steps'])})


# ---- Team ----

@router.get('/team')
def team(user=Depends(VIEW), db: Session = Depends(get_db)):
    return done(db, v.team_view(db, user))


@router.post('/team/members')
def add_member(data: s.MemberInput, user=Depends(MANAGE), db: Session = Depends(get_db)):
    if not data.user_id: fail(422, 'bidnet_member_user', 'Choose a user.')
    v.add_member(db, data, user)
    return done(db, v.team_view(db, user))


@router.put('/team/members/{ident}')
def edit_member(ident: uuid.UUID, data: s.MemberInput, user=Depends(MANAGE), db: Session = Depends(get_db)):
    v.edit_member(db, ident, data, user)
    return done(db, v.team_view(db, user))


@router.put('/team/roles')
def save_roles(data: s.RolesInput, user=Depends(MANAGE), db: Session = Depends(get_db)):
    v.save_roles(db, data, user)
    return done(db, v.team_view(db, user))


# ---- Supplier portal ----

BID = require_permission('auctions.bid')


@portal.get('/overview')
def supplier_overview(user=Depends(BID), db: Session = Depends(get_db)):
    return done(db, v.supplier_overview(db, user))


@portal.get('/contracts/{ident}')
def supplier_contract(ident: uuid.UUID, user=Depends(BID), db: Session = Depends(get_db)):
    row = v.supplier_contract(db, ident, user)
    if row.status == 'sent' and not any(h['text'].startswith('Opened') for h in row.response.get('history', [])):
        from app.db.models import utcnow
        row.response = {**row.response, 'history': [*row.response.get('history', []), {'at': utcnow().isoformat(), 'text': f'Opened by {user.full_name}'}]}
    return done(db, v.supplier_contract_view(db, row, user))


@portal.post('/contracts/{ident}/sign-code')
def supplier_sign_code(ident: uuid.UUID, channel: str = Form(default='email', max_length=5), user=Depends(BID), db: Session = Depends(get_db)):
    row = v.supplier_contract(db, ident, user)
    db.refresh(row, with_for_update=True)
    code = v.sign_code(db, row, user, channel)
    db.commit()
    try: sent_to, shown = v.deliver_code(db, row, user, code, channel)
    except RuntimeError: fail(503, 'bidnet_sms_failed', 'The SMS could not be sent. Ask for the code by email.')
    return {'sent_to': sent_to, 'channel': channel, 'expires_in_minutes': v.SIGN_MINUTES, **({'dev_code': shown} if shown else {})}


@portal.post('/contracts/{ident}/quote')
def supplier_quote(ident: uuid.UUID, data: s.QuoteInput, user=Depends(BID), db: Session = Depends(get_db)):
    row = v.supplier_contract(db, ident, user)
    db.refresh(row, with_for_update=True)
    v.quote_extras(db, row, data, user)
    return done(db, v.supplier_contract_view(db, row, user))


# ---- Supplier compliance documents ----

@portal.get('/compliance')
def supplier_compliance(user=Depends(BID), db: Session = Depends(get_db)):
    supplier_id = v.supplier_of(db, user)
    docs = cp.supplier_documents(db, user.company_id, supplier_id)
    return done(db, {'items': [cp.doc_out(d, buyer=False) for d in docs], 'kinds': {k: cp.CHECKS[k] for k in cp.KINDS},
                     'required': [k for k in cp.policy(db, user.company_id)['checks'] if k in cp.KINDS]})


@portal.post('/compliance')
async def supplier_upload(kind: str = Form(max_length=20), title: str = Form(default='', max_length=200), expires_on: str = Form(default='', max_length=10),
                          auction_id: str = Form(default='', max_length=40), file: UploadFile = File(), user=Depends(BID), db: Session = Depends(get_db)):
    from datetime import date
    raw = await read_upload(file)
    supplier_id = v.supplier_of(db, user)
    try:
        expires = date.fromisoformat(expires_on) if expires_on else None
        auction = uuid.UUID(auction_id) if auction_id else None
    except ValueError: fail(422, 'bidnet_document_date', 'Give the expiry date as YYYY-MM-DD.')
    if auction: av.own(db, auction, user)
    row = cp.upload(db, supplier_id, kind, title, expires, auction, raw, file.filename or '', user)
    return done(db, cp.doc_out(row, buyer=False))


@portal.get('/compliance/{ident}/file')
def supplier_compliance_file(ident: uuid.UUID, user=Depends(BID), db: Session = Depends(get_db)):
    row = company_record(db, m.SupplierDocument, ident, user.company_id)
    if row.supplier_id != v.supplier_of(db, user): fail(404, 'record_not_found', 'This record does not exist in your company.')
    return file_response(*cp.file_of(row))


@portal.post('/contracts/{ident}/respond')
async def supplier_respond(ident: uuid.UUID, request: Request, decision: str = Form(max_length=10), version: int = Form(),
                           comments: str = Form(default='', max_length=2000), signer_name: str = Form(default='', max_length=150),
                           signer_title: str = Form(default='', max_length=120), authorised: bool = Form(default=False),
                           code: str = Form(default='', max_length=10), files: list[UploadFile] = File(default=[]),
                           user=Depends(BID), db: Session = Depends(get_db)):
    raw = await read_files(files)
    row = v.supplier_contract(db, ident, user)
    db.refresh(row, with_for_update=True)
    data = SimpleNamespace(decision=decision, version=version, comments=comments, signer_name=signer_name, signer_title=signer_title, authorised=authorised, code=code)
    client = {'ip': request.client.host if request.client else '', 'user_agent': request.headers.get('user-agent', '')}
    v.respond(db, row, data, raw, user, client)
    return done(db, v.supplier_contract_view(db, row, user))


@portal.get('/contracts/{ident}/attachments/{doc_id}')
def supplier_attachment(ident: uuid.UUID, doc_id: str, user=Depends(BID), db: Session = Depends(get_db)):
    row = v.supplier_contract(db, ident, user)
    if not any(d['id'] == doc_id for d in row.response.get('attachments', [])): fail(404, 'bidnet_document', 'This document is unavailable.')
    return file_response(*v.document_file(db, row, doc_id))


@portal.get('/contracts/{ident}/signed')
def supplier_signed(ident: uuid.UUID, user=Depends(BID), db: Session = Depends(get_db)):
    return file_response(*v.document_file(db, v.supplier_contract(db, ident, user), 'signed'))


@portal.get('/cases')
def supplier_cases(user=Depends(BID), db: Session = Depends(get_db)):
    return done(db, v.supplier_cases(db, user))


@portal.post('/cases')
def supplier_open_case(data: s.CaseCreate, user=Depends(BID), db: Session = Depends(get_db)):
    supplier_id = v.supplier_of(db, user)
    data.supplier_id = None
    row = v.open_case(db, data, user, 'supplier', supplier_id)
    return done(db, v.case_out(db, row, 'supplier', supplier_id))


@portal.post('/cases/{ident}/messages')
async def supplier_message(ident: uuid.UUID, body: str = Form(max_length=8000), version: int = Form(), files: list[UploadFile] = File(default=[]),
                           user=Depends(BID), db: Session = Depends(get_db)):
    raw = await read_files(files)
    row, supplier_id = v.supplier_case(db, ident, user)
    v.post_message(db, row, SimpleNamespace(body=body, version=version), user, 'supplier', raw)
    return done(db, v.case_out(db, row, 'supplier', supplier_id))


@portal.post('/cases/{ident}/reopen')
def supplier_reopen(ident: uuid.UUID, data: s.Reopen, user=Depends(BID), db: Session = Depends(get_db)):
    row, supplier_id = v.supplier_case(db, ident, user)
    v.reopen_case(db, row, data, user, 'supplier')
    return done(db, v.case_out(db, row, 'supplier', supplier_id))


@portal.get('/cases/{ident}/files/{file_id}')
def supplier_case_file(ident: uuid.UUID, file_id: str, user=Depends(BID), db: Session = Depends(get_db)):
    supplier_id = v.supplier_of(db, user)
    row = company_record(db, m.Case, ident, user.company_id)
    visible = row.supplier_id == supplier_id or row.kind == 'clarification'
    if not visible: fail(404, 'record_not_found', 'This record does not exist in your company.')
    return file_response(*v.case_file(db, row, file_id, 'supplier', supplier_id))
