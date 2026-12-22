"""BIDNET: scoring an auction, contract versions and staged approval, supplier acceptance, disputes, chains and team."""
import uuid
from decimal import Decimal as D
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
import pytest
from app.bidnet import models as bm
from test_auction_awards import closed, commercial_room, review  # noqa: F401
from test_auction_live import room  # noqa: F401
from test_auction_participants import published  # noqa: F401
from test_auctions import auction_data  # noqa: F401
from test_sales import sales, cmd  # noqa: F401
from test_procurement import procurement  # noqa: F401
from test_wms import inventory  # noqa: F401

B = '/api/v1/bidnet'
S = '/api/v1/supplier/bidnet'
PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'


def call(client, data, method, path, actor='buyer', expected=200, **body):
    r = client.request(method, path, headers=data[actor], json=body if method != 'GET' else None)
    assert r.status_code == expected, r.text
    return r.json()


def scores(view, **weights):
    return {'weights': {'price': 50, 'technical': 25, 'commercial': 15, 'delivery': 10, **weights}, 'version': view['scorecard']['version'], 'command_id': str(uuid.uuid4())}


def test_bidnet_scoring_contract_approval_supplier_acceptance_and_disputes(client, closed, db):
    data, auction, parts, now, first, second = closed
    base = f"{B}/auctions/{auction['id']}/scorecard"

    # Scoring: price score from the lowest total; the cheaper second bid leads with equal other scores.
    view = call(client, data, 'GET', base)
    assert [r['bid_id'] for r in view['ranked']][0] == second['bid']['id'] and view['scorecard']['weights']['price'] == 50
    assert call(client, data, 'GET', base, 'vendor', 403)
    saved = call(client, data, 'PUT', base, **scores(view, price=40), selected_bid_id=first['bid']['id'])
    assert saved['scorecard']['version'] == 1
    call(client, data, 'PUT', base, expected=409, **scores(view))  # stale version
    call(client, data, 'POST', base + '/submit', expected=422, **scores(saved, price=40), selected_bid_id=first['bid']['id'])  # 90%
    call(client, data, 'POST', base + '/submit', expected=422, **scores(saved), selected_bid_id=first['bid']['id'])  # not top, no reason
    sent = call(client, data, 'POST', base + '/submit', **scores(saved), selected_bid_id=second['bid']['id'])
    award_id = sent['scorecard']['award_id']
    assert award_id and sent['awards'][0]['status'] == 'pending_approval'
    review(client, data, {'id': award_id})

    # Team and chain, set up by a manager (auctions.manage); a buyer may not.
    team = call(client, data, 'GET', f'{B}/team')
    ids = {u['name']: u['id'] for u in team['users']}
    accounts = data['accounts']
    call(client, data, 'POST', f'{B}/team/members', expected=403, user_id=str(accounts['buyer'].id), role='Procurement lead', lane='Procurement')
    for key, role, lane, limit in [('buyer', 'Procurement lead', 'Procurement', 0), ('manager', 'Category manager', 'Manager', 1000000),
                                   ('auction_approver', 'Finance approver', 'Finance', 100)]:
        team = call(client, data, 'POST', f'{B}/team/members', 'manager', user_id=str(accounts[key].id), role=role, lane=lane, approval_limit=limit)
    assert len(team['members']) == 3 and accounts['vendor'].full_name not in ids
    call(client, data, 'POST', f'{B}/team/members', 'manager', 409, user_id=str(accounts['buyer'].id), role='Procurement lead', lane='Procurement')
    call(client, data, 'POST', f'{B}/chains', 'manager', 422, name='Bad', steps=[{'name': 'X', 'lane': 'Nowhere'}])
    chain = call(client, data, 'POST', f'{B}/chains', 'manager', name='Awards above 1 rupee', match='all', priority=10,
                 steps=[{'name': 'Manager approval', 'lane': 'Manager', 'kind': 'approval'}, {'name': 'Finance approval', 'lane': 'Finance', 'kind': 'approval'}],
                 conditions=[{'field': 'amount', 'op': '>=', 'value': '1'}])
    assert call(client, data, 'POST', f'{B}/chains/test', amount='5000')['chain']['id'] == chain['id']
    assert call(client, data, 'POST', f'{B}/chains/test', amount='0.5')['chain']['name'] == 'Default chain'

    # Contract drafted from the approved award, starting from the winning bid.
    listing = call(client, data, 'GET', f'{B}/contracts')
    assert [a['award_id'] for a in listing['awards_ready']] == [award_id]
    ct = call(client, data, 'POST', f'{B}/contracts', award_id=award_id)
    assert ct['code'].startswith('CT-') and ct['status'] == 'draft' and D(ct['subtotal']) == D('7190.00') and ct['purchase_order_code']
    call(client, data, 'POST', f'{B}/contracts', expected=409, award_id=award_id)
    line = ct['versions'][0]['lines'][0]
    edit = {'terms': {**ct['versions'][0]['terms'], 'warranty': 'Replace damaged items within 7 days'}, 'lines': [{'source_line_id': line['source_line_id'], 'quantity': line['quantity'], 'unit_price': '580'}]}
    call(client, data, 'PUT', f"{B}/contracts/{ct['id']}", expected=422, version=ct['version'], **edit)  # value changed without a reason
    ct = call(client, data, 'PUT', f"{B}/contracts/{ct['id']}", version=ct['version'], change_reason='Supplier agreed a lower price in negotiation', **edit)
    assert len(ct['versions']) == 1 and D(ct['subtotal']) == D('7070.00') and ct['versions'][0]['terms']['warranty'].startswith('Replace')
    r = client.post(f"{B}/contracts/{ct['id']}/documents", headers=data['buyer'], files={'file': ('spec.pdf', PDF, 'application/pdf')})
    assert r.status_code == 200, r.text
    ct = r.json(); doc = ct['versions'][0]['documents'][0]
    assert client.get(f"{B}/contracts/{ct['id']}/documents/{doc['id']}", headers=data['buyer']).content == PDF

    # Staged approval: the drafter cannot approve, steps go in order, limits apply.
    ct = call(client, data, 'POST', f"{B}/contracts/{ct['id']}/submit", version=ct['version'])
    assert ct['status'] == 'pending_approval' and ct['chain_name'] == 'Awards above 1 rupee'
    manager_step, finance_step = ct['steps']
    assert (manager_step['state'], finance_step['state']) == ('current', 'waiting')
    call(client, data, 'POST', f"{B}/contracts/{ct['id']}/decision", expected=403, version=ct['version'], step_id=manager_step['id'], action='approve')
    call(client, data, 'POST', f"{B}/contracts/{ct['id']}/decision", 'auction_approver', 409, version=ct['version'], step_id=finance_step['id'], action='approve')
    ct = call(client, data, 'POST', f"{B}/contracts/{ct['id']}/decision", 'manager', version=ct['version'], step_id=manager_step['id'], action='approve', comment='OK to proceed')
    assert [s['state'] for s in ct['steps']] == ['approved', 'current']
    call(client, data, 'POST', f"{B}/contracts/{ct['id']}/decision", 'auction_approver', 403, version=ct['version'], step_id=finance_step['id'], action='approve')  # limit 100
    member = next(x for x in call(client, data, 'GET', f'{B}/team')['members'] if x['lane'] == 'Finance')
    call(client, data, 'PUT', f"{B}/team/members/{member['id']}", 'manager', version=member['version'], role=member['role'], lane='Finance', approval_limit=50000)
    call(client, data, 'POST', f"{B}/contracts/{ct['id']}/decision", 'auction_approver', 422, version=ct['version'], step_id=finance_step['id'], action='changes', comment='no')
    ct = call(client, data, 'POST', f"{B}/contracts/{ct['id']}/decision", 'auction_approver', version=ct['version'], step_id=finance_step['id'], action='changes', comment='Payment terms must be 45 days')
    assert ct['status'] == 'changes_requested'

    # Changes after a submission make a new version; the first one is kept as it was.
    edit['terms']['payment'] = '45 days'
    ct = call(client, data, 'PUT', f"{B}/contracts/{ct['id']}", version=ct['version'], label='Payment terms updated', change_reason='Supplier agreed a lower price in negotiation', **edit)
    assert [v['number'] for v in ct['versions']] == [1, 2] and ct['versions'][0]['terms']['payment'] != '45 days' and ct['status'] == 'draft'
    ct = call(client, data, 'POST', f"{B}/contracts/{ct['id']}/submit", version=ct['version'])
    current = [s for s in ct['steps'] if s['number'] == 2]
    ct = call(client, data, 'POST', f"{B}/contracts/{ct['id']}/decision", 'manager', version=ct['version'], step_id=current[0]['id'], action='approve')
    ct = call(client, data, 'POST', f"{B}/contracts/{ct['id']}/decision", 'auction_approver', version=ct['version'], step_id=current[1]['id'], action='approve')
    assert ct['status'] == 'approved'
    ct = call(client, data, 'POST', f"{B}/contracts/{ct['id']}/send", version=ct['version'], respond_in_days=3)
    assert ct['status'] == 'sent' and ct['respond_by']

    # Supplier acceptance: only the awarded supplier (vendor2) sees it; accepting needs the signed copy.
    call(client, data, 'GET', f"{S}/contracts/{ct['id']}", 'vendor', 404)
    home = call(client, data, 'GET', f'{S}/overview', 'vendor2')
    assert any(t['kind'] == 'contract' for t in home['tasks'])
    seen = call(client, data, 'GET', f"{S}/contracts/{ct['id']}", 'vendor2')
    assert seen['history'][-1]['text'].startswith('Opened') and seen['terms']['payment'] == '45 days'
    form = {'decision': 'accept', 'version': str(seen['version'])}
    r = client.post(f"{S}/contracts/{ct['id']}/respond", headers=data['vendor2'], data=form)
    assert r.status_code == 422, r.text
    r = client.post(f"{S}/contracts/{ct['id']}/respond", headers=data['vendor2'], data={**form, 'comments': 'Two lots'}, files={'file': ('signed.pdf', PDF, 'application/pdf')})
    assert r.status_code == 200 and r.json()['status'] == 'accepted', r.text
    assert client.get(f"{B}/contracts/{ct['id']}/documents/signed", headers=data['buyer']).content == PDF

    # Dispute raised by the supplier, internal notes stay internal, becomes a change request (version 3).
    case = call(client, data, 'POST', f'{S}/cases', 'vendor2', kind='dispute', subject='Short delivery', body='Balance will follow', contract_id=ct['id'])
    assert case['code'] == 'D-001' and case['waiting_on'] == 'buyer'
    case = call(client, data, 'POST', f"{B}/cases/{case['id']}/messages", version=case['version'], body='Check the GRN', internal=True)
    assert case['waiting_on'] == 'buyer'
    case = call(client, data, 'POST', f"{B}/cases/{case['id']}/messages", version=case['version'], body='Please confirm the date')
    assert case['waiting_on'] == 'supplier'
    mine = next(x for x in call(client, data, 'GET', f'{S}/cases', 'vendor2')['items'] if x['id'] == case['id'])
    assert [x['side'] for x in mine['messages']] == ['supplier', 'buyer']
    result = call(client, data, 'POST', f"{B}/cases/{case['id']}/change-request", version=case['version'], change='Deliver the balance by 30 Dec')
    assert result['case']['status'] == 'converted' and result['contract']['current'] == 3 and result['contract']['status'] == 'draft'

    # Clarification from one supplier: other invited suppliers see only the buyer's answer, without names.
    q = call(client, data, 'POST', f'{S}/cases', 'vendor', kind='clarification', subject='18/8 steel allowed?', body='May we quote 18/8?', auction_id=auction['id'])
    assert q['code'] == 'Q-001'
    assert all(x['id'] != q['id'] for x in call(client, data, 'GET', f'{S}/cases', 'vendor2')['items'])
    call(client, data, 'POST', f"{B}/cases/{q['id']}/messages", version=q['version'], body='Only 18/10 is accepted')
    other = next(x for x in call(client, data, 'GET', f'{S}/cases', 'vendor2')['items'] if x['id'] == q['id'])
    assert [x['side'] for x in other['messages']] == ['buyer'] and 'supplier' not in other

    # A team member whose role lacks a duty is stopped.
    me = next(x for x in call(client, data, 'GET', f'{B}/team')['members'] if x['lane'] == 'Procurement')
    call(client, data, 'PUT', f"{B}/team/members/{me['id']}", 'manager', version=me['version'], role='Finance approver', lane='Procurement')
    call(client, data, 'POST', f"{B}/cases/{q['id']}/close", expected=403, version=q['version'] + 1)

    overview = call(client, data, 'GET', f'{B}/overview')
    assert overview['auctions'][0]['code'] == auction['code']

    # Records are kept: deleting is refused by the database.
    with pytest.raises(DBAPIError):
        db.execute(text('DELETE FROM bidnet_contracts')); db.flush()
    db.rollback()
    assert db.scalar(select(bm.Contract.status).where(bm.Contract.id == ct['id'])) == 'draft'
