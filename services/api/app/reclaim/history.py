"""Each RECLAIM request's history: one line per thing that happened, with who did it.

Who reads a line:
- the requester: everything about their request except what concerns only a provider who was not chosen;
- the chosen provider: everything from the moment a provider is chosen, plus their own response lines;
- another provider: only the lines about their own response;
- staff and the assigned arbitrator: everything.
Text carries no contact details or exact locations; those stay in the fields that already guard them."""
from sqlalchemy import or_, select
from app.db.models import utcnow
from . import models as m

BOTH = ('requester', 'provider')


def log(db, case, kind, text, actor='system', user=None, seen_by=BOTH, provider_account_id=None):
    db.add(m.CaseEvent(company_id=case.company_id, case_id=case.id, actor_id=user.id if user else None, actor=actor, kind=kind, text=text,
                       seen_by=list(seen_by), provider_account_id=provider_account_id, created_at=utcnow()))


def history_out(db, case, side, account_id=None):
    """side: requester | provider | staff. For a provider, account_id says which one."""
    q = select(m.CaseEvent).where(m.CaseEvent.case_id == case.id)
    if side == 'requester':
        q = q.where(m.CaseEvent.seen_by.contains(['requester']))
    elif side == 'provider':
        chosen = db.get(m.Response, case.accepted_response_id) if case.accepted_response_id else None
        mine = m.CaseEvent.provider_account_id == account_id
        if chosen and chosen.account_id == account_id:   # the chosen provider: shared lines, and lines about them
            q = q.where(m.CaseEvent.seen_by.contains(['provider']), or_(m.CaseEvent.provider_account_id.is_(None), mine))
        else:
            q = q.where(m.CaseEvent.seen_by.contains(['provider']), mine)
    rows = db.scalars(q.order_by(m.CaseEvent.created_at, m.CaseEvent.id))
    return [{'at': e.created_at, 'actor': e.actor, 'kind': e.kind, 'text': e.text} for e in rows]
