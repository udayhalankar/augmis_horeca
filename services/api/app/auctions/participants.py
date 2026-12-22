"""Supplier access is contact-specific and bound to an approved auction revision."""
import uuid
from datetime import datetime, timedelta
from sqlalchemy import select
from fastapi import HTTPException
from app.core.security import fail
from app.db.models import User, utcnow
from app.masters import models as master
from app.masters.service import company_record, check_version
from app.procurement.models import SupplierAccess
from app.sales import common as c
from app.work.service import notice
from . import models as m, service as v


def window(item):
    return item.status == 'scheduled' and utcnow() < datetime.fromisoformat(item.config['opens_at'])


def prebid(item):
    if not window(item):fail(409,'auction_prebid_closed','Participation and clarifications are available only after publication and before bidding opens.')


def requirements(db,item):
    categories={}
    for line in item.config['lines']:
        product=company_record(db,master.Product,uuid.UUID(line['product_id']),item.company_id)
        if not product.is_active:fail(409,'auction_product_inactive','An auction product is inactive; resolve catalogue eligibility before bidding.')
        ident=product.subcategory_id or product.category_id
        if not ident:fail(409,'auction_category_missing','Every auction product needs a catalogue category before supplier qualification.')
        category=company_record(db,master.ProductCategory,ident,item.company_id)
        if not category.is_active:fail(409,'auction_category_inactive','An auction product category is inactive.')
        categories[str(ident)]={'id':str(ident),'code':category.code,'name':category.name}
    return list(categories.values())


def supplier_reasons(db,supplier):
    from app.onboarding import models as om, service as onboarding
    from app.documents import models as dm
    day=c.today(db,supplier)
    reasons=[]
    if not onboarding.eligibility(db,supplier):reasons.append('Supplier must be active, approved and within onboarding validity.')
    if supplier.onboarding_status not in ('completed','approved'):reasons.append('Supplier onboarding must be completed.')
    if not any(category.is_active and category.company_id==supplier.company_id for category in supplier.supplied_categories):
        reasons.append('Supplier must have an active approved supply category.')
    enrollment=db.scalar(select(om.Enrollment).where(om.Enrollment.company_id==supplier.company_id,om.Enrollment.supplier_id==supplier.id))
    if enrollment:
        application=db.get(om.Application,enrollment.application_id)
        docs=list(db.scalars(select(om.Document).where(om.Document.application_id==enrollment.application_id,om.Document.status!='superseded')))
        if not onboarding.required(application).issubset({d.kind for d in docs}) or any(d.status!='verified' or d.expires_on and d.expires_on<day for d in docs):
            reasons.append('Current onboarding documents must be complete, verified and unexpired.')
    certificates=db.execute(select(dm.Revision.expires_on).join(dm.Document,dm.Document.id==dm.Revision.document_id).join(dm.Category,dm.Category.id==dm.Document.category_id).where(
        dm.Document.company_id==supplier.company_id,dm.Document.entity_type=='supplier',dm.Document.entity_id==supplier.id,
        dm.Document.is_active,dm.Category.code=='SUPPLIER_CERTIFICATE',dm.Revision.number==dm.Document.current_revision)).scalars()
    if any(expiry and expiry<day for expiry in certificates):reasons.append('A current supplier certificate has expired.')
    return reasons


def contact_valid(db,p):
    person=db.scalar(select(User).where(User.id==p.contact_id,User.company_id==p.company_id,User.is_active).execution_options(populate_existing=True))
    access=db.scalar(select(SupplierAccess).where(SupplierAccess.company_id==p.company_id,SupplierAccess.user_id==p.contact_id,
        SupplierAccess.supplier_id==p.supplier_id,SupplierAccess.is_active))
    return bool(person and person.company_id==p.company_id and person.is_active and access and c.permitted(person,'srm.portal') and c.permitted(person,'auctions.bid'))


def own_participant(db,ident,user):
    # Portal authorization happens before command replay lookup and again after
    # the company lock. Refresh both objects so a waiting command cannot reuse a
    # pre-lock identity-map copy after another buyer changed eligibility/revision.
    p=db.scalar(select(m.Participant).where(m.Participant.id==ident,m.Participant.company_id==user.company_id).execution_options(populate_existing=True))
    if not p:fail(404,'auction_invitation_missing','This auction invitation is unavailable.')
    item=db.scalar(select(m.Auction).where(m.Auction.id==p.auction_id,m.Auction.company_id==user.company_id).execution_options(populate_existing=True))
    if not item:fail(404,'auction_invitation_missing','This auction invitation is unavailable.')
    return p,item


