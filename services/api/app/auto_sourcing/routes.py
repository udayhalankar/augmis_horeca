import uuid
from typing import Any
from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field
from sqlalchemy.orm import Session
from app.api.dependencies import current_user, require_permission
from app.core.security import fail
from app.db.session import get_db
from app.masters.schemas import Input
from app.sales import common as c
from . import service as v


class PolicyInput(Input):
    command_id: uuid.UUID
    version: int | None = Field(default=None, ge=1)
    buyer_id: uuid.UUID
    enabled: bool = False
    settings: dict[str, Any] = Field(default_factory=dict)


class PolicyDecision(Input):
    command_id: uuid.UUID
    version: int = Field(ge=1)
    note: str = Field(default='', max_length=2000)


class Run(Input):
    command_id: uuid.UUID


router = APIRouter(prefix='/api/v1/auto-sourcing', tags=['Auto-sourcing'], dependencies=[Depends(require_permission('auctions.view'))])
public = APIRouter(prefix='/api/v1/public', tags=['Public auction board'])
account = APIRouter(prefix='/api/v1/auto-sourcing', tags=['Auto-sourcing'])


@router.get('/policy')
def policy(user=Depends(require_permission('auctions.view')), db: Session = Depends(get_db)):
    return v.output_policy(db, v.policy_for(db, user.company_id))


@router.put('/policy')
def save_policy(data: PolicyInput, request: Request, user=Depends(require_permission('auctions.manage')), db: Session = Depends(get_db)):
    return c.command(db, user, request.state.request_id, 'auto-sourcing.policy.save', data, lambda: v.save_policy(db, user, data))


@router.post('/policy/submit')
def submit_policy(data: PolicyDecision, request: Request, user=Depends(require_permission('auctions.manage')), db: Session = Depends(get_db)):
    """Route the policy to the central approval inbox (Approvals)."""
    return c.command(db, user, request.state.request_id, 'auto-sourcing.policy.submit', data, lambda: v.submit_policy(db, user, data))


@router.post('/policy/withdraw')
def withdraw_policy(data: PolicyDecision, request: Request, user=Depends(require_permission('auctions.manage')), db: Session = Depends(get_db)):
    return c.command(db, user, request.state.request_id, 'auto-sourcing.policy.withdraw', data, lambda: v.withdraw_policy(db, user, data))


@router.post('/policy/suspend')
def suspend_policy(data: PolicyDecision, request: Request, user=Depends(require_permission('auctions.manage')), db: Session = Depends(get_db)):
    return c.command(db, user, request.state.request_id, 'auto-sourcing.policy.suspend', data, lambda: v.suspend_policy(db, user, data))


@router.post('/run')
def run(data: Run, request: Request, user=Depends(require_permission('auctions.manage')), db: Session = Depends(get_db)):
    """Run the automation now instead of waiting for the background schedule."""
    return c.command(db, user, request.state.request_id, 'auto-sourcing.run', data, lambda: v.sweep_company(db, user.company_id))


@router.get('/batches')
def batches(page: int = Query(default=1, ge=1), user=Depends(require_permission('auctions.view')), db: Session = Depends(get_db)):
    return v.batches(db, user, page)


@public.get('/auction-board/{slug}')
def board(slug: str, db: Session = Depends(get_db)):
    """Public listing: items, quantities, delivery area and live prices. Never customer identity."""
    return v.board(db, slug)


@account.get('/board-link')
def board_link(user=Depends(current_user), db: Session = Depends(get_db)):
    """Where the signed-in user's company publishes its auction board (staff and supplier logins)."""
    from sqlalchemy import select
    from app.commerce.models import Store
    if not any(c.permitted(user, code) for code in ('auctions.view', 'auctions.bid')):
        fail(403, 'permission_denied', 'Auction access is required.')
    store = db.scalar(select(Store).where(Store.company_id == user.company_id, Store.is_enabled))
    if not store: fail(404, 'auction_board_not_found', 'The auction board is published with the business storefront. Enable the storefront first.')
    return {'slug': store.slug, 'path': f'/auction-board/{store.slug}'}
