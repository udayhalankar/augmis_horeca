import uuid
from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.core.security import fail
from app.db.session import get_db
from app.masters.service import company_record
from app.auctions import service as av
from app.sales import common as c
from . import models as m, schemas as s, service as v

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


# ---- Scoring ----

@router.get('/auctions/{ident}/scorecard')
def scorecard(ident: uuid.UUID, user=Depends(VIEW), db: Session = Depends(get_db)):
    c.lock(db, user)
    return done(db, v.scorecard(db, av.own(db, ident, user), user))


@router.put('/auctions/{ident}/scorecard')
def save_scorecard(ident: uuid.UUID, data: s.ScorecardInput, user=Depends(WRITE), db: Session = Depends(get_db)):
    c.lock(db, user)
    return done(db, v.save_scorecard(db, av.own(db, ident, user), data, user))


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


@router.post('/cases/{ident}/messages')
def message(ident: uuid.UUID, data: s.Message, user=Depends(WRITE), db: Session = Depends(get_db)):
    row = company_record(db, m.Case, ident, user.company_id, lock=True)
    v.post_message(db, row, data, user, 'internal' if data.internal else 'buyer')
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


@portal.post('/contracts/{ident}/respond')
async def supplier_respond(ident: uuid.UUID, decision: str = Form(max_length=10), version: int = Form(), comments: str = Form(default='', max_length=2000),
                           file: UploadFile | None = File(default=None), user=Depends(BID), db: Session = Depends(get_db)):
    raw = await read_upload(file) if file else b''
    row = v.supplier_contract(db, ident, user)
    db.refresh(row, with_for_update=True)
    v.respond(db, row, decision, comments, version, raw, file.filename if file else '', user)
    return done(db, v.supplier_contract_view(db, row, user))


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
def supplier_message(ident: uuid.UUID, data: s.Message, user=Depends(BID), db: Session = Depends(get_db)):
    row, supplier_id = v.supplier_case(db, ident, user)
    v.post_message(db, row, data, user, 'supplier')
    return done(db, v.case_out(db, row, 'supplier', supplier_id))