def portal_access(db,ident,user):
    p,item=own_participant(db,ident,user)
    if p.contact_id!=user.id or not contact_valid(db,p):fail(404,'auction_invitation_missing','This auction invitation is unavailable.')
    return p,item


def current_access(db,auction_id,user):
    item=v.own(db,auction_id,user)
    p=db.scalar(select(m.Participant).where(m.Participant.auction_id==item.id,m.Participant.revision==item.revision,
        m.Participant.contact_id==user.id,m.Participant.company_id==user.company_id,m.Participant.participation!='revoked'))
    if not p or not contact_valid(db,p) or item.status not in ('scheduled','live','closed','evaluation','awarded'):
        fail(404,'auction_invitation_missing','This auction is unavailable.')
    if supplier_reasons(db,db.get(master.Supplier,p.supplier_id)):fail(403,'auction_supplier_ineligible','Resolve supplier eligibility with the buyer before accessing current auction documents.')
    return p,item


def terms_digest(item):
    return c.digest({'auction':str(item.id),'revision':item.revision,'title':item.title,'config':item.config})


def coverage_reasons(db,p,item):
    wanted={r['id'] for r in requirements(db,item)}
    coverage=p.evidence.get('coverage',[])
    supplier=db.get(master.Supplier,p.supplier_id)
    allowed={str(category.id) for category in supplier.supplied_categories if category.is_active and category.company_id==p.company_id}
    if {row['product_category_id'] for row in coverage}!=wanted or len(coverage)!=len(wanted) or any(row['supplier_category_id'] not in allowed for row in coverage):
        return ['Technical review must map every auction product category to an active category supplied by this supplier.']
    return []


def eligibility(db,p,item):
    reasons=supplier_reasons(db,db.get(master.Supplier,p.supplier_id))
    if p.revision!=item.revision:reasons.append('This invitation belongs to a withdrawn revision.')
    if item.status not in ('scheduled','live'):reasons.append('The auction is not published for participation.')
    if not contact_valid(db,p):reasons.append('The designated supplier contact no longer has portal access.')
    if p.qualification!='qualified':reasons.append('Technical qualification is required.')
    try:reasons+=coverage_reasons(db,p,item)
    except HTTPException:
        reasons.append('Product category eligibility needs review.')
    if p.participation!='confirmed':reasons.append('Participation must be confirmed.')
    if p.acceptance.get('terms_digest')!=terms_digest(item):reasons.append('Accept the terms for this auction revision.')
    from app.bidnet.commitment import deposit_reason
    deposit=deposit_reason(db,p,item)
    if deposit:reasons.append(deposit)
    return reasons


def require_bid_eligible(db,participant_id,user):
    """Step 26 must call this guard inside the serialized bid transaction."""
    if not c.permitted(user,'srm.portal') or not c.permitted(user,'auctions.bid'):fail(403,'auction_bid_permission','Supplier bidder permission is required.')
    p,item=portal_access(db,participant_id,user)
    reasons=eligibility(db,p,item)
    if reasons:fail(403,'auction_bid_ineligible',' '.join(reasons))
    from . import live
    row=live.advance(db,item);now=live.clock(db)
    if not row or row.phase!='live' or not datetime.fromisoformat(item.config['opens_at'])<=now<row.closes_at:
        fail(409,'auction_not_live','Bidding is not open.')
    return p,item


def send(db,p,item,key,title,body):
    notice(db,item.company_id,db.get(User,p.contact_id),f'auction-participant:{p.id}:{key}',f'{item.code}: {title}',body,
        path='/supplier/auctions',permission='srm.portal',external=True)


def output(db,p,item,internal=False):
    supplier=db.get(master.Supplier,p.supplier_id);contact=db.get(User,p.contact_id)
    reasons=eligibility(db,p,item)
    result=c.encode({'id':p.id,'auction_id':item.id,'code':item.code,'title':item.title,'revision':p.revision,'current_revision':item.revision,
        'status':item.status,'qualification':p.qualification,'participation':p.participation,'version':p.version,
        'supplier':supplier.name,'contact':contact.full_name,'email':contact.email,'terms_accepted':p.acceptance.get('terms_digest')==terms_digest(item),
        'ready_to_bid':not reasons,'eligibility_reasons':reasons,'bidding_enabled':item.status=='live','opens_at':item.config['opens_at'],'closes_at':item.config['closes_at'],
        'timezone':item.config['timezone'],'can_respond':window(item) and p.revision==item.revision and p.participation!='revoked'})
    if internal:result.update(supplier_id=str(p.supplier_id),contact_id=str(p.contact_id),evidence=p.evidence,acceptance=p.acceptance,
        supplier_categories=[{'id':str(cat.id),'code':cat.code,'name':cat.name} for cat in supplier.supplied_categories if cat.is_active and cat.company_id==p.company_id])
    if internal:
        from app.work.models import Notification
        invitation=db.scalar(select(Notification).where(Notification.company_id==p.company_id,Notification.recipient_id==p.contact_id,
            Notification.event_key==f'auction-participant:{p.id}:invited'))
        result['invitation_email_status']=invitation.email_status if invitation else 'not_queued'
    return result


