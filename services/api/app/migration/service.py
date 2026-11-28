import uuid,hashlib
from datetime import date
from decimal import Decimal as D
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select,func
from sqlalchemy.exc import IntegrityError
from app.core.security import fail
from app.db.models import User,utcnow
from app.sales import common as c,models as sales
from app.masters import models as master,service as ms
from app.admin.models import CompanySettings
from app.finance import models as finance,posting as f,service as fv
from . import models as m,importer as i

ZERO=D(0)
def own(db,model,ident,user):return ms.company_record(db,model,ident,user.company_id)
def event(db,user,kind,project=None,batch=None,data=None):
    db.add(m.Event(company_id=user.company_id,actor_id=user.id,project_id=project.id if project else None,batch_id=batch.id if batch else None,kind=kind,data=c.encode(data or {})));db.flush()
def opening_in_progress(db,company_id):
    return db.scalar(select(m.Project.id).where(m.Project.company_id==company_id,m.Project.status.in_(['draft','in_review'])).limit(1)) is not None

def guard(db,user,key):
    if key.startswith(('migration.','srm.access','commerce.settings','commerce.media','commerce.access')):return
    if key.startswith(('approvals.decision','approvals.proposal','service.','sales.','order.','quotation.','quote.','crm.orders','commerce.cart','commerce.checkout','commerce.orders','wms.','srm.','finance.','logistics.','business_events.','auctions.')) and opening_in_progress(db,user.company_id):fail(409,'migration_in_progress','Opening migration is in progress. Reconcile and approve cutover before operational transactions begin.')
def draft(project):
    if project.status!='draft':fail(409,'migration_project_locked','Only a draft migration can change. Return it for correction before changing data.')
def create_project(db,data,user):
    settings=db.get(CompanySettings,user.company_id)
    if not settings or settings.currency!='INR' or settings.tax_rounding_places!=2:fail(422,'migration_company_setup','Configure company settings with INR and two decimal places before migration.')
    if db.get(finance.Control,user.company_id):fail(409,'migration_finance_active','Opening migration must precede Finance activation. Use the normal audited workflows for an active company.')
    if db.scalar(select(m.Project.id).where(m.Project.company_id==user.company_id,m.Project.status.in_(['draft','in_review','completed']))):fail(409,'migration_project_exists','This company already has an active or completed opening migration.')
    row=m.Project(company_id=user.company_id,name=data.name,reference=data.reference,cutover_on=data.cutover_on,created_by=user.id,expected=c.encode(data.expected),status='draft',version=1)
    db.add(row);db.flush();event(db,user,'project.created',row,data={'reference':data.reference,'expected':row.expected});return project_output(db,row,user)
def update_project(db,row,data,user):
    draft(row);ms.check_version(row,data.version)
    before={'name':row.name,'cutover_on':row.cutover_on,'expected':row.expected}
    row.name=data.name;row.reference=data.reference;row.cutover_on=data.cutover_on;row.expected=c.encode(data.expected);row.version+=1
    event(db,user,'project.updated',row,data={'before':before,'after':{'expected':row.expected,'cutover_on':row.cutover_on}});return project_output(db,row,user)
def batch_output(row,details=False):
    return c.encode({k:getattr(row,k) for k in ('id','project_id','resource','filename','sha256','status','version','created_at','created_by','committed_by','report')}|({'rows':row.rows} if details else {}))
def project_output(db,row,user):
    return c.encode({k:getattr(row,k) for k in ('id','name','reference','cutover_on','status','version','expected','report','created_at','created_by','approved_by','approved_at')}|{'batches':[batch_output(b) for b in db.scalars(select(m.Batch).where(m.Batch.company_id==user.company_id,m.Batch.project_id==row.id).order_by(m.Batch.created_at,m.Batch.id))],'history':[{'kind':e.kind,'data':e.data,'at':e.created_at} for e in db.scalars(select(m.Event).where(m.Event.company_id==user.company_id,m.Event.project_id==row.id).order_by(m.Event.created_at,m.Event.id))]})
def source_key(raw):
    value=str(raw.get('source_key','')).strip()
    if not value or len(value)>200:fail(422,'migration_source_key','Each row needs a stable source_key of 1–200 characters.')
    return value

