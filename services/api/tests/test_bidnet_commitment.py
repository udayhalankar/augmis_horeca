"""Phase 1 sourcing rules: three rule levels, the winner not signing, award to the next bidder, withdrawals, deviations, deposits."""
import uuid
from datetime import timedelta
from sqlalchemy import select
from app.auctions import models as am
from app.bidnet import commitment as cm, models as bm, rules as rl
from app.db.models import utcnow
from app.procurement import models as pm
from test_auction_awards import closed, commercial_room, recommend, review  # noqa: F401
from test_auction_live import room  # noqa: F401
from test_auction_participants import published  # noqa: F401
from test_auctions import auction_data  # noqa: F401
from test_sales import sales, cmd  # noqa: F401
from test_procurement import procurement, action  # noqa: F401
from test_wms import inventory  # noqa: F401
from test_bidnet import B, call

import pytest
from fastapi import HTTPException


def awarded_contract(client, data, auction, bid_id, db):
    award = recommend(client, data, client.get('/api/v1/auctions/' + auction['id'], headers=data['buyer']).json(), bid_id)
    review(client, data, award)
    row = db.scalar(select(bm.Contract).where(bm.Contract.award_id == uuid.UUID(award['id'])))
    assert row and row.status == 'draft'  # drafted automatically on award approval
    return award, row


def test_rule_levels_locks_ranges_and_deposits(client, closed, db):
    data, auction, *_ = closed
    view = call(client, data, 'GET', f'{B}/rules')
    assert view['effective']['bid_validity_days'] == 30 and view['sources']['bid_validity_days'] == 'company'
    assert {r['key'] for r in view['catalog']} >= {'bid_validity_days', 'deposit_mode', 'respond_days', 'next_bidder', 'deviation_penalty'}
    call(client, data, 'PUT', f'{B}/rules/company', expected=403, rules={}, version=view['company_version'])
    call(client, data, 'PUT', f'{B}/rules/company', 'manager', 422, rules={'bid_validity_days': {'value': 500}}, version=view['company_version'])
    call(client, data, 'PUT', f'{B}/rules/company', 'manager', 422, rules={'respond_days': {'value': 5, 'min': 6, 'max': 4}}, version=view['company_version'])
    view = call(client, data, 'PUT', f'{B}/rules/company', 'manager', version=view['company_version'],
                rules={'bid_validity_days': {'value': 45, 'min': 15, 'max': 60}, 'respond_days': {'value': 3, 'locked': True}})
    assert view['effective']['bid_validity_days'] == 45 and view['company']['respond_days']['locked']
    # Buyer defaults override the company unless the company locked the rule.
    r = call(client, data, 'PUT', f'{B}/rules/buyer', expected=422, version=view['buyer_version'], values={'bid_validity_days': 20, 'respond_days': 9})
    assert r['error']['code'] == 'bidnet_rule_locked'
    view = call(client, data, 'PUT', f'{B}/rules/buyer', version=view['buyer_version'], values={'bid_validity_days': 20})
    assert view['effective']['bid_validity_days'] == 20 and view['sources']['bid_validity_days'] == 'buyer'
    assert view['effective']['respond_days'] == 3 and view['sources']['respond_days'] == 'company'
    call(client, data, 'PUT', f'{B}/rules/buyer', expected=422, version=view['buyer_version'], values={'bid_validity_days': 90})  # above the company maximum
    # Auction values override the buyer; locked values and company-only rules cannot be set per auction.
    company = data['accounts']['owner'].company_id
    values, sources = rl.resolve(db, company, company, {'bid_validity_days': 25})
    assert values['bid_validity_days'] == 25 and sources['bid_validity_days'] == 'auction'
    for overrides, code in [({'respond_days': 5}, 'bidnet_rule_locked'), ({'deviation_months': 6}, 'bidnet_rule_level'), ({'bid_validity_days': 5}, 'bidnet_rule_range')]:
        with pytest.raises(HTTPException) as err: rl.resolve(db, company, company, overrides)
        assert err.value.detail['code'] == code or code == 'bidnet_rule_range'
    # Deposits (recorded only): off by default; a percent of the starting value when required above a threshold.
    base = rl.resolve(db, company, company)[0]
    assert rl.deposit_due(base, 10000) is None
    assert rl.deposit_due({**base, 'deposit_mode': 'required', 'deposit_above': '5000', 'deposit_basis': 'percent', 'deposit_value': '2'}, 10000) == {'required': True, 'amount': '200.00'}
    assert rl.deposit_due({**base, 'deposit_mode': 'required', 'deposit_above': '50000', 'deposit_basis': 'percent', 'deposit_value': '2'}, 10000) is None
    assert rl.deposit_due({**base, 'deposit_mode': 'optional', 'deposit_basis': 'fixed', 'deposit_value': '500'}, 10)['required'] is False
    assert call(client, data, 'GET', f"{B}/auctions/{auction['id']}/deposits")['terms'] is None
    r = call(client, data, 'POST', f"{B}/auctions/{auction['id']}/deposits", expected=409, supplier_id=str(data['supplier_id']), amount='100', reference='UTR123', received_on=data['today'])
    assert r['error']['code'] == 'bidnet_deposit_off'
    # The auction froze the rules it was published with.
    item = db.get(am.Auction, uuid.UUID(auction['id']))
    assert item.config['rules']['values']['bid_validity_days'] == 30 and 'binding' in item.config['bid_commitment'].lower()