def invite(db,item,data,user):
    prebid(item)
    if data.revision!=item.revision:fail(409,'auction_revision','Reload the current auction revision.')
    supplier=company_record(db,master.Supplier,data.supplier_id,user.company_id)
    reasons=supplier_reasons(db,supplier)
    if reasons:fail(409,'auction_supplier_ineligible',' '.join(reasons))
    p=m.Participant(company_id=user.company_id,auction_id=item.id,revision=item.revision,supplier_id=supplier.id,contact_id=data.contact_id,invited_by=user.id)
    if not contact_valid(db,p):fail(422,'auction_contact','Choose an active bidder login linked to this supplier.')
    if db.scalar(select(m.Participant.id).where(m.Participant.auction_id==item.id,m.Participant.revision==item.revision,m.Participant.contact_id==data.contact_id)):
        fail(409,'auction_already_invited','This contact is already invited to this revision.')
    requirements(db,item)
    db.add(p);db.flush();v.event(db,item,user,'supplier_invited',supplier.name+' · '+db.get(User,data.contact_id).full_name)
    send(db,p,item,'invited','Auction invitation',f'Review the published specifications, attachments and fixed terms in your supplier portal. Confirm participation before {item.config["opens_at"]} ({item.config["timezone"]}). Technical qualification is required before confirmation.')
    return output(db,p,item,True)


def qualify(db,p,item,data,user):
    prebid(item);check_version(p,data.version)
    if user.id==p.contact_id:fail(403,'auction_independent_qualification','A supplier cannot approve their own technical qualification.')
    if p.revision!=item.revision or p.participation=='revoked':fail(409,'auction_revision','Only current invitations can be qualified.')
    if not data.note.strip():fail(422,'auction_technical_evidence','Record technical assessment and category mapping evidence.')
    if data.decision=='qualified':
        reasons=supplier_reasons(db,db.get(master.Supplier,p.supplier_id))
        if not contact_valid(db,p):reasons.append('The designated contact must retain active bidder access.')
        if reasons:fail(409,'auction_supplier_ineligible',' '.join(reasons))
    p.evidence={'note':data.note.strip(),'reviewed_by':str(user.id),'reviewer':user.full_name,'reviewed_at':utcnow().isoformat(),'coverage':[r.model_dump(mode='json') for r in data.coverage]}
    if data.decision=='qualified':
        reasons=coverage_reasons(db,p,item)
        if reasons:fail(422,'auction_category_coverage',' '.join(reasons))
    p.qualification=data.decision;p.version+=1
    # A changed technical decision always requires a fresh supplier confirmation.
    if p.participation=='confirmed':p.participation='invited'
    p.acceptance={}
    v.event(db,item,user,'technical_'+data.decision,db.get(master.Supplier,p.supplier_id).name+' · '+data.note)
    send(db,p,item,f'qualification:{p.version}','Technical review updated',f'Technical status: {p.qualification}. Review the auction and participation status in your portal.')
    return output(db,p,item,True)


def respond(db,p,item,data,user):
    prebid(item);check_version(p,data.version)
    if p.revision!=item.revision or p.participation=='revoked':fail(409,'auction_revision','This invitation is no longer current.')
    if data.decision=='confirm':
        reasons=supplier_reasons(db,db.get(master.Supplier,p.supplier_id))+coverage_reasons(db,p,item)
        if p.qualification!='qualified':reasons.append('Technical qualification is required.')
        if reasons:fail(409,'auction_supplier_ineligible',' '.join(reasons))
        if not data.accept_terms or data.terms_digest!=terms_digest(item):fail(422,'auction_accept_terms','Review and accept the terms for the current revision.')
        p.acceptance={'terms_digest':terms_digest(item),'revision':item.revision,'accepted_by':str(user.id),'accepted_at':utcnow().isoformat()}
        p.participation='confirmed'
    else:p.participation='declined';p.acceptance={}
    p.version+=1;v.event(db,item,user,'participation_'+p.participation,db.get(master.Supplier,p.supplier_id).name)
    notice(db,item.company_id,db.get(User,item.owner_id),f'auction-response:{p.id}:{p.version}',f'{item.code}: supplier {p.participation}',db.get(master.Supplier,p.supplier_id).name,path='/auctions',permission='auctions.view')
    return output(db,p,item)