def inspect(db,resource,rows,user,request_id,commit=False,batch=None):
    results=[];seen=set();transaction=db.begin_nested()
    try:
        for number,raw in enumerate(rows,2):
            point=db.begin_nested()
            try:
                key=source_key(raw)
                if key in seen:fail(422,'migration_duplicate_source','Duplicate source_key within this file.')
                seen.add(key);digest=c.digest(raw)
                previous=db.scalar(select(m.Link).where(m.Link.company_id==user.company_id,m.Link.resource==resource,m.Link.external_id==key))
                if previous:
                    if previous.fingerprint!=digest:fail(409,'migration_changed_source','This source_key was already imported with different values. Correct its target using the audited business form.')
                    result={'line':number,'source_key':key,'status':'skipped','target_id':str(previous.target_id),'raw':raw}
                else:
                    ident,details=i.apply(db,resource,raw,user,request_id)
                    result={'line':number,'source_key':key,'status':'valid','details':details,'raw':raw,**({'target_id':str(ident)} if ident else {})}
                    if commit and resource not in i.OPENINGS:db.add(m.Link(company_id=user.company_id,batch_id=batch.id,resource=resource,external_id=key,fingerprint=digest,target_id=ident))
                db.flush();point.commit();results.append(result)
            except (HTTPException,ValidationError,ValueError,ArithmeticError,IntegrityError) as exc:
                point.rollback()
                message='A conflicting record or duplicate business code exists.' if isinstance(exc,IntegrityError) else i.issue(exc)
                results.append({'line':number,'source_key':str(raw.get('source_key','')),'status':'error','message':message,'raw':raw})
        if commit:
            if any(r['status']=='error' for r in results):transaction.rollback();return results
            transaction.commit()
        else:transaction.rollback()
    except Exception:
        transaction.rollback();raise
    return results

def summary(rows):
    return {'rows':len(rows),'valid':sum(r['status']=='valid' for r in rows),'errors':sum(r['status']=='error' for r in rows),'skipped':sum(r['status']=='skipped' for r in rows),'committable':not any(r['status']=='error' for r in rows)}
def preview(db,project,resource,content,filename,user,request_id):
    draft(project);i.authorize(resource,user);rows=i.parse_csv(content);sha=hashlib.sha256(content).hexdigest()
    old=db.scalar(select(m.Batch).where(m.Batch.company_id==user.company_id,m.Batch.project_id==project.id,m.Batch.resource==resource,m.Batch.sha256==sha))
    if old:return batch_output(old,True)
    results=inspect(db,resource,rows,user,request_id)
    row=m.Batch(company_id=user.company_id,project_id=project.id,resource=resource,filename=filename[:200],sha256=sha,created_by=user.id,rows=results,report=summary(results),status='preview',version=1)
    db.add(row);db.flush();project.version+=1;event(db,user,'batch.previewed',project,row,{'sha256':sha,'summary':row.report});return batch_output(row,True)
def commit_batch(db,row,data,user,request_id):
    project=own(db,m.Project,row.project_id,user);draft(project);ms.check_version(row,data.version);i.authorize(row.resource,user)
    if row.status!='preview':fail(409,'migration_batch_state','Only a preview batch can be committed; an existing import cannot run twice.')
    results=inspect(db,row.resource,[r['raw'] for r in row.rows],user,request_id,True,row)
    if any(r['status']=='error' for r in results):fail(409,'migration_revalidation_failed','Data changed or validation failed. Upload a corrected file and preview again.')
    row.rows=results;row.report=summary(results);row.status='staged' if row.resource in i.OPENINGS else 'committed';row.committed_by=user.id;row.version+=1;project.version+=1
    event(db,user,'batch.'+row.status,project,row,row.report);return batch_output(row,True)
def withdraw(db,row,data,user):
    project=own(db,m.Project,row.project_id,user);draft(project);ms.check_version(row,data.version)
    if row.status not in ('preview','staged'):fail(409,'migration_batch_committed','Committed masters cannot be deleted. Use their audited edit/deactivate forms.')
    row.status='withdrawn';row.version+=1;project.version+=1;event(db,user,'batch.withdrawn',project,row,{'note':data.note});return batch_output(row,True)

