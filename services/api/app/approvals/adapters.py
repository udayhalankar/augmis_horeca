"""Adapters only describe pending documents and call their existing business services."""
import uuid
from decimal import Decimal as D
from types import SimpleNamespace
from sqlalchemy import select
from app.core.security import fail
from app.db.models import User
from app.sales import models as sales
from app.procurement import models as procurement
from app.finance import models as finance
from app.wms import models as wms
from app.crm import models as crm
from app.onboarding import models as onboarding
from app.logistics import models as logistics
from app.customer_service import models as service
from app.masters import models as master
from app.pricing import models as pricing
from app.migration.models import Project as MigrationProject
from .models import Proposal
from app.auctions.models import Auction, Award as AuctionAward
from app.auto_sourcing.models import Policy as AutoSourcingPolicy

MODELS={'agreement':procurement.SourceAgreement,'migration':MigrationProject,'quotation':sales.Quotation,'commercial':sales.SalesOrder,'credit':sales.SalesOrder,
    'procurement':procurement.Document,'finance':finance.Document,'stock':wms.Operation,
    'expense':crm.Expense,'supplier':onboarding.Application,'rma':service.Rma,
    'cod':logistics.Collection,'freight':logistics.Freight,'proposal':Proposal,'auction':Auction,'auction_award':AuctionAward,'auto_sourcing_policy':AutoSourcingPolicy}
TYPES=['discount','price','credit_limit','credit','expense','supplier_onboarding','po','requisition','award',
    'supplier_invoice','stock_adjustment','credit_note','refund','payment','finance','rma','cod','freight','auction_configuration','auction_award','migration_cutover','approved_source','auto_sourcing_policy']
MODULES=['sales','pricing','crm','srm','wms','finance','service','logistics','migration']
PROPOSAL_TARGETS={'price':(master.Product,'standard_selling_price'),'credit_limit':(master.Customer,'credit_limit'),
    'price_list_price':(pricing.PriceListItem,'unit_price'),'customer_price':(pricing.CustomerPrice,'unit_price')}

def load(db,source,ident,company):
    model=MODELS.get(source)
    row=db.get(model,ident) if model else None
    if not row or row.company_id!=company:fail(404,'approval_source_missing','The approval source is unavailable.')
    return row

