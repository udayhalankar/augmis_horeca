"""Process-specific view of the shared inbox plus linked specialist reviews."""
from sqlalchemy import select
from app.sales import common as c
from app.db.models import utcnow
from . import models as m,service as v

def build(db,user,process='',page=1):
    rows=[]
    for row in db.scalars(select(m.Request).where(m.Request.company_id==user.company_id,m.Request.status.in_(v.ACTIVE))):
        if not v.visible(row,user):continue
        ctx=row.context
        rows.append({'id':str(row.id),'process':row.approval_type,'module':row.module,'reference':row.code,'stage':row.status,'level':row.level+1,'amount':ctx['amount'],'currency':ctx['currency'],'reason':ctx.get('summary',{}),'source_path':'/approvals?request='+str(row.id),'requester_id':str(row.requested_by or ''),'due_at':row.due_at,'can_decide':bool(row.status=='pending' and v.authority(db,row,user)),'review_basis':'Common approval route; maker/checker, frozen source version and source permission enforced.'})
    if c.permitted(user,'onboarding.view'):
        from app.onboarding import models as onboarding
        for row in db.scalars(select(onboarding.Application).where(onboarding.Application.company_id==user.company_id,onboarding.Application.status.in_(['submitted','procurement_reviewed']))):
            stages=[('supplier_documents','Document verification','onboarding.verify'),('supplier_procurement','Procurement review','onboarding.procurement')] if row.status=='submitted' else [('supplier_finance','Finance validation','onboarding.finance')]
            for process_key,label,permission in stages:
                if not c.permitted(user,permission):continue
                rows.append({'id':str(row.id)+':'+process_key,'process':process_key,'module':'srm','reference':row.code,'stage':label,'source_path':'/onboarding','due_at':None,'can_decide':False,'review_basis':'Open the supplier application for independent specialist evidence checks. Bank evidence stays in its restricted workflow.'})
    if c.permitted(user,'srm.invoice.match'):
        from app.procurement.models import Document
        for row in db.scalars(select(Document).where(Document.company_id==user.company_id,Document.kind=='invoice',Document.status.in_(['received','held']))):
            rows.append({'id':str(row.id),'process':'supplier_match','module':'srm','reference':row.code,'stage':row.data.get('match_status','unchecked'),'amount':row.total_amount,'currency':row.currency,'source_path':'/procurement/purchasing?section=invoices&reference='+row.code,'due_at':row.due_on,'can_decide':False,'review_basis':'Resolve PO/GRN/invoice evidence in Purchasing; this queue does not authorize payment.'})
    counts={key:sum(r['process']==key for r in rows) for key in sorted({r['process'] for r in rows})}
    if process:rows=[r for r in rows if r['process']==process]
    rows.sort(key=lambda r:(str(r.get('due_at') or '9999'),r['reference'],r['id']))
    return c.encode({'processes':counts,'items':rows[(page-1)*25:page*25],'total':len(rows),'page':page,'page_size':25,'as_of':utcnow()})
