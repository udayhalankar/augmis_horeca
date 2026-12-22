import uuid
from decimal import Decimal
from sqlalchemy import select
from app.core.security import fail
from app.db.models import User, utcnow
from app.masters import models as master
from app.masters.service import allocate_number, check_version, company_record
from app.procurement import models as procurement, common as p
from app.sales import common as c
from . import models as m, schemas as s

LIFECYCLE = ['draft','pending_approval','approved','scheduled','live','closed','evaluation','awarded','cancelled','rejected']


def own(db, ident, user): return company_record(db, m.Auction, ident, user.company_id)


def active_for(db, requisition_id):
    return db.scalar(select(m.Auction).where(m.Auction.requisition_id == requisition_id, m.Auction.status.notin_(['cancelled','rejected'])))


def source(db, ident, user):
    doc = p.doc(db, ident, user)
    if doc.kind not in ('requisition','rfq'): fail(422,'auction_source','Choose an approved requisition or its RFQ.')
    pr = p.doc(db, doc.parent_id, user, 'requisition') if doc.kind == 'rfq' else doc
    if pr.status not in ('approved','sourcing') or doc.kind == 'rfq' and doc.status not in ('draft','published'):
        fail(409,'auction_source_state','The requisition must be approved and the RFQ available for sourcing.')
    rfqs = list(db.scalars(select(procurement.Document).where(procurement.Document.parent_id == pr.id,
        procurement.Document.kind == 'rfq', procurement.Document.status.notin_(p.VOID))))
    if doc.kind == 'requisition' and rfqs: fail(409,'auction_rfq_required','This requisition already has an RFQ. Select that RFQ instead.')
    if len(rfqs) > 1: fail(409,'auction_parallel_sourcing','Resolve parallel RFQs before auctioning this requisition.')
    if rfqs and db.scalar(select(procurement.Document.id).where(procurement.Document.parent_id.in_([r.id for r in rfqs]),
        procurement.Document.kind == 'award', procurement.Document.status.notin_(p.VOID))):
        fail(409,'auction_award_exists','An award already commits this demand.')
    warehouse = company_record(db, master.Warehouse, doc.warehouse_id, user.company_id)
    if not warehouse.is_active: fail(409,'auction_warehouse','Use an active receiving warehouse.')
    lines = []
    for line in p.rows(db, doc):
        if not line.product_id:fail(409,'auction_canonical_item_required','Ad hoc purchases use the standard RFQ path; auction lines require approved canonical catalogue items.')
        product = p.product(db, line.product_id, user)
        uom = company_record(db, master.Uom, line.uom_id, user.company_id)
        if not uom.is_active: fail(409,'auction_uom','The source uses an inactive UOM.')
        lines.append(c.encode({'id':line.id,'product_id':product.id,'product_code':product.code,'product':product.name,
            'description':product.description,'quantity':line.quantity,'uom_id':uom.id,'uom':uom.code,
            'base_quantity':line.base_quantity,'factor':line.factor,'tax_rate':format(product.gst_rate if p.settings(db,user).gst_enabled else Decimal(0),'.4f')}))
    if not lines: fail(409,'auction_empty_source','The source has no products.')
    return doc, pr, {'source_code':doc.code,'source_kind':doc.kind,'source_version':doc.version,
        'requisition_code':pr.code,'requisition_version':pr.version,'warehouse_id':str(warehouse.id),
        'warehouse':warehouse.name,'delivery_address':warehouse.address,'lines':lines}