def test_winner_misses_deadline_then_next_bidder_is_awarded_with_fresh_approval(client, closed, db):
    data, auction, parts, now, first, second = closed
    award, row = awarded_contract(client, data, auction, second['bid']['id'], db)
    po_id = row.purchase_order_id
    assert po_id and db.get(pm.Document, po_id).status == 'draft'
    # Stand in for an approved contract sent to the supplier four days ago, due in six (approval and sending are covered elsewhere).
    sent = utcnow() - timedelta(days=4)
    row.status, row.respond_by = 'sent', sent + timedelta(days=6)
    row.response = {**row.response, 'sent_at': sent.isoformat()}
    db.commit()
    cm.sweep_company(db, row.company_id); db.commit(); db.refresh(row)
    assert row.response['reminders'] == ['half'] and row.status == 'sent'  # halfway reminder only
    cm.sweep_company(db, row.company_id); db.commit(); db.refresh(row)
    assert row.response['reminders'] == ['half']  # not repeated
    cm.sweep_company(db, row.company_id, now=row.respond_by - timedelta(hours=2)); db.commit(); db.refresh(row)
    assert row.response['reminders'] == ['day', 'half']
    cm.sweep_company(db, row.company_id, now=row.respond_by + timedelta(minutes=1)); db.commit(); db.refresh(row)

    # Deadline passed: not accepted, PO cancelled and kept, award withdrawn, a deviation recorded, the auction back to closed.
    assert row.status == 'not_accepted' and row.response['not_accepted']['kind'] == 'missed_deadline'
    po = db.get(pm.Document, po_id); db.refresh(po)
    assert po.status == 'cancelled' and po.data['cancelled_by_contract'] == str(row.id)
    assert db.get(am.Award, uuid.UUID(award['id'])).status == 'withdrawn'
    assert db.get(am.Auction, uuid.UUID(auction['id'])).status == 'closed'
    devs = call(client, data, 'GET', f"{B}/suppliers/{data['supplier2_id']}/deviations")
    assert devs['count'] == 1 and devs['items'][0]['kind'] == 'missed_deadline'

    ct = call(client, data, 'GET', f'{B}/contracts/{row.id}')
    assert ct['status'] == 'not_accepted' and ct['can_next_step'] and not ct['can_withdraw']
    cands = ct['next_candidates']
    assert [c['supplier_id'] for c in cands] == [str(data['supplier_id'])] and cands[0]['rank'] == 2  # the winner is excluded
    path = f'{B}/contracts/{row.id}'
    call(client, data, 'POST', f'{path}/next-bidder', expected=422, version=ct['version'], supplier_id=str(data['supplier_id']), justification='short')
    call(client, data, 'POST', f'{path}/next-bidder', expected=422, version=ct['version'], supplier_id=str(data['supplier2_id']), justification='Rank two holds its price')
    ct = call(client, data, 'POST', f'{path}/next-bidder', version=ct['version'], supplier_id=str(data['supplier_id']), justification='Rank two holds its own bid price')
    assert ct['response']['next_step']['kind'] == 'next_bidder' and not ct['can_next_step'] and not ct['next_candidates']
    call(client, data, 'POST', f'{path}/new-event', expected=409, version=ct['version'], justification='Run again with a wider supplier list')
    nxt = db.get(am.Award, uuid.UUID(ct['response']['next_step']['award_id']))
    assert nxt.status == 'pending_approval' and str(nxt.bid_id) == first['bid']['id'] and 'Re-award' in nxt.justification
    review(client, data, {'id': str(nxt.id)})
    new = db.scalar(select(bm.Contract).where(bm.Contract.award_id == nxt.id))
    assert new and new.status == 'draft' and new.purchase_order_id and new.purchase_order_id != po_id
    new_po = db.get(pm.Document, new.purchase_order_id)
    r = client.post(f'/api/v1/srm/documents/{new_po.id}/submit', headers=data['buyer'], json=cmd(version=new_po.version))
    assert r.status_code == 409 and r.json()['error']['code'] == 'po_contract_unsigned'

    # Deviations stay on record; they cost score points only when the company turns the penalty on.
    board = call(client, data, 'GET', f"{B}/auctions/{auction['id']}/scorecard")
    late = next(o for o in board['ranked'] if o['supplier_id'] == str(data['supplier2_id']))
    assert late['deviations']['count'] == 1 and late['deviation_penalty'] == 0