def describe(db,source,row):
    status=getattr(row,'status','');amount=getattr(row,'total_amount',getattr(row,'amount',0));percent=D(0)
    owner=getattr(row,'created_by',getattr(row,'executive_id',getattr(row,'collected_by',None)))
    excluded=[owner,getattr(row,'executive_id',None)]
    kind=source;module='sales';permission='sales.approve';territory=None;summary={};fingerprint=None
    if source in ('quotation','commercial','credit'):
        customer=db.get(master.Customer,row.customer_id);territory=customer.territory_id if customer else None
        if source=='quotation':
            if status!='pending_approval':return None
            rev=db.scalar(select(sales.QuotationRevision).where(sales.QuotationRevision.quotation_id==row.id,sales.QuotationRevision.revision_number==row.current_revision))
            snapshot=rev.snapshot;amount=snapshot.get('gross_total',snapshot.get('total_amount',0));fingerprint=rev.fingerprint
        else:snapshot=row.snapshot;fingerprint=row.fingerprint
        if source=='commercial' and (status!='draft' or row.commercial_status!='pending'):return None
        if source=='credit':
            if row.credit_status!='hold' or status not in ('confirmed','credit_approved','allocated','picking','packed'):return None
            from app.sales.credit import evaluate,override_valid
            from app.sales.common import encode
            result=evaluate(db,row,db.get(User,row.created_by))
            if not result.hold or override_valid(row,result):return None
            kind='credit';permission='sales.credit.approve';summary={'credit':encode(result.model_dump(exclude={'evaluated_at','fingerprint','customer_id'}))};fingerprint=result._approval_fingerprint
        else:
            kind='discount';summary={'reasons':snapshot.get('approval_reasons',[])}
            lines=snapshot.get('pricing',{}).get('lines',[])
            for line in lines:
                # Pricing output percentages are percentages, not fractions.
                price=line.get('pricing',line)
                percent=max(percent,D(str(price.get('discount_percent',price.get('discount_percentage',0)) or 0)))
            summary['lines']=[{k:line.get(k) for k in ('product_code','product_name','quantity','uom_code','final_unit_price','discount_percent','margin_percent','line_total','approval_reasons')} for line in lines]
        summary.update({'customer':customer.name if customer else '', 'status':status})
    elif source=='procurement':
        if status!='pending_approval':return None
        kind={'invoice':'supplier_invoice'}.get(row.kind,row.kind);module='srm'
        if row.data.get('submitted_by'):excluded.append(uuid.UUID(row.data['submitted_by']))
        permission='srm.payment.approve' if row.kind=='payment' else 'srm.invoice.approve' if row.kind=='invoice' else 'srm.approve'
        if row.kind not in ('requisition','award','po','invoice','payment'):return None
        match=row.data.get('match_result',{})
        summary={'request_context':row.data.get('requirements',[]),'reference':row.reference,'matching':{'matched':match.get('matched'),'reasons':match.get('reasons',[])}}
        if row.supplier_id:summary['supplier']=db.get(master.Supplier,row.supplier_id).name
        summary['items']=[{'product':db.get(master.Product,line.product_id).name if line.product_id else line.data.get('product_name','Non-catalogue purchase'),'quantity':str(line.quantity),'uom':db.get(master.Uom,line.uom_id).code,'unit_price':str(line.unit_price)} for line in db.scalars(select(procurement.Line).where(procurement.Line.document_id==row.id))]
    elif source=='auction_award':
        if status!='pending_approval':return None
        from app.auctions.models import Evaluation
        from app.sales.common import digest
        snapshot=db.get(Evaluation,row.evaluation_id).snapshot
        auction=db.get(Auction,row.auction_id)
        kind='auction_award';module='srm';permission='auctions.award.approve'
        excluded=[row.created_by,auction.owner_id,auction.created_by]
        selected=next(offer for offer in snapshot['offers'] if offer['bid_id']==str(row.bid_id))
        amount=D(selected['commercial']['gross_total'])
        fingerprint=digest({'evaluation':str(row.evaluation_id),'bid':str(row.bid_id),'justification':row.justification})
        summary={'auction':auction.code,'revision':row.revision,'published_rules':snapshot['publication']['award_rules'],
            'selected_supplier':selected['supplier'],'selected_rank':selected['rank'],'justification':row.justification,
            'leader_bid_id':snapshot['leader_bid_id'],'selected_bid_id':str(row.bid_id),'commercial':selected['commercial'],
            'comparison':snapshot['offers'],'po_creation':'Create a standard draft PO; normal PO approval remains required.'}
    elif source=='auction':
        if status!='pending_approval':return None
        kind='auction_configuration';module='srm';permission='auctions.approve'
        from app.auctions.service import approval_excluded
        owner=row.submitted_by or row.created_by
        excluded=list(approval_excluded(db,row))
        amount=sum((D(lot['starting_price']) for lot in row.config['lots']),D(0))
        from app.sales.common import digest
        fingerprint=digest({'title':row.title,'owner':str(row.owner_id),'config':row.config})
        from datetime import datetime
        from zoneinfo import ZoneInfo
        cfg=row.config
        def auction_time(value):return datetime.fromisoformat(value).astimezone(ZoneInfo(cfg['timezone'])).strftime('%d %b %Y, %H:%M')
        summary={'title':row.title,'revision':row.revision,'owner':db.get(User,row.owner_id).full_name,
            'source':cfg['source_code'],'receiving_warehouse':cfg['warehouse'],'delivery_address':cfg['delivery_address'],
            'required_delivery_date':cfg['required_on'],'payment_terms':cfg['payment_term'],'payment_days':cfg['payment_term_days'],
            'commercial_terms':cfg['commercial_terms'],'price_basis':cfg['price_basis'],
            'award_rules':cfg.get('award_rules',{'status':'No published evaluation/award policy; revision required before award'}),
            'private_savings_baseline':cfg.get('savings_baseline') or 'Not recorded; negotiated savings will not be reported.',
            'opening':auction_time(cfg['opens_at']),'closing':auction_time(cfg['closes_at']),'timezone':cfg['timezone'],
            'minimum_suppliers':cfg['minimum_suppliers'],'minimum_reduction':str(cfg['minimum_reduction'])+(' %' if cfg['reduction_type']=='percent' else ' INR per lot'),
            'bid_coverage':cfg.get('bid_coverage','Requires rule revision'),'reduction_basis':cfg.get('reduction_basis','Requires rule revision'),
            'interruption_policy':cfg.get('interruption_policy','Requires rule revision'),
            'tie_break':'First server-accepted bid','extension_window_seconds':cfg['extension_window_seconds'],
            'extension_duration_seconds':cfg['extension_duration_seconds'],'maximum_extensions':cfg['maximum_extensions'],
            'lots':[{'name':lot['name'],'starting_price_inr':lot['starting_price'],'specifications':lot['specifications'],
                'products':[{'product':line['product_code']+' · '+line['product'],'quantity':line['quantity'],'uom':line['uom']}
                    for line in cfg['lines'] if line['id'] in lot['source_line_ids']]} for lot in cfg['lots']]}
    elif source=='auto_sourcing_policy':
        if status!='pending_approval':return None
        kind='auto_sourcing_policy';module='srm';permission='auctions.approve'
        owner=row.edited_by;excluded=[row.created_by,row.edited_by,row.buyer_id]
        from app.auto_sourcing.service import approval_summary
        from app.sales.common import digest
        summary=approval_summary(db,row);amount=(row.settings or {}).get('max_auction_value') or 0
        fingerprint=digest({'settings':row.settings,'buyer':str(row.buyer_id),'enabled':row.enabled})
    elif source=='finance':
        if status!='pending_approval':return None
        kind=row.kind if row.kind in TYPES else 'finance';module='finance';permission='finance.approve'
        summary={'kind':row.kind,'reference':row.reference,'net':str(row.net),'tax':str(row.tax),'reason':row.note}
    elif source=='stock':
        if status!='pending_approval' or row.kind not in ('adjustment','cycle-count'):return None
        kind='stock_adjustment';module='wms';permission='wms.adjust.approve'
        product=db.get(master.Product,uuid.UUID(row.data['product_id']))
        amount=abs(D(row.data['quantity_change']))*(product.standard_cost if product else 0)
        fingerprint=str(product.version) if product else None
        summary={k:row.data.get(k) for k in ('quantity_change','bucket')}
        summary['product']=product.name if product else ''
        location=db.get(master.Bin,uuid.UUID(row.data['bin_id']));summary['location']=location.name if location else ''
        summary['valuation_basis']='Absolute variance at current standard cost'
    elif source=='expense':
        if status!='submitted':return None
        module='crm';permission='crm.expenses.approve';summary={'category':row.category,'description':row.description,'date':str(row.expense_date)}
    elif source=='supplier':
        if status!='finance_validated':return None
        kind='supplier_onboarding';module='srm';permission='onboarding.approve'
        owner=row.procurement_by;excluded=[row.procurement_by,row.finance_by]
        summary={k:row.data.get(k) for k in ('business_name','legal_name','gstin','pan')}
    elif source=='rma':
        if status!='pending_approval':return None
        module='service';permission='service.approve'
        case=db.get(service.Case,row.case_id)
        summary={'case':case.code,'customer':db.get(master.Customer,case.customer_id).name,
            'items':[{'product':db.get(master.Product,uuid.UUID(line['product_id'])).name,'quantity':line['quantity'],'uom':line.get('base_uom','')} for line in row.lines]}
    elif source in ('cod','freight'):
        if status!=('unreconciled' if source=='cod' else 'pending'):return None
        module='logistics';permission='logistics.finance';summary={'reference':row.reference}
        if source=='freight':amount=row.amount+row.tax
    elif source=='agreement':
        if status!='pending_approval':return None
        kind='approved_source';module='srm';permission='srm.approve'
        amount=D(row.config['maximum_quantity'])*D(row.config['unit_price']);fingerprint=__import__('app.sales.common',fromlist=['digest']).digest(row.config)
        summary={'agreement':row.name,'supplier':db.get(master.Supplier,row.supplier_id).name,'product':db.get(master.Product,row.product_id).name,**row.config}
    elif source=='migration':
        if status!='in_review':return None
        from app.migration import service as migration,models as migration_models
        from types import SimpleNamespace
        current,_=migration.reconciliation(db,row,SimpleNamespace(company_id=row.company_id))
        excluded.extend([b.created_by for b in db.scalars(select(migration_models.Batch).where(migration_models.Batch.project_id==row.id))])
        excluded.extend([b.committed_by for b in db.scalars(select(migration_models.Batch).where(migration_models.Batch.project_id==row.id))])
        kind='migration_cutover';module='migration';permission='migration.approve';amount=sum((D(str(row.expected.get(k,0))) for k in ('stock_value','ar','ap')),D(0))
        fingerprint=__import__('app.sales.common',fromlist=['digest']).digest(current)
        summary={'name':row.name,'cutover_on':str(row.cutover_on),'reconciliation':current,'reason':'Opening data cutover; current independent reconciliation is mandatory.'}
    elif source=='proposal':
        if status!='pending':return None
        kind='credit_limit' if row.kind=='credit_limit' else 'price';module='sales' if kind=='credit_limit' else 'pricing';permission='sales.credit.manage' if kind=='credit_limit' else 'pricing.manage'
        amount=D(row.after);percent=abs(D(row.after)-D(row.before))/D(row.before)*100 if D(row.before) else D(0)
        target=db.get(PROPOSAL_TARGETS[row.kind][0],row.target_id)
        if not target or target.version!=row.target_version:return None
        territory=getattr(target,'territory_id',None)
        label=getattr(target,'name',None)
        if target and not label:label=db.get(master.Product,target.product_id).name
        summary={'target':label or '', 'change':row.kind,'before':row.before,'proposed':row.after,'reason':row.reason}
    if not territory and getattr(row,'customer_id',None):
        customer=db.get(master.Customer,row.customer_id);territory=customer.territory_id if customer else None
    from app.admin.models import CompanySettings
    settings=db.get(CompanySettings,row.company_id)
    return {'code':getattr(row,'code',source.upper()+'-'+str(row.id)[:8]),'approval_type':kind,'module':module,
        'requested_by':owner,'excluded':[str(v) for v in excluded if v], 'permission':permission,
        'context':{'amount':str(amount or 0),'percentage':str(percent),'territory_id':str(territory) if territory else None,
            'warehouse_id':str(getattr(row,'warehouse_id',None) or (db.get(master.Bin,uuid.UUID(row.data['bin_id'])).warehouse_id if source=='stock' else '')) or None,
            'margin':min((str(line['margin_percent']) for line in summary.get('lines',[]) if line.get('margin_percent') is not None),key=D,default=None),
            'risk':'critical' if source=='credit' and 'customer_blocked' in summary.get('credit',{}).get('reasons',[]) else 'high' if source in ('credit','stock','migration') or percent>10 else 'normal',
            'currency':getattr(row,'currency',settings.currency if settings else 'INR'),'source_fingerprint':fingerprint,'summary':summary}}