def clean_company(db,user):
    from app.wms.models import Ledger
    from app.procurement.models import Document
    issues=[]
    for model,label in [(sales.SalesOrder,'Sales Orders'),(sales.Quotation,'quotations'),(sales.CreditPosition,'legacy credit snapshots'),(Ledger,'inventory ledger entries'),(Document,'procurement documents'),(finance.Document,'Finance documents')]:
        count=db.scalar(select(func.count()).select_from(model).where(model.company_id==user.company_id))
        if count:issues.append(f'{count} existing {label}; opening cutover needs a company without prior operational/financial transactions.')
    from app.business_events.models import Delivery
    if db.scalar(select(Delivery.id).where(Delivery.company_id==user.company_id,Delivery.status.in_(['pending','processing','blocked','retry','dead_letter'])).limit(1)):
        issues.append('Unfinished operational business events exist; opening cutover requires a company without pending operational handoffs.')
    if db.get(finance.Control,user.company_id):issues.append('Finance is already active.')
    return issues

def reconciliation(db,project,user):
    totals={'stock_quantity':ZERO,'stock_value':ZERO,'ar':ZERO,'ap':ZERO};issues=[];items=[];keys=set();business=set();by_uom={}
    settings=db.get(CompanySettings,user.company_id)
    if not settings or settings.currency!='INR' or settings.tax_rounding_places!=2:issues.append('This migration requires INR company settings and two monetary decimal places.')
    batches=list(db.scalars(select(m.Batch).where(m.Batch.company_id==user.company_id,m.Batch.project_id==project.id,m.Batch.status!='withdrawn')))
    if any(b.status=='preview' for b in batches):issues.append('Commit or withdraw all preview batches before cutover.')
    for b in batches:
        if b.resource not in i.OPENINGS or b.status!='staged':continue
        for r in b.rows:
            if r['status']=='skipped':continue
            try:
                key=(b.resource,source_key(r['raw']))
                if key in keys:fail(422,'migration_duplicate_opening','An opening source_key occurs in more than one staged batch.')
                keys.add(key);data=i.opening(db,b.resource,i.resolve(db,b.resource,r['raw'],user),user)
                if b.resource=='opening-stock':
                    identity=(b.resource,data['product_id'],data['bin_id'],data['bucket']);totals['stock_quantity']+=D(data['quantity']);totals['stock_value']+=D(data['value'])
                    product=own(db,master.Product,uuid.UUID(data['product_id']),user);uom=own(db,master.Uom,product.uom_id,user);by_uom[uom.code]=by_uom.get(uom.code,ZERO)+D(data['quantity'])
                else:
                    party=data.get('customer_id') or data.get('supplier_id');identity=(b.resource,party,str(data['reference']).strip().casefold())
                    if date.fromisoformat(data['issued_on'])>project.cutover_on:fail(422,'migration_invoice_date','Original opening invoice date cannot be after cutover.')
                    totals['ar' if b.resource=='opening-ar' else 'ap']+=D(data['amount'])
                if identity in business:fail(422,'migration_duplicate_business','Duplicate opening SKU/bin/state or party/invoice reference. Consolidate the source data.')
                business.add(identity);items.append({'batch':b,'row':r,'data':data})
            except (HTTPException,ValueError,ArithmeticError) as exc:issues.append(f"{b.filename} line {r['line']}: {i.issue(exc)}")
    differences={k:totals[k]-D(project.expected.get(k,0)) for k in totals}
    if any(differences.values()):issues.append('Imported opening totals do not match the independently supplied control totals.')
    issues+=clean_company(db,user)
    return c.encode({'totals':totals,'expected':project.expected,'differences':differences,'stock_by_base_uom':by_uom,'opening_rows':len(items),'issues':issues,'ready':not issues}),items

def submit(db,row,data,user):
    draft(row);ms.check_version(row,data.version);report,_=reconciliation(db,row,user)
    if not report['ready']:fail(409,'migration_not_reconciled','Resolve validation/reconciliation issues before submitting for independent review.')
    row.report=report;row.status='in_review';row.version+=1;event(db,user,'project.submitted',row,data=report);return project_output(db,row,user)
def return_project(db,row,data,user):
    ms.check_version(row,data.version)
    if row.status!='in_review' or not data.note:fail(409,'migration_return','Return a project under review with the reason for correction.')
    row.status='draft';row.version+=1;event(db,user,'project.returned',row,data={'note':data.note});return project_output(db,row,user)
def abandon(db,row,data,user):
    draft(row);ms.check_version(row,data.version)
    if not data.note:fail(422,'migration_reason','Record why this opening migration is being abandoned.')
    row.status='abandoned';row.version+=1;event(db,user,'project.abandoned',row,data={'note':data.note,'masters_retained':True});return project_output(db,row,user)

