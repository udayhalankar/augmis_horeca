"""Terminate only this test's own worker processes, against the isolated _test DB."""
import json,os,subprocess,sys,uuid
from datetime import timedelta
import pytest
from sqlalchemy import select,func
from app.auctions import models as m,live,schemas as s
from app.db.models import User
from test_auction_live import concurrent_round
from test_sales import committed_sales_company

WORKER=r'''
import json,sys,os,uuid
from datetime import datetime
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.engine import make_url
import app.main
from app.db.models import User
from app.auctions import live,schemas as s
payload=json.load(sys.stdin)
assert make_url(os.environ['DATABASE_URL']).database.endswith('_test')
live.clock=lambda db:datetime.fromisoformat(payload['at'])
with Session(create_engine(os.environ['DATABASE_URL'])) as db:
 user=db.get(User,uuid.UUID(payload['actor']))
 if payload['mode']=='close':
  result=live.get_room(db,user,uuid.UUID(payload['participant']))
 else:
  if payload['mode']=='before_commit':db.commit=lambda:os._exit(0)
  result=live.submit(db,user,uuid.UUID(payload['participant']),s.BidInput(**payload['bid']),'outage-worker')
 if payload['mode']=='after_commit':os._exit(0)
 print(json.dumps(result))
'''


@pytest.mark.parametrize('interruption',['before_commit','after_commit'])
def test_worker_restart_recovers_bid_receipt_or_rolls_back_uncommitted_bid(engine,concurrent_round,monkeypatch,interruption):
    from sqlalchemy.orm import Session
    ids=concurrent_round;monkeypatch.setattr(live,'clock',lambda db:ids['opens'])
    with Session(engine) as db:state=live.get_room(db,db.get(User,ids['users'][0]),ids['participants'][0])
    body=s.BidInput(command_id=uuid.uuid4(),revision=1,sequence=state['sequence'],prices=[{'lot':0,'amount':'9900'}]).model_dump(mode='json')
    message={'mode':interruption,'actor':str(ids['users'][0]),'participant':str(ids['participants'][0]),'at':ids['opens'].isoformat(),'bid':body}
    environment=os.environ.copy();environment['DATABASE_URL']=engine.url.render_as_string(hide_password=False)
    def child(payload):
        result=subprocess.run([sys.executable,'-c',WORKER],input=json.dumps(payload),text=True,capture_output=True,env=environment,timeout=45)
        assert result.returncode==0,'Isolated auction recovery worker failed.'
        return json.loads(result.stdout) if result.stdout.strip() else None
    assert child(message) is None
    with Session(engine) as db:
        count=db.scalar(select(func.count()).select_from(m.Bid).where(m.Bid.auction_id==ids['auction']))
        assert count==(1 if interruption=='after_commit' else 0)
    # An independent restarted process retries the unchanged identity.
    recovered=child({**message,'mode':'retry'});assert recovered['accepted']
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(m.Bid).where(m.Bid.auction_id==ids['auction']))==1
        receipt=db.scalar(select(m.Attempt).where(m.Attempt.command_id==uuid.UUID(body['command_id'])));assert receipt.acknowledgement==recovered
    closed=child({**message,'mode':'close','at':(ids['opens']+timedelta(hours=3)).isoformat()});assert closed['phase']=='closed' and closed['outcome']=='insufficient_bids'
    replay=child({**message,'mode':'retry','at':(ids['opens']+timedelta(hours=3)).isoformat()});assert replay==recovered
    late=child({**message,'mode':'retry','at':(ids['opens']+timedelta(hours=3)).isoformat(),'bid':{**body,'command_id':str(uuid.uuid4())}});assert not late['accepted']
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(m.Event).where(m.Event.auction_id==ids['auction'],m.Event.action=='bidding_closed'))==1