def pending(db,company):
    for source,model in MODELS.items():
        states={'quotation':['pending_approval'],'commercial':['draft'],'credit':['confirmed','credit_approved','allocated','picking','packed'],
            'expense':['submitted'],'supplier':['finance_validated'],'cod':['unreconciled'],'freight':['pending'],'proposal':['pending'],'migration':['in_review']}.get(source,['pending_approval'])
        statement=select(model).where(model.company_id==company,model.status.in_(states))
        if source=='commercial':statement=statement.where(model.commercial_status=='pending')
        if source=='credit':statement=statement.where(model.credit_status=='hold')
        for row in db.scalars(statement):
            data=describe(db,source,row)
            if data:yield source,row,data

def execute(db,request,user,decision):
    row=load(db,request.source,request.source_id,user.company_id)
    data=SimpleNamespace(version=row.version,decision=decision.action,note=decision.note,
        reference=decision.reference or decision.note[:200],evidence_reference=decision.reference or decision.note[:200],
        valid_until=decision.valid_until,command_id=decision.command_id,action=decision.action)
    source=request.source
    if source in ('quotation','commercial','credit'):
        from app.sales import documents
        if source=='credit' and decision.action=='reject':
            from app.sales.common import event
            event(db,user,'order.credit_exception_rejected',order=row,note=data.note)
            return
        return {'quotation':documents.approve_quote,'commercial':documents.approve_order,'credit':documents.approve_credit}[source](db,row,data,user)
    if source=='procurement':
        from app.procurement.purchasing import review
        return review(db,row,data,user)
    if source=='auction':
        from app.auctions.service import review
        return review(db,row,data,user)
    if source=='auction_award':
        from app.auctions.awards import review
        return review(db,row,data,user)
    if source=='auto_sourcing_policy':
        from app.auto_sourcing.service import review_policy
        return review_policy(db,row,data,user)
    if source=='finance':
        from app.finance.service import review
        return review(db,row,data,user)
    if source=='stock':
        from app.wms.service import review
        return review(db,row,data,user)
    if source=='expense':
        from app.crm.service import expense_decision
        return expense_decision(db,user,row.id,data)
    if source=='supplier':
        from app.onboarding import service as onboarding_service
        if decision.action=='reject':
            row.status='rejected'
            return onboarding_service.finish(db,row,'rejected',user,data.note)
        if not data.valid_until:fail(422,'supplier_validity','Provide the supplier approval validity date.')
        return onboarding_service.approve(db,row,data,user)
    if source=='rma':
        from app.customer_service import service as cs
        # The service timeline is customer-visible. Internal approval reasoning
        # stays in the central audit trail, not in the public RMA reference.
        data.reference='Central approval '+row.code
        return cs.review(db,db.get(service.Case,row.case_id),data,user)
    if source in ('cod','freight'):
        from app.logistics.service import review
        return review(db,row,data,user)
    if source=='agreement':
        from app.procurement.agreements import validate_live
        if decision.action=='approve':validate_live(db,row,user)
        row.status='approved' if decision.action=='approve' else 'rejected';row.version+=1
        return
    if source=='migration':
        from app.migration import service as migration
        return migration.cutover(db,row,data,user) if decision.action=='approve' else migration.return_project(db,row,data,user)
    if source=='proposal':
        if decision.action=='approve':
            model,field=PROPOSAL_TARGETS[row.kind];target=db.get(model,row.target_id)
            if not target or target.company_id!=user.company_id or target.version!=row.target_version:fail(409,'proposal_stale','The master changed. Submit a new proposal.')
            setattr(target,field,D(row.after));target.version+=1
        row.status='approved' if decision.action=='approve' else 'rejected';row.version+=1

def legacy_output(db,source,row,user):
    if source=='migration':
        from app.migration.service import project_output
        return project_output(db,row,user)
    if source in ('quotation','commercial','credit'):
        from app.sales.documents import quote_output,order_output
        return (quote_output if source=='quotation' else order_output)(db,row,user)
    if source=='procurement':
        from app.procurement.common import output
        return output(db,row,user)
    if source=='finance':
        from app.finance.posting import output
        return output(db,row,user)
    if source=='stock':
        from app.wms.service import output
        return output(row)
    if source=='supplier':
        from app.onboarding.service import output
        return output(db,row,user)
    if source=='rma':
        from app.customer_service.service import output
        return output(db,db.get(service.Case,row.case_id),user)
    if source=='expense':
        from app.crm.service import output,BY_KEY
        return output(db,BY_KEY['expenses'],row,user),'expenses',row.id
    if source in ('cod','freight'):
        from app.logistics import service as ls
        return ls.finance_output(row)