@__import__('app.approvals.service',fromlist=['bridge']).bridge('migration')
def cutover(db,row,data,user):
    ms.check_version(row,data.version)
    if row.status!='in_review':fail(409,'migration_cutover_state','Submit the reconciled project before cutover.')
    if row.created_by==user.id or db.scalar(select(m.Batch.id).where(m.Batch.project_id==row.id,m.Batch.company_id==user.company_id,m.Batch.resource.in_(i.OPENINGS),m.Batch.status=='staged',(m.Batch.created_by==user.id)|(m.Batch.committed_by==user.id))):fail(403,'migration_independent_review','A different authorized reviewer must approve the project and its opening batches.')
    if row.cutover_on!=c.today(db,user):fail(409,'migration_cutover_date','Approve cutover on its stated date in the company timezone.')
    report,items=reconciliation(db,row,user)
    if not report['ready']:fail(409,'migration_changed','Reconciliation changed. Return for correction and submit again.')
    from app.wms import service as w,schemas as ws,models as wm
    maker=own(db,User,row.created_by,user)
    for item in items:
        if item['batch'].resource!='opening-stock':continue
        d=item['data'];op=w.request_adjustment(db,ws.Adjustment(command_id=uuid.uuid4(),product_id=d['product_id'],bin_id=d['bin_id'],bucket=d['bucket'],quantity_change=d['quantity'],note='Opening migration '+row.reference),maker)
        operation=own(db,wm.Operation,uuid.UUID(op['id']),user)
        # Cutover has its own independent migration authority and reconciliation;
        # these opening postings are not ordinary operational stock exceptions.
        w.review.__wrapped__(db,operation,ws.Decision(command_id=uuid.uuid4(),version=operation.version,decision='approve',note='Independently reconciled opening migration '+data.reference),user)
        db.add(m.Link(company_id=user.company_id,batch_id=item['batch'].id,resource='opening-stock',external_id=item['row']['source_key'],fingerprint=c.digest(item['row']['raw']),target_id=operation.id))
    from app.finance.schemas import Activate
    fv.activate(db,Activate(command_id=uuid.uuid4(),reference='Migration cutover '+row.reference),user)
    for item in items:
        resource=item['batch'].resource
        if resource=='opening-stock':continue
        d=item['data'];kind='opening_ar' if resource=='opening-ar' else 'opening_ap';party='customer_id' if kind=='opening_ar' else 'supplier_id'
        doc=f.new(db,maker,kind,row.cutover_on,**{party:uuid.UUID(d[party])},amount=D(d['amount']),net=D(d['amount']),due_on=date.fromisoformat(d['due_on']),reference=d['reference'],source_kind='migration_'+kind,source_key='migration:'+str(row.id)+':'+c.digest({'resource':resource,'key':item['row']['source_key']}),reviewed_by=user.id,data={'migration_project_id':str(row.id),'original_invoice_date':d['issued_on'],'original_invoice_reference':d['reference'],'opening_reference':row.reference,'historical_tax_reclaimed':False})
        fv.post(db,doc,user);db.add(m.Link(company_id=user.company_id,batch_id=item['batch'].id,resource=resource,external_id=item['row']['source_key'],fingerprint=c.digest(item['row']['raw']),target_id=doc.id))
    db.flush()
    actual={'stock_value':f.balance(db,user,'STOCK'),'ar':f.balance(db,user,'AR'),'ap':-f.balance(db,user,'AP')}
    if any(actual[k]!=D(report['totals'][k]) for k in actual):fail(409,'migration_posting_reconciliation','Posted opening ledgers do not reconcile; cutover has been rolled back.')
    for batch in db.scalars(select(m.Batch).where(m.Batch.project_id==row.id,m.Batch.company_id==user.company_id,m.Batch.status=='staged')):batch.status='posted';batch.version+=1
    final_report={**report,'posted':c.encode(actual),'trial_balance_difference':str(sum((f.balance(db,user,code) for code in f.NAMES),ZERO))}
    row.report=final_report;row.status='completed';row.approved_by=user.id;row.approved_at=utcnow();row.version+=1
    event(db,user,'project.completed',row,data={'reference':data.reference,'report':row.report});return project_output(db,row,user)
