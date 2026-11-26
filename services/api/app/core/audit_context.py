"""Transaction-local database attribution, including transactions after a commit."""
import json
from sqlalchemy import event, text
from sqlalchemy.orm import Session


def apply(connection, context):
    for key, value in context.items():
        connection.execute(text('SELECT set_config(:key,:value,true)'),
                           {'key':'nexa.'+key,'value':str(value)})


@event.listens_for(Session, 'after_begin')
def transaction_context(session, transaction, connection):
    apply(connection, session.info.get('audit_context', {}))


def identify(db, user):
    context = db.info.setdefault('audit_context', {})
    context.update(actor_id=str(user.id), roles=json.dumps(sorted(r.code for r in user.roles)))
    apply(db.connection(), context)


def request_context(db, request):
    # The transport peer is authoritative; arbitrary forwarded headers are ignored.
    context={'request_id':getattr(request.state,'request_id','background'),
             'ip_address':request.client.host if request.client else 'unknown'}
    db.info['audit_context']=context
    apply(db.connection(), context)
