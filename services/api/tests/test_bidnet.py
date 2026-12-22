"""BIDNET: scoring an auction with the compliance gate, contract versions (awarded and extra items) and staged
approval with stage rules, supplier e-signature by one-time code, disputes, chains, team and the supplier dashboard."""
import uuid
from decimal import Decimal as D
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
import pytest
from app.auctions import models as am
from app.bidnet import models as bm
from app.masters import models as master
from app.procurement import models as pm
from test_auction_awards import closed, commercial_room, review  # noqa: F401
from test_auction_live import room  # noqa: F401
from test_auction_participants import published  # noqa: F401
from test_auctions import auction_data  # noqa: F401
from test_sales import sales, cmd  # noqa: F401
from test_procurement import procurement, action  # noqa: F401
from test_wms import inventory  # noqa: F401

B = '/api/v1/bidnet'
S = '/api/v1/supplier/bidnet'
PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'


def call(client, data, method, path, actor='buyer', expected=200, **body):
    r = client.request(method, path, headers=data[actor], json=body if method != 'GET' else None)
    assert r.status_code == expected, r.text
    return r.json()


def form(client, data, path, actor='buyer', expected=200, files=None, **fields):
    r = client.post(path, headers=data[actor], data={k: str(v).lower() if isinstance(v, bool) else str(v) for k, v in fields.items()}, files=files)
    assert r.status_code == expected, r.text
    return r.json()


def scores(view, **weights):
    return {'weights': {'price': 50, 'technical': 25, 'commercial': 15, 'delivery': 10, **weights}, 'version': view['scorecard']['version'], 'command_id': str(uuid.uuid4())}