def revoke(db,p,item,data,user):
    prebid(item);check_version(p,data.version)
    if p.revision!=item.revision or not data.note.strip():fail(422,'auction_revocation','Select a current invitation and give a reason.')
    p.participation='revoked';p.acceptance={};p.version+=1
    v.event(db,item,user,'invitation_revoked',data.note)
    send(db,p,item,'revoked','Invitation withdrawn','The buyer withdrew your invitation. Contact the buyer for clarification.')
    return output(db,p,item,True)


def questions(db,item,participant=None):
    rows=db.scalars(select(m.Question).where(m.Question.auction_id==item.id,m.Question.revision==item.revision).order_by(m.Question.created_at,m.Question.id))
    return [c.encode({'id':q.id,'question':q.question,'answer':q.answer,'version':q.version,'own':participant is not None and q.participant_id==participant.id})
        for q in rows if participant is None or q.answer or q.participant_id==participant.id]


def ask(db,p,item,data,user):
    prebid(item);current_access(db,item.id,user)
    if not data.question.strip():fail(422,'auction_question','Enter a clarification question.')
    row=m.Question(company_id=user.company_id,auction_id=item.id,participant_id=p.id,revision=item.revision,question=data.question.strip())
    db.add(row);db.flush();v.event(db,item,user,'clarification_requested','Supplier question submitted')
    notice(db,item.company_id,db.get(User,item.owner_id),'auction-question:'+str(row.id),f'{item.code}: clarification requested','A supplier submitted a pre-bid question. Review and publish a common clarification.',path='/auctions',permission='auctions.view')
    return {'id':str(row.id)}


def answer(db,item,ident,data,user):
    prebid(item)
    q=company_record(db,m.Question,ident,user.company_id);check_version(q,data.version)
    if q.auction_id!=item.id or q.revision!=item.revision:fail(404,'auction_question','This question is unavailable.')
    if q.answer:fail(409,'auction_answer_published','Published clarifications are immutable. Request another clarification for correction; material specification changes require a revision.')
    if not data.answer.strip():fail(422,'auction_answer','Provide the shared clarification.')
    q.answer=data.answer.strip();q.answered_by=user.id;q.version+=1
    v.event(db,item,user,'clarification_published','Shared clarification published to eligible invited contacts')
    for p in db.scalars(select(m.Participant).where(m.Participant.auction_id==item.id,m.Participant.revision==item.revision,m.Participant.participation.notin_(['declined','revoked']))):
        if contact_valid(db,p) and not supplier_reasons(db,db.get(master.Supplier,p.supplier_id)):
            send(db,p,item,'clarification:'+str(q.id),'Shared clarification published','Review the common pre-bid clarification in your supplier portal. Published specifications and terms remain unchanged.')
    return {'id':str(q.id),'answer':q.answer}


def reminders(db,company_id):
    """One durable 24-hour reminder per invitation; common worker retries safely."""
    from types import SimpleNamespace
    from app.migration.service import opening_in_progress
    c.lock(db,SimpleNamespace(company_id=company_id))
    if opening_in_progress(db,company_id):return 0
    count=0
    for p,item in db.execute(select(m.Participant,m.Auction).join(m.Auction,m.Auction.id==m.Participant.auction_id).where(
        m.Participant.company_id==company_id,m.Auction.status=='scheduled',m.Participant.revision==m.Auction.revision,
        m.Participant.participation=='invited')):
        if window(item) and datetime.fromisoformat(item.config['opens_at'])<=utcnow()+timedelta(hours=24) and contact_valid(db,p) and not supplier_reasons(db,db.get(master.Supplier,p.supplier_id)):
            send(db,p,item,'reminder','Participation reminder','The auction opens within 24 hours. Review technical status, accept the terms and confirm participation before opening.');count+=1
    return count


def portal_detail(db,p,item):
    result=output(db,p,item)
    if p.revision==item.revision and p.participation!='revoked' and item.status in ('scheduled','live','closed','evaluation','awarded') and not supplier_reasons(db,db.get(master.Supplier,p.supplier_id)):
        result.update(config={k:value for k,value in item.config.items() if k not in ('source_fingerprint','source_version','requisition_version','payment_term_version','savings_baseline')},terms_digest=terms_digest(item),clarifications=questions(db,item,p))
    return result