def configuration(db, data, user, item=None):
    if p.settings(db, user).currency != 'INR': fail(409,'auction_currency','This release supports INR auctions only.')
    if data.evaluation_policy and p.settings(db,user).tax_rounding_places!=2:fail(409,'auction_rounding','Item-priced INR auction awards require two-decimal company tax rounding.')
    if data.savings_baseline and (len(data.savings_baseline.reference.strip())<5 or data.savings_baseline.recorded_on>p.day(db,user)):
        fail(422,'auction_baseline','Record a dated, non-future baseline and a meaningful evidence reference for the same delivered basket excluding GST.')
    doc, pr, context = source(db, data.source_id, user)
    existing = active_for(db, pr.id)
    if existing and (not item or existing.id != item.id): fail(409,'auction_source_claimed','This demand already has an active auction.')
    owner = company_record(db, User, data.owner_id, user.company_id)
    if not owner.is_active or not c.permitted(owner,'auctions.write'): fail(422,'auction_owner','Choose an active auction buyer or manager.')
    term = company_record(db, master.PaymentTerm, data.payment_term_id, user.company_id)
    if not term.is_active: fail(422,'auction_terms','Choose active payment terms.')
    if not data.title.strip() or any(not l.name.strip() or not l.specifications.strip() for l in data.lots):
        fail(422,'auction_text','Provide an auction title, lot names and specifications.')
    if data.opens_at <= utcnow(): fail(422,'auction_opening','Schedule opening in the future.')
    assigned = [str(ident) for lot in data.lots for ident in lot.source_line_ids]
    if len(assigned) != len(set(assigned)) or set(assigned) != {l['id'] for l in context['lines']}:
        fail(422,'auction_lot_coverage','Assign every source line to exactly one lot; quantities and UOM come from the source.')
    config = data.model_dump(mode='json', exclude={'command_id','version','source_id','owner_id','title'})
    return doc, pr, {**config, **context, 'payment_term':term.name,'payment_term_days':term.days,'payment_term_version':term.version,'currency':'INR','price_basis':'Net delivered lot total excluding GST, including freight and other charges; fixed payment terms',
        'visibility':data.visibility,'source_fingerprint':c.digest(context),'buyer_id':str(user.company_id),
        'rules':rules_snapshot(db,user,data),'bid_commitment':'The winning bid is binding: it is a firm offer for the bid validity period after bidding closes. Not accepting a won award is recorded against the supplier.',
        **({'award_rules':{'ranking':'delivered_net_excluding_gst','coverage':'full_basket_single_supplier','selection':'eligible_leader_or_independently_justified_alternative',
            'breakdown':'supplier_item_prices_plus_included_lot_charges','delivery':'fixed_required_date','charges_tax_rate':str(data.charges_tax_rate if p.settings(db,user).gst_enabled else 0),
            'charges_tax_treatment':'GST on included freight/other charges uses the published charges tax rate; GST is displayed separately and excluded from net ranking.'}}
           if data.evaluation_policy else {})}


def event(db, item, user, action, note=''):
    db.add(m.Event(company_id=item.company_id, auction_id=item.id, actor_id=user.id if user else None, action=action, note=note, revision=item.revision))


def snapshot(db, item, user, stage):
    db.add(m.Snapshot(company_id=item.company_id, auction_id=item.id, revision=item.revision, stage=stage, actor_id=user.id,
        data={'title':item.title,'owner_id':str(item.owner_id),'source_id':str(item.source_id),'config':item.config}))


def may_edit(item, user):
    return c.permitted(user,'auctions.write') and (user.id in (item.created_by,item.owner_id) or c.permitted(user,'auctions.manage'))


def approval_excluded(db,item):
    authors=set(db.scalars(select(m.Event.actor_id).where(m.Event.auction_id==item.id,m.Event.revision==item.revision,
        m.Event.action.in_(['configuration_saved','revise','submit']))))
    return authors | {item.created_by,item.owner_id,item.edited_by,item.submitted_by}


def rules_snapshot(db,user,data):
    from app.bidnet import rules
    return rules.snapshot(db,user.company_id,user.company_id,data.bidnet_rules or {})


def retryable_closed(db,item):
    if item.status!='closed':return False
    # The winner did not sign (award withdrawn) and nothing else is pending: a new approved revision may follow.
    revision_awards=list(db.scalars(select(m.Award.status).where(m.Award.auction_id==item.id,m.Award.revision==item.revision)))
    if revision_awards and 'withdrawn' in revision_awards and not {'pending_approval','approved'}&set(revision_awards):return True
    from .commercial import supported
    if not supported(item):return True
    round_=db.scalar(select(m.Round).where(m.Round.auction_id==item.id,m.Round.revision==item.revision))
    if round_:return round_.outcome in ('insufficient_participation','insufficient_bids')
    return not db.scalar(select(m.Bid.id).where(m.Bid.auction_id==item.id,m.Bid.revision==item.revision).limit(1))


