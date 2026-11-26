"""Sales-owned lifecycle transitions after owning modules validate physical evidence."""
from app.core.security import fail

TRANSITIONS={
    'reservation':({'credit_approved'},'allocated'),
    'partial_reservation':({'credit_approved'},'credit_approved'),
    'release':({'credit_approved','allocated','picking','packed'},'credit_approved'),
    'pick':({'allocated','picking'},'picking'),
    'pack':({'picking'},'packed'),
    'dispatch':({'packed'},'dispatched'),
    'delivery':({'dispatched'},'delivered'),
}

def advance(order,user,action,at=None):
    allowed,target=TRANSITIONS[action]
    if order.company_id!=user.company_id or order.status not in allowed:
        fail(409,'fulfilment_transition','The Sales Order cannot accept this fulfilment transition.')
    order.status=target;order.version+=1
    if action=='delivery':
        if not at:raise ValueError('A verified delivery timestamp is required')
        order.delivered_at=at