def test_bidnet_scoring_contract_approval_supplier_acceptance_and_disputes(client, closed, db, monkeypatch):
    data, auction, parts, now, first, second = closed
    base = f"{B}/auctions/{auction['id']}/scorecard"
    accounts = data['accounts']

    # Scoring: price score from the lowest total; the cheaper second bid leads with equal other scores. Suppliers
    # without onboarding documents or certificates fail the default compliance checks and lose 30 points each.
    view = call(client, data, 'GET', base)
    top = view['ranked'][0]
    assert top['bid_id'] == second['bid']['id'] and view['scorecard']['weights']['price'] == 50
    assert not top['compliant'] and top['penalty'] == 30 and top['score'] == round(max(0, top['base_score'] - 30), 2)
    assert {c['key'] for c in top['compliance']['checks']} >= {'gst', 'pan', 'certificate', 'terms'}
    assert next(c for c in top['compliance']['checks'] if c['key'] == 'terms')['ok']
    assert view['compliance_policy']['mode'] == 'penalty' and not view['compliance_policy']['frozen']
    assert call(client, data, 'GET', base, 'vendor', 403)
    policy = call(client, data, 'GET', f'{B}/settings')
    assert policy['penalty'] == 30 and 'certificate' in policy['checks']
    call(client, data, 'PUT', f'{B}/settings', expected=403, checks=['terms'], mode='penalty', penalty=30, version=policy['version'])
    call(client, data, 'PUT', f'{B}/settings', 'manager', 422, checks=['nothing'], mode='penalty', penalty=30, version=policy['version'])
    assert policy['contract'] == {'quantity_tolerance': 10, 'extras_cap': 20} and not policy['relaxed']

    # Suppliers upload compliance documents from BIDNET; they count only once a buyer verifies them.
    up = form(client, data, f'{S}/compliance', 'vendor2', kind='gst', title='GST certificate', expires_on='2099-12-31', auction_id=auction['id'],
              files={'file': ('gst.pdf', PDF, 'application/pdf')})
    assert up['status'] == 'pending'
    form(client, data, f'{S}/compliance', 'vendor2', 422, kind='gst', expires_on='2001-01-01', files={'file': ('gst.pdf', PDF, 'application/pdf')})  # expired
    mine = call(client, data, 'GET', f'{S}/compliance', 'vendor2')
    assert [d['id'] for d in mine['items']] == [up['id']] and 'gst' in mine['required']
    assert client.get(f"{S}/compliance/{up['id']}/file", headers=data['vendor'],).status_code == 404  # another supplier
    pending = call(client, data, 'GET', f'{B}/compliance/documents')
    assert [d['id'] for d in pending['items']] == [up['id']]
    gst = lambda: next(c for c in next(o for o in call(client, data, 'GET', base)['ranked'] if o['bid_id'] == second['bid']['id'])['compliance']['checks'] if c['key'] == 'gst')
    assert not gst()['ok'] and 'awaiting verification' in gst()['detail']
    call(client, data, 'POST', f"{B}/compliance/documents/{up['id']}/review", 'manager', 422, version=up['version'], decision='reject', note='no')
    reviewed = call(client, data, 'POST', f"{B}/compliance/documents/{up['id']}/review", 'manager', version=up['version'], decision='verify')
    assert reviewed['status'] == 'verified' and gst()['ok']
    assert client.get(f"{B}/compliance/documents/{up['id']}/file", headers=data['buyer']).content == PDF

    # "Relax for testing": only the terms check, no penalty; Restore brings the saved policy back.
    call(client, data, 'POST', f'{B}/settings/relax', expected=403, version=policy['version'])
    relaxed = call(client, data, 'POST', f'{B}/settings/relax', 'manager', version=policy['version'])
    assert relaxed['relaxed'] and relaxed['checks'] == ['terms'] and relaxed['penalty'] == 0 and relaxed['can_restore']
    call(client, data, 'POST', f'{B}/settings/relax', 'manager', 409, version=relaxed['version'])
    policy = call(client, data, 'POST', f'{B}/settings/restore', 'manager', version=relaxed['version'])
    assert not policy['relaxed'] and policy['penalty'] == 30 and 'certificate' in policy['checks']

    saved = call(client, data, 'PUT', base, **scores(view, price=40), selected_bid_id=first['bid']['id'])
    assert saved['scorecard']['version'] == 1
    call(client, data, 'PUT', base, expected=409, **scores(view))  # stale version
    call(client, data, 'POST', base + '/submit', expected=422, **scores(saved, price=40), selected_bid_id=first['bid']['id'])  # 90%
    call(client, data, 'POST', base + '/submit', expected=422, **scores(saved), selected_bid_id=first['bid']['id'])  # not top, no reason
    r = call(client, data, 'POST', base + '/submit', expected=422, **scores(saved), selected_bid_id=second['bid']['id'])
    assert r['error']['code'] == 'bidnet_comment' and 'compliance' in r['error']['message']  # non-compliant needs a reason
    policy = call(client, data, 'PUT', f'{B}/settings', 'manager', checks=['pan', 'terms'], mode='exclude', penalty=30, version=policy['version'])
    r = call(client, data, 'POST', base + '/submit', expected=422, **scores(saved), selected_bid_id=second['bid']['id'], comment='Best price by far')
    assert r['error']['code'] == 'bidnet_not_compliant'  # exclusion policy: cannot be awarded at all
    excluded = call(client, data, 'GET', base)
    assert all(x['excluded'] for x in excluded['ranked'])
    policy = call(client, data, 'PUT', f'{B}/settings', 'manager', checks=['terms'], mode='penalty', penalty=30, version=policy['version'])
    sent = call(client, data, 'POST', base + '/submit', **scores(saved), selected_bid_id=second['bid']['id'])
    award_id = sent['scorecard']['award_id']
    assert award_id and sent['awards'][0]['status'] == 'pending_approval'
    assert sent['compliance_policy']['frozen'] and sent['compliance_policy']['checks'] == ['terms'] and sent['ranked'][0]['compliant']
    call(client, data, 'PUT', f'{B}/settings', 'manager', checks=['gst'], mode='exclude', penalty=30, version=policy['version'])
    assert call(client, data, 'GET', base)['ranked'][0]['compliant']  # the checklist frozen at submit does not change afterwards
    review(client, data, {'id': award_id})

    # Team and chain, set up by a manager (auctions.manage); a buyer may not.
    team = call(client, data, 'GET', f'{B}/team')
    ids = {u['name']: u['id'] for u in team['users']}
    assert 'Custom' in team['lanes']
    call(client, data, 'POST', f'{B}/team/members', expected=403, user_id=str(accounts['buyer'].id), role='Procurement lead', lane='Procurement')
    for key, role, lane, limit in [('buyer', 'Procurement lead', 'Procurement', 0), ('manager', 'Category manager', 'Manager', 1000000),
                                   ('auction_approver', 'Finance approver', 'Finance', 100)]:
        team = call(client, data, 'POST', f'{B}/team/members', 'manager', user_id=str(accounts[key].id), role=role, lane=lane, approval_limit=limit)
    assert len(team['members']) == 3 and accounts['vendor'].full_name not in ids
    call(client, data, 'POST', f'{B}/team/members', 'manager', 409, user_id=str(accounts['buyer'].id), role='Procurement lead', lane='Procurement')
    call(client, data, 'POST', f'{B}/chains', 'manager', 422, name='Bad', steps=[{'name': 'X', 'lane': 'Nowhere'}])
    call(client, data, 'POST', f'{B}/chains', 'manager', 422, name='Bad', steps=[{'name': 'Anyone', 'lane': 'Custom'}])  # custom needs a person
    call(client, data, 'POST', f'{B}/chains', 'manager', 422, name='Bad', steps=[{'name': 'A', 'lane': 'Manager', 'parallel': True, 'rule': 'min', 'min_approvals': 3},
                                                                                 {'name': 'B', 'lane': 'Finance', 'parallel': True}])  # 3 of 2
    call(client, data, 'POST', f'{B}/chains', 'manager', 422, name='Bad', steps=[{'name': 'A', 'lane': 'Manager', 'parallel': True, 'rule': 'min', 'min_approvals': 1, 'mandatory': True},
                                                                                 {'name': 'B', 'lane': 'Finance', 'parallel': True, 'mandatory': True}])  # 2 mandatory, min 1
    call(client, data, 'POST', f'{B}/chains', 'manager', 422, name='Bad', steps=[{'name': 'A', 'lane': 'Finance', 'assignee_id': str(accounts['manager'].id)}])  # wrong lane
    chain = call(client, data, 'POST', f'{B}/chains', 'manager', name='Awards above 1 rupee', match='all', priority=10,
                 steps=[{'name': 'Manager approval', 'lane': 'Manager', 'kind': 'approval'}, {'name': 'Finance approval', 'lane': 'Finance', 'kind': 'approval'}],
                 conditions=[{'field': 'amount', 'op': '>=', 'value': '1'}])
    assert call(client, data, 'POST', f'{B}/chains/test', amount='5000')['chain']['id'] == chain['id']
    assert call(client, data, 'POST', f'{B}/chains/test', amount='0.5')['chain']['name'] == 'Default chain'

    # Contract drafted from the approved award, starting from the winning bid, with both parties' tax details.
    # The contract was drafted automatically when the award was approved (drafter: the person who recommended it).
    listing = call(client, data, 'GET', f'{B}/contracts')
    assert not listing['awards_ready'] and len(listing['items']) == 1
    ct = call(client, data, 'GET', f"{B}/contracts/{listing['items'][0]['id']}")
    assert ct['code'].startswith('CT-') and ct['status'] == 'draft' and D(ct['subtotal']) == D('7190.00') and ct['purchase_order_code']
    terms = ct['versions'][0]['terms']
    assert terms['doc_type'] == 'contract' and terms['parties']['supplier']['name'] and terms['parties']['buyer']['name']
    call(client, data, 'POST', f'{B}/contracts', expected=409, award_id=award_id)
    line = ct['versions'][0]['lines'][0]
    assert terms['delivery_terms'] == 'FOR destination' and terms['commercial_terms'] and terms['effective_on'] == ''  # from the auction, locked
    awarded = lambda qty, **x: {'source_line_id': line['source_line_id'], 'quantity': qty, **x}
    path = f"{B}/contracts/{ct['id']}"
    # Prices stay exactly as bid; quantities may move within ±10% of the bid quantity (12 → 10.8 to 13.2).
    r = call(client, data, 'PUT', path, expected=422, version=ct['version'], change_reason='Supplier agreed a lower price', lines=[awarded('12', unit_price='580')])
    assert r['error']['code'] == 'bidnet_contract_price'
    r = call(client, data, 'PUT', path, expected=422, version=ct['version'], change_reason='Banquet needs more plates', lines=[awarded('14')])
    assert r['error']['code'] == 'bidnet_contract_quantity' and '10.8 to 13.2' in r['error']['message']
    call(client, data, 'PUT', path, expected=422, version=ct['version'], lines=[awarded('13')])  # quantity changed without a reason
    call(client, data, 'PUT', path, expected=422, version=ct['version'], change_reason='Removing the awarded item', lines=[])  # awarded items cannot be removed
    ct = call(client, data, 'PUT', path, version=ct['version'], change_reason='One more plate for the banquet', lines=[awarded('13', unit_price=line['unit_price'])])
    assert len(ct['versions']) == 1 and D(ct['subtotal']) == D('7780.00')  # 13 × 590 + 110 charges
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

    # Changes after a submission make a new version; the first one is kept as it was. Extra items come from the item
    # master only and count once the supplier quotes them and the buyer accepts the quote, within the cap.
    company = accounts['owner'].company_id
    ea = db.scalar(select(master.Uom).where(master.Uom.company_id == company, master.Uom.code == 'EA'))
    crate = master.Product(company_id=company, code='BN-CRATE', name='Delivery crate', uom_id=ea.id, purchase_uom_id=ea.id, sales_uom_id=ea.id, gst_rate=18)
    db.add(crate); db.commit()
    r = call(client, data, 'PUT', path, expected=422, version=ct['version'], change_reason='Crates needed for delivery', lines=[awarded('13'), {'quantity': '2'}])
    assert r['error']['code'] == 'bidnet_contract_extra_master'
    extra = {'product_id': str(crate.id), 'quantity': '2', 'target_price': '90', 'description': 'Returnable plastic crates'}
    call(client, data, 'PUT', path, expected=422, version=ct['version'], lines=[awarded('13'), extra])  # extras need a reason
    ct = call(client, data, 'PUT', path, version=ct['version'], label='Crates added', change_reason='Crates needed for delivery', lines=[awarded('13'), extra])
    v2 = ct['versions'][1]
    assert [v['number'] for v in ct['versions']] == [1, 2] and ct['status'] == 'draft'
    assert v2['extra_items'] == 1 and v2['extras_pending'] == 1 and D(ct['subtotal']) == D('7780.00')  # not counted before the supplier agrees
    r = call(client, data, 'POST', f'{path}/submit', expected=409, version=ct['version'])
    assert r['error']['code'] == 'bidnet_extras_unagreed'
    ct = call(client, data, 'POST', f'{path}/quotes/request', version=ct['version'], respond_in_days=2)
    assert ct['status'] == 'extras_quote'
    call(client, data, 'PUT', path, expected=409, version=ct['version'], change_reason='Crates needed for delivery', lines=[awarded('13'), extra])
    call(client, data, 'GET', f"{S}/contracts/{ct['id']}", 'vendor', 404)
    seen = call(client, data, 'GET', f"{S}/contracts/{ct['id']}", 'vendor2')
    asked = next(x for x in seen['lines'] if x.get('extra'))
    assert seen['status'] == 'extras_quote' and asked['target_price'] == '90' and asked['quote_state'] == 'requested'
    assert any(t['text'].startswith('Quote extra items') for t in call(client, data, 'GET', f'{S}/overview', 'vendor2')['tasks'])
    call(client, data, 'POST', f"{S}/contracts/{ct['id']}/quote", 'vendor2', 422, version=seen['version'], lines=[])
    call(client, data, 'POST', f"{S}/contracts/{ct['id']}/quote", 'vendor2', 422, version=seen['version'], lines=[{'line_id': asked['line_id'], 'decision': 'quote'}])
    seen = call(client, data, 'POST', f"{S}/contracts/{ct['id']}/quote", 'vendor2', version=seen['version'],
                lines=[{'line_id': asked['line_id'], 'decision': 'quote', 'unit_price': '95', 'note': 'Returnable within 30 days'}])
    assert seen['status'] == 'extras_quoted'
    ct = call(client, data, 'GET', path)
    policy = call(client, data, 'GET', f'{B}/settings')
    policy = call(client, data, 'PUT', f'{B}/settings', 'manager', checks=policy['checks'], mode=policy['mode'], penalty=policy['penalty'], extras_cap=2, version=policy['version'])
    assert call(client, data, 'GET', f'{B}/rules')['company']['extras_cap']['value'] == 2
    # The auction keeps the rules frozen when it was published; a later company change does not reach it.
    from app.bidnet import rules as rl
    live_rules = rl.for_auction
    assert live_rules(db, db.get(am.Auction, uuid.UUID(ct['auction_id'])))['extras_cap'] == 20
    def frozen_cap(value):  # the frozen snapshot is write-protected in the database, so stand in for it
        monkeypatch.setattr(rl, 'for_auction', lambda d, item: {**live_rules(d, item), 'extras_cap': value})
    frozen_cap(2)
    r = call(client, data, 'POST', f'{path}/quotes/decide', expected=422, version=ct['version'], lines=[{'line_id': asked['line_id'], 'action': 'accept'}])
    assert r['error']['code'] == 'bidnet_extras_cap'  # 190 is above 2% of 7,080
    call(client, data, 'PUT', f'{B}/settings', 'manager', checks=policy['checks'], mode=policy['mode'], penalty=policy['penalty'], extras_cap=20, version=policy['version'])
    frozen_cap(20)
    ct = call(client, data, 'POST', f'{path}/quotes/decide', version=ct['version'], lines=[{'line_id': asked['line_id'], 'action': 'accept'}])
    v2 = ct['versions'][1]
    assert ct['status'] == 'draft' and v2['extras_pending'] == 0 and D(v2['extra_value']) == D('190.00') and D(ct['subtotal']) == D('7970.00')

    # Stage rules: a named approver (Custom lane) in parallel with Finance, at least 1 of 2 must approve.
    chain = call(client, data, 'PUT', f"{B}/chains/{chain['id']}", 'manager', version=chain['version'], name='Awards above 1 rupee', match='all', priority=10,
                 conditions=[{'field': 'amount', 'op': '>=', 'value': '1'}],
                 steps=[{'name': 'Named manager', 'lane': 'Custom', 'kind': 'approval', 'parallel': True, 'assignee_id': str(accounts['manager'].id), 'rule': 'min', 'min_approvals': 1},
                        {'name': 'Finance approval', 'lane': 'Finance', 'kind': 'approval', 'parallel': True}])
    assert chain['steps'][1]['rule'] == 'min' and chain['steps'][1]['min_approvals'] == 1
    ct = call(client, data, 'POST', f"{B}/contracts/{ct['id']}/submit", version=ct['version'])
    current = [s for s in ct['steps'] if s['number'] == 2]
    assert [s['state'] for s in current] == ['current', 'current'] and current[0]['assignee'] == accounts['manager'].full_name
    call(client, data, 'POST', f"{B}/contracts/{ct['id']}/decision", 'auction_approver', 403, version=ct['version'], step_id=current[0]['id'], action='approve')  # named step
    ct = call(client, data, 'POST', f"{B}/contracts/{ct['id']}/decision", 'manager', version=ct['version'], step_id=current[0]['id'], action='approve')
    assert ct['status'] == 'approved' and [s['state'] for s in ct['steps'] if s['number'] == 2] == ['approved', 'skipped']
    ct = call(client, data, 'POST', f"{B}/contracts/{ct['id']}/send", version=ct['version'], respond_in_days=3)
    assert ct['status'] == 'sent' and ct['respond_by']
    po_id = db.scalar(select(bm.Contract.purchase_order_id).where(bm.Contract.id == ct['id']))
    po_path = f'/api/v1/srm/documents/pos/{po_id}'
    if client.get(po_path, headers=data['buyer']).status_code == 404: po_path = f'/api/v1/srm/documents/purchase-orders/{po_id}'
    po = client.get(po_path, headers=data['buyer']).json()
    r = client.post(f'/api/v1/srm/documents/{po_id}/submit', headers=data['buyer'], json={'command_id': str(uuid.uuid4()), 'version': po['version']})
    assert r.status_code == 409 and r.json()['error']['code'] == 'po_contract_unsigned'  # released only after signature

    # Supplier e-signature: only the awarded supplier (vendor2) sees it; accepting needs the authorised-signatory
    # declaration, name, title and a one-time code. The signature records the fingerprint of the version signed.
    call(client, data, 'GET', f"{S}/contracts/{ct['id']}", 'vendor', 404)
    home = call(client, data, 'GET', f'{S}/overview', 'vendor2')
    assert any(t['kind'] == 'contract' for t in home['tasks'])
    assert home['stats']['won'] == 1 and home['stats']['win_rate'] == 100
    seen = call(client, data, 'GET', f"{S}/contracts/{ct['id']}", 'vendor2')
    assert seen['history'][-1]['text'].startswith('Opened') and D(seen['extra_value']) == D('190.00')
    sign = {'decision': 'accept', 'version': seen['version'], 'signer_name': 'Vendor Two', 'signer_title': 'Director', 'authorised': True}
    r = form(client, data, f"{S}/contracts/{ct['id']}/respond", 'vendor2', 422, **sign, code='123456')
    assert r['error']['code'] == 'bidnet_sign_code_expired'  # no code asked for yet
    issued = form(client, data, f"{S}/contracts/{ct['id']}/sign-code", 'vendor2')
    code = issued['dev_code']
    assert len(code) == 6 and issued['sent_to'].endswith(accounts['vendor2'].email.split('@')[1])
    form(client, data, f"{S}/contracts/{ct['id']}/sign-code", 'vendor2', 429)  # a minute between codes
    db.execute(text("UPDATE bidnet_sign_codes SET created_at = created_at - interval '2 minutes' WHERE contract_id = :c"), {'c': ct['id']}); db.commit()
    supplier = db.get(master.Supplier, uuid.UUID(str(data['supplier2_id'])))
    supplier.phone = ''; db.commit()
    form(client, data, f"{S}/contracts/{ct['id']}/sign-code", 'vendor2', 409, channel='sms')  # no mobile number on file
    supplier.phone = '+91 98765 43210'; db.commit()
    texted = form(client, data, f"{S}/contracts/{ct['id']}/sign-code", 'vendor2', channel='sms')
    assert texted['channel'] == 'sms' and texted['sent_to'].endswith('3210') and '9876' not in texted['sent_to']
    form(client, data, f"{S}/contracts/{ct['id']}/respond", 'vendor2', 422, **sign, code=code)  # the email code stopped working
    code = texted['dev_code']
    form(client, data, f"{S}/contracts/{ct['id']}/sign-code", 'vendor', 404)
    form(client, data, f"{S}/contracts/{ct['id']}/respond", 'vendor2', 422, **{**sign, 'authorised': False}, code=code)
    form(client, data, f"{S}/contracts/{ct['id']}/respond", 'vendor2', 422, **{**sign, 'signer_title': ''}, code=code)
    r = form(client, data, f"{S}/contracts/{ct['id']}/respond", 'vendor2', 422, **sign, code='111111' if code != '111111' else '222222')
    assert 'tries left' in r['error']['message']
    assert db.scalar(select(bm.SignCode.attempts).where(bm.SignCode.contract_id == ct['id'], bm.SignCode.channel == 'sms')) == 2
    done = form(client, data, f"{S}/contracts/{ct['id']}/respond", 'vendor2', **sign, code=code, comments='Two lots',
                files=[('files', ('annexure.pdf', PDF, 'application/pdf'))])
    assert done['status'] == 'accepted' and done['signature']['method'] == 'sms_otp' and done['signature']['document_sha256'] == seen['document_sha256']
    # On signature the draft PO matches the signed contract (13 plates, plus the 2 agreed crates); now it can be released.
    po = client.get(po_path, headers=data['buyer']).json()
    assert po['status'] == 'draft' and po['data']['contract_code'] == ct['code'] and D(po['total_amount']) == D(done['total'])
    assert sorted(D(x['quantity']) for x in po['lines']) == [D(2), D(13)] and D(done['total']) == D('9404.60')
    r = client.post(f'/api/v1/srm/documents/{po_id}/submit', headers=data['buyer'], json={'command_id': str(uuid.uuid4()), 'version': po['version']})
    assert r.status_code == 200, r.text
    assert done['signature']['name'] == 'Vendor Two' and done['attachments'][0]['filename'] == 'annexure.pdf'
    buyer_view = call(client, data, 'GET', f"{B}/contracts/{ct['id']}")
    assert buyer_view['response']['signature']['title'] == 'Director' and 'key' not in buyer_view['response']['attachments'][0]
    att = done['attachments'][0]['id']
    assert client.get(f"{B}/contracts/{ct['id']}/documents/{att}", headers=data['buyer']).content == PDF
    assert client.get(f"{S}/contracts/{ct['id']}/attachments/{att}", headers=data['vendor2']).content == PDF
    form(client, data, f"{S}/contracts/{ct['id']}/sign-code", 'vendor2', 409)  # already answered

    # Dispute raised by the supplier with a tag; internal notes and their files stay internal; files on messages;
    # escalation to a team member; becomes a change request (version 3).
    call(client, data, 'POST', f'{S}/cases', 'vendor2', 422, kind='dispute', subject='Short delivery', body='Balance will follow', contract_id=ct['id'], tag='Nope')
    case = call(client, data, 'POST', f'{S}/cases', 'vendor2', kind='dispute', subject='Short delivery', body='Balance will follow', contract_id=ct['id'], tag='Delivery')
    assert case['code'] == 'D-001' and case['waiting_on'] == 'buyer' and case['tag'] == 'Delivery'
    case = form(client, data, f"{B}/cases/{case['id']}/messages", version=case['version'], body='Check the GRN', internal=True,
                files=[('files', ('grn.pdf', PDF, 'application/pdf'))])
    internal_file = case['messages'][-1]['attachments'][0]['id']
    assert case['waiting_on'] == 'buyer'
    case = form(client, data, f"{B}/cases/{case['id']}/messages", version=case['version'], body='Please confirm the date',
                files=[('files', ('schedule.pdf', PDF, 'application/pdf'))])
    shared_file = case['messages'][-1]['attachments'][0]['id']
    assert case['waiting_on'] == 'supplier'
    mine = next(x for x in call(client, data, 'GET', f'{S}/cases', 'vendor2')['items'] if x['id'] == case['id'])
    assert [x['side'] for x in mine['messages']] == ['supplier', 'buyer'] and 'escalated_to' not in mine
    assert client.get(f"{S}/cases/{case['id']}/files/{shared_file}", headers=data['vendor2']).content == PDF
    assert client.get(f"{S}/cases/{case['id']}/files/{internal_file}", headers=data['vendor2']).status_code == 404
    assert client.get(f"{B}/cases/{case['id']}/files/{internal_file}", headers=data['buyer']).content == PDF
    listing = call(client, data, 'GET', f'{B}/cases')
    assert 'Delivery' in listing['tags'] and any(t['name'] == accounts['manager'].full_name for t in listing['team'])
    call(client, data, 'POST', f"{B}/cases/{case['id']}/escalate", expected=422, version=case['version'], user_id=str(accounts['vendor'].id), note='Please look')
    case = call(client, data, 'POST', f"{B}/cases/{case['id']}/escalate", version=case['version'], user_id=str(accounts['manager'].id), note='Short delivery twice this month')
    assert case['priority'] == 'high' and case['escalated_to'] == accounts['manager'].full_name and case['messages'][-1]['side'] == 'internal'
    case = call(client, data, 'POST', f"{B}/cases/{case['id']}/tag", version=case['version'], tag='Quality', priority='high')
    assert case['tag'] == 'Quality'
    result = call(client, data, 'POST', f"{B}/cases/{case['id']}/change-request", version=case['version'], change='Deliver the balance by 30 Dec')
    assert result['case']['status'] == 'converted' and result['contract']['current'] == 3 and result['contract']['status'] == 'draft'

    # Clarification from one supplier: other invited suppliers see only the buyer's answer, without names.
    q = call(client, data, 'POST', f'{S}/cases', 'vendor', kind='clarification', subject='18/8 steel allowed?', body='May we quote 18/8?', auction_id=auction['id'])
    assert q['code'] == 'Q-001'
    assert all(x['id'] != q['id'] for x in call(client, data, 'GET', f'{S}/cases', 'vendor2')['items'])
    q = form(client, data, f"{B}/cases/{q['id']}/messages", version=q['version'], body='Only 18/10 is accepted')
    other = next(x for x in call(client, data, 'GET', f'{S}/cases', 'vendor2')['items'] if x['id'] == q['id'])
    assert [x['side'] for x in other['messages']] == ['buyer'] and 'supplier' not in other

    # Closed threads can be reopened with a reason, by either side; replies need an open thread.
    q = call(client, data, 'POST', f"{B}/cases/{q['id']}/close", version=q['version'])
    form(client, data, f"{S}/cases/{q['id']}/messages", 'vendor', 409, version=q['version'], body='One more thing')
    call(client, data, 'POST', f"{S}/cases/{q['id']}/reopen", 'vendor', 422, version=q['version'], reason='more')
    q = call(client, data, 'POST', f"{S}/cases/{q['id']}/reopen", 'vendor', version=q['version'], reason='Does 18/10 apply to lids too?')
    assert q['status'] == 'open' and q['waiting_on'] == 'buyer'

    # A team member whose role lacks a duty is stopped.
    me = next(x for x in call(client, data, 'GET', f'{B}/team')['members'] if x['lane'] == 'Procurement')
    call(client, data, 'PUT', f"{B}/team/members/{me['id']}", 'manager', version=me['version'], role='Finance approver', lane='Procurement')
    call(client, data, 'POST', f"{B}/cases/{q['id']}/close", expected=403, version=q['version'])

    overview = call(client, data, 'GET', f'{B}/overview')
    assert overview['auctions'][0]['code'] == auction['code']

    # Records are kept: deleting is refused by the database.
    with pytest.raises(DBAPIError):
        db.execute(text('DELETE FROM bidnet_contracts')); db.flush()
    db.rollback()
    assert db.scalar(select(bm.Contract.status).where(bm.Contract.id == ct['id'])) == 'draft'