def output(db, item, user, detail=True):
    actions = []
    if may_edit(item,user):
        if item.status == 'draft': actions += ['edit','submit']
        if item.status in ('pending_approval','approved','scheduled','rejected'): actions += ['revise']
        if retryable_closed(db,item):actions+=['revise']
    if c.permitted(user,'auctions.publish') and item.status == 'approved': actions += ['publish']
    if c.permitted(user,'auctions.manage') and item.status in ('draft','pending_approval','approved','scheduled','rejected'): actions += ['cancel']
    result = c.encode({'id':item.id,'code':item.code,'title':item.title,'status':item.status,'version':item.version,'revision':item.revision,
        'owner':db.get(User,item.owner_id).full_name,'owner_id':item.owner_id,'source_id':item.source_id,'config':item.config,'actions':actions,'created_at':item.created_at})
    if detail:
        result['history'] = [c.encode({'action':e.action,'note':e.note,'revision':e.revision,'at':e.created_at,'actor':db.get(User,e.actor_id).full_name if e.actor_id else 'System auction clock'}) for e in db.scalars(select(m.Event).where(m.Event.auction_id == item.id).order_by(m.Event.created_at,m.Event.id))]
        result['snapshots'] = [c.encode({'revision':r.revision,'stage':r.stage,'at':r.created_at,'data':r.data}) for r in db.scalars(select(m.Snapshot).where(m.Snapshot.auction_id == item.id).order_by(m.Snapshot.created_at,m.Snapshot.id))]
    return result


def save(db, data, user, item=None):
    if item:
        check_version(item,data.version)
        if item.status != 'draft' or not may_edit(item,user): fail(409,'auction_frozen','Only an authorized draft can change. Start a controlled revision first.')
    doc, pr, config = configuration(db,data,user,item)
    if item and (doc.id != item.source_id or pr.id != item.requisition_id): fail(409,'auction_source_locked','Create a new auction to change the sourcing document.')
    if not item:
        item = m.Auction(company_id=user.company_id, code=allocate_number(db,user.company_id,'REVERSE_AUCTION','RA'),
            title=data.title,source_id=doc.id,requisition_id=pr.id,created_by=user.id,owner_id=data.owner_id,edited_by=user.id,config=config)
        db.add(item); db.flush()
    else: item.version += 1
    item.title=data.title.strip(); item.owner_id=data.owner_id; item.edited_by=user.id; item.config=config
    event(db,item,user,'configuration_saved'); db.flush()
    return output(db,item,user)


def revalidate(db,item,user):
    from .live import supported
    if not supported(item):fail(409,'auction_rules_revision_required','Save the explicit live bidding rules in a draft and obtain independent approval before submission/publication.')
    _, _, current = source(db,item.source_id,user)
    if c.digest(current) != item.config['source_fingerprint']: fail(409,'auction_source_changed','The source changed. Start a revision and save refreshed source details before approval/publication.')
    term=company_record(db,master.PaymentTerm,uuid.UUID(item.config['payment_term_id']),user.company_id)
    if term.version != item.config['payment_term_version'] or term.days != item.config['payment_term_days']:
        fail(409,'auction_terms_changed','Payment terms changed. Revise and obtain fresh approval.')
    data = s.Configuration(command_id=uuid.uuid4(),title=item.title,source_id=item.source_id,owner_id=item.owner_id,
        **{k:v for k,v in item.config.items() if k in s.Configuration.model_fields and k not in ('command_id','version','title','owner_id','source_id')})
    configuration(db,data,user,item)


def notify(db,item,user,action,note):
    from app.work.service import notice
    notice(db,item.company_id,db.get(User,item.owner_id),f'auction:{item.id}:{item.revision}:{action}',
        f'{item.code}: {action.replace("_"," ")}',note,path='/auctions',permission='auctions.view')
    # Existing RFQ participants receive revision/cancellation notices through the
    # common durable notification/email outbox. Auction invitations are Step 2.
    supplier_ids = select(procurement.Invitation.supplier_id).where(procurement.Invitation.rfq_id == item.source_id)
    contacts = list(db.scalars(select(User).join(procurement.SupplierAccess,procurement.SupplierAccess.user_id == User.id).where(
        User.company_id == item.company_id,procurement.SupplierAccess.company_id == item.company_id,
        procurement.SupplierAccess.is_active,procurement.SupplierAccess.supplier_id.in_(supplier_ids))))
    designated=db.scalars(select(User).join(m.Participant,m.Participant.contact_id==User.id).where(
        m.Participant.auction_id==item.id,m.Participant.revision==item.revision,m.Participant.participation!='revoked'))
    contacts=list({contact.id:contact for contact in [*contacts,*designated]}.values())
    for contact in contacts:
        public_note=f'{item.code}: {action.replace("_"," ")}. Contact the buyer for the current approved configuration. A withdrawn configuration must not be used for bidding.'
        notice(db,item.company_id,contact,f'auction:{item.id}:{item.revision}:{action}',f'Sourcing update: {item.code}',public_note,
            path='/supplier',permission='srm.portal',external=True)
    return len(contacts)