def test_withdraw_new_event_manual_deviations_and_procurement_cancel(client, closed, db):
    data, auction, parts, now, first, second = closed
    award, row = awarded_contract(client, data, auction, second['bid']['id'], db)
    path = f'{B}/contracts/{row.id}'
    ct = call(client, data, 'GET', path)
    assert ct['can_withdraw'] and ct['versions'][0]['terms']['bid_valid_until'] and 'binding' in ct['versions'][0]['terms']['bid_commitment'].lower()
    call(client, data, 'POST', f'{path}/withdraw', expected=422, version=ct['version'], reason='no')
    call(client, data, 'POST', f'{path}/withdraw', 'vendor2', 403, version=ct['version'], reason='Supplier wants out of the deal')
    ct = call(client, data, 'POST', f'{path}/withdraw', version=ct['version'], reason='Supplier wrote to withdraw after the award')
    assert ct['status'] == 'cancelled' and db.get(pm.Document, row.purchase_order_id).status == 'cancelled'
    assert db.get(am.Award, uuid.UUID(award['id'])).status == 'withdrawn'
    call(client, data, 'POST', f'{path}/withdraw', expected=409, version=ct['version'], reason='Supplier wrote to withdraw after the award')
    # A withdrawn award lets the buyer revise the auction (a new event).
    item = client.get('/api/v1/auctions/' + auction['id'], headers=data['buyer']).json()
    assert item['status'] == 'closed' and 'revise' in item['actions']

    # Manual deviation (e.g. withdrawal after award) and its withdrawal by a manager.
    sup = data['supplier2_id']
    call(client, data, 'POST', f'{B}/suppliers/{sup}/deviations', expected=422, kind='withdrawn_after_award', note='short')
    dev = call(client, data, 'POST', f'{B}/suppliers/{sup}/deviations', kind='withdrawn_after_award', note='Wrote to withdraw two days after the award')
    assert dev['status'] == 'active' and dev['recorded_by']
    call(client, data, 'POST', f"{B}/deviations/{dev['id']}/withdraw", expected=403, version=dev['version'], reason='Recorded against the wrong supplier')
    dev = call(client, data, 'POST', f"{B}/deviations/{dev['id']}/withdraw", 'manager', version=dev['version'], reason='Recorded against the wrong supplier')
    assert dev['status'] == 'withdrawn'
    assert call(client, data, 'GET', f'{B}/suppliers/{sup}/deviations')['count'] == 0

    # The penalty, when on, is taken off the score per deviation.
    view = call(client, data, 'GET', f'{B}/rules')
    call(client, data, 'PUT', f'{B}/rules/company', 'manager', version=view['company_version'], rules={'deviation_penalty': {'value': 5}})
    call(client, data, 'POST', f'{B}/suppliers/{sup}/deviations', kind='other', note='Delivered short on a previous order')
    # The closed auction froze a penalty of 0; a new auction would take 5. Check the arithmetic with the live rules.
    from app.bidnet import service as bs
    item = db.get(am.Auction, uuid.UUID(auction['id']))
    frozen = rl.for_auction
    try:
        rl.for_auction = lambda d, i: {**frozen(d, i), 'deviation_penalty': 5}
        late = next(o for o in bs.scorecard(db, item, data['accounts']['buyer'])['ranked'] if o['supplier_id'] == str(sup))
    finally:
        rl.for_auction = frozen
    assert late['deviation_penalty'] == 5 and late['penalty'] == late['compliance_penalty'] + 5

    # Cancelling an auction PO in Procurement ends its contract and award too.
    current = client.get('/api/v1/auctions/' + auction['id'], headers=data['buyer']).json()
    award2, row2 = awarded_contract(client, data, current, first['bid']['id'], db)
    po = db.get(pm.Document, row2.purchase_order_id)
    r = client.post(f'/api/v1/srm/documents/{po.id}/cancel', headers=data['buyer'], json=cmd(version=po.version, note='Requirement dropped by the outlet'))
    assert r.status_code == 200, r.text
    db.refresh(row2)
    assert row2.status == 'cancelled' and db.get(am.Award, uuid.UUID(award2['id'])).status == 'withdrawn'