def act(db,item,data,user,action):
    check_version(item,data.version)
    if action=='cancel' and item.status in ('scheduled','live'):
        from . import live
        if not data.note.strip():fail(422,'auction_reason','Record the cancellation reason.')
        live.cancel(db,item,live.advance(db,item),user,data.note)
        return output(db,item,user)
    if action == 'submit':
        if item.status != 'draft' or not may_edit(item,user): fail(409,'auction_submit','Submit an authorized draft.')
        revalidate(db,item,user); item.status='pending_approval'; item.submitted_by=user.id
        snapshot(db,item,user,'submitted')
    elif action == 'publish':
        if item.status != 'approved' or not item.approved_by: fail(409,'auction_approval_required','Independent approval is required before publication.')
        revalidate(db,item,user); item.status='scheduled'; snapshot(db,item,user,'published')
        notify(db,item,user,'published','Auction configuration is approved and scheduled. Invite designated supplier contacts and complete technical qualification before bidding.')
    elif action in ('revise','cancel'):
        if not data.note.strip(): fail(422,'auction_reason','Record the reason for this action.')
        empty_closed=action=='revise' and retryable_closed(db,item)
        if (item.status not in ('draft','pending_approval','approved','scheduled','rejected') and not empty_closed) or action == 'revise' and (item.status == 'draft' or not may_edit(item,user)):
            fail(409,'auction_action_state','This auction cannot use that action in its current state.')
        from datetime import datetime
        if item.status == 'scheduled' and datetime.fromisoformat(item.config['opens_at']) <= utcnow():
            from . import live
            if action=='cancel':
                live.cancel(db,item,live.advance(db,item),user,data.note);return output(db,item,user)
            if live.supported(item) or not c.permitted(user,'auctions.manage'):
                fail(409,'auction_window_started','The auction window has started. Use live controls or an authorized legacy-rule revision.')
        if action == 'revise':
            other = active_for(db,item.requisition_id)
            if other and other.id != item.id: fail(409,'auction_source_claimed','Another auction now covers this demand.')
            notify(db,item,user,'revision_started','The previous auction configuration has been withdrawn for revision. '+data.note)
            old_round=db.scalar(select(m.Round).where(m.Round.auction_id==item.id,m.Round.revision==item.revision))
            if old_round and old_round.phase in ('waiting','blocked'):
                from .live import clock
                old_round.phase='cancelled';old_round.outcome='revision_withdrawn';old_round.closed_at=clock(db);old_round.sequence+=1
                event(db,item,user,'bidding_revision_withdrawn',data.note)
            item.revision += 1; item.status='draft'; item.approved_by=None; item.submitted_by=None; item.edited_by=user.id
        else:
            item.status='cancelled'; notify(db,item,user,'cancelled','The auction has been cancelled. '+data.note)
    else: fail(404,'auction_action','This action is unavailable in the foundation milestone.')
    item.version += 1; event(db,item,user,action,data.note); db.flush()
    return output(db,item,user)


def review(db,item,data,user):
    check_version(item,data.version)
    if item.status != 'pending_approval': fail(409,'auction_review_state','This auction is not awaiting approval.')
    if user.id in approval_excluded(db,item): fail(403,'auction_independent_review','An independent approver must review this configuration.')
    if not c.permitted(user,'auctions.approve'): fail(403,'permission_denied','Auction approval authority is required.')
    if data.decision == 'approve': revalidate(db,item,user)
    item.status='approved' if data.decision == 'approve' else 'rejected'
    item.approved_by=user.id if data.decision == 'approve' else None
    item.version += 1; event(db,item,user,item.status,data.note)
    if item.status == 'approved': snapshot(db,item,user,'approved')
    db.flush(); return output(db,item,user)
