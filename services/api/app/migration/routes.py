import uuid,csv,io
import json,zipfile
from fastapi import APIRouter,Depends,Request,UploadFile,File,Query
from fastapi.responses import Response
from sqlalchemy import select
from app.api.dependencies import require_permission
from app.db.session import get_db
from app.sales import common as c
from app.wms.routes import shape
from . import models as m,schemas as s,service as v,importer as i
router=APIRouter(prefix='/api/v1/migration',tags=['Data migration'])
read=require_permission('migration.view');manage=require_permission('migration.manage');approve=require_permission('migration.approve')

@router.get('/templates/{resource}.csv')
def template(resource:str,user=Depends(read)):
    if resource not in i.RESOURCES:c.fail(404,'migration_resource','Unknown import resource.')
    if resource in i.OPENINGS:
        fields=['product_code','bin_code','quantity','unit_cost','bucket','note'] if resource=='opening-stock' else ['customer_code' if resource=='opening-ar' else 'supplier_code','reference','issued_on','due_on','amount']
    else:
        from app.admin.schemas import RoleInput,UserInput
        schema=i.BY_KEY[resource].schema if resource in i.BY_KEY else i.PRICING[resource].schema if resource in i.PRICING else i.CRM['prospects'].schema if resource=='prospects' else RoleInput if resource=='roles' else UserInput
        reverse={value:key for key,value in i.ALIASES.items()};reverse.update({'role_ids':'role_codes','permissions':'permission_codes','supplied_category_ids':'supplied_category_codes'})
        fields=[reverse.get(key,key) for key in schema.model_fields if key not in i.SENSITIVE and key!='version']
    out=io.StringIO();csv.writer(out).writerow(['source_key',*fields]);return Response(out.getvalue(),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="{resource}-template.csv"'})

@router.get('/guide')
def guide(user=Depends(read)):
    return {'encoding':'UTF-8 CSV','maximum_rows':2000,'maximum_bytes':10485760,'source_key':'Stable external identifier, unique per resource and company. Identical reruns skip; changed payloads fail.','references':'Use *_code and *_email columns from the template. Import supporting masters first. Internal UUID columns are rejected.','nested_fields':'Addresses, delivery_addresses and contacts use JSON in a quoted CSV cell. Prospect address is plain text.','lists':'Separate role_codes, permission_codes and supplied_category_codes with |.','users':'New users receive unreported random passwords. An authorized administrator sets the password before first login. Existing logins are never overwritten.','opening_stock':'Quantity is in base UOM; unit_cost must match standard_cost. Use one row per product/bin/bucket. Available stock requires a storage bin.','opening_invoices':'One row per party/invoice unpaid balance, with original issued_on and due_on. No historical GST is reclaimed.','cutover':'Independent reviewer; date must be today in company timezone. Company must have no operational transactions and Finance must be inactive. Expected controls must reconcile exactly.'}

@router.get('/demo')
def demo(user=Depends(read),db=Depends(get_db)):
    row=db.scalar(select(m.DemoRun).where((m.DemoRun.created_by==user.id)|(m.DemoRun.company_id==user.company_id)))
    return None if not row else {'company_id':row.company_id,'status':row.status,'manifest':{k:v for k,v in row.manifest.items() if k!='scenario_steps'},'can_download_logins':c.permitted(user,'platform.owner.manage')}

@router.get('/demo/logins')
def logins(user=Depends(require_permission('platform.owner.manage')),db=Depends(get_db)):
    row=db.scalar(select(m.DemoRun).where((m.DemoRun.created_by==user.id)|(m.DemoRun.company_id==user.company_id)))
    if not row:c.fail(404,'demo_unavailable','No demo access file is available to this account.')
    from app.masters.service import cipher,audit
    content=cipher().decrypt(row.credentials_encrypted.encode());audit(db,user,'demo-access','migration.demo.credentials_downloaded','demo-company',row.company_id,after={'dataset_version':row.dataset_version});db.commit()
    return Response(content,media_type='application/json',headers={'Content-Disposition':'attachment; filename="private-demo-logins.json"'})

@router.get('/demo/sample-pack.zip')
def sample_pack(user=Depends(read),db=Depends(get_db)):
    from .dataset import build,csv_bytes
    from datetime import date
    row=db.scalar(select(m.DemoRun).where((m.DemoRun.created_by==user.id)|(m.DemoRun.company_id==user.company_id)))
    day=date.fromisoformat(row.manifest['cutover_on']) if row else date.today();data,images,manifest=build(day);out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as archive:
        for key,rows in data.items():archive.writestr(key+'.csv',csv_bytes(rows))
        archive.writestr('manifest.json',json.dumps(manifest,indent=2));archive.writestr('catalogue-images.json',json.dumps(images,indent=2))
    return Response(out.getvalue(),media_type='application/zip',headers={'Content-Disposition':'attachment; filename="nexahoreca-india-sample-pack.zip"'})

@router.get('/catalog')
def catalog(user=Depends(read),db=Depends(get_db)):
    from app.admin.models import CompanySettings
    settings=db.get(CompanySettings,user.company_id)
    return {'company_today':str(c.today(db,user)),'company_timezone':settings.timezone if settings else 'Asia/Kolkata',
        'resources':[{'key':key,'can_import':c.permitted(user,i.permission(key)),'schema':shape(i.BY_KEY[key].schema) if key in i.BY_KEY else shape(i.PRICING[key].schema) if key in i.PRICING else {}} for key in i.RESOURCES],'project_schema':shape(s.CreateProject),'can_manage':c.permitted(user,'migration.manage'),'can_approve':c.permitted(user,'migration.approve')}

@router.get('/projects')
def projects(user=Depends(read),db=Depends(get_db)):
    return [v.project_output(db,row,user) for row in db.scalars(select(m.Project).where(m.Project.company_id==user.company_id).order_by(m.Project.created_at.desc()))]

@router.post('/projects')
def create(data:s.CreateProject,request:Request,user=Depends(manage),db=Depends(get_db)):
    return c.command(db,user,request.state.request_id,'migration.create',data,lambda:v.create_project(db,data,user))

@router.put('/projects/{ident}')
def update(ident:uuid.UUID,data:s.UpdateProject,request:Request,user=Depends(manage),db=Depends(get_db)):
    return c.command(db,user,request.state.request_id,'migration.update.'+str(ident),data,lambda:v.update_project(db,v.own(db,m.Project,ident,user),data,user))

@router.get('/projects/{ident}/report')
def report(ident:uuid.UUID,user=Depends(read),db=Depends(get_db)):
    project=v.own(db,m.Project,ident,user)
    return project.report if project.status=='completed' else v.reconciliation(db,project,user)[0]

@router.post('/projects/{ident}/preview/{resource}')
async def preview(ident:uuid.UUID,resource:str,request:Request,file:UploadFile=File(...),user=Depends(manage),db=Depends(get_db)):
    content=await file.read(10*1024*1024+1)
    c.lock(db,user);result=v.preview(db,v.own(db,m.Project,ident,user),resource,content,(file.filename or 'import.csv').replace('\\','/').split('/')[-1],user,request.state.request_id);db.commit();return result

@router.get('/batches/{ident}')
def batch(ident:uuid.UUID,user=Depends(read),db=Depends(get_db)):return v.batch_output(v.own(db,m.Batch,ident,user),True)

@router.get('/batches/{ident}/report.csv')
def batch_report(ident:uuid.UUID,user=Depends(read),db=Depends(get_db)):
    row=v.own(db,m.Batch,ident,user);out=io.StringIO();writer=csv.writer(out);writer.writerow(['line','source_key','status','message','target_id'])
    for item in row.rows:
        writer.writerow([safe(item.get(k,'')) for k in ['line','source_key','status','message','target_id']])
    return Response(out.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="migration-validation.csv"'})

def safe(value):
    text=str(value)
    return "'"+text if text[:1] in ('=','+','-','@','\t','\r') else text

@router.post('/batches/{ident}/{action}')
def batch_action(ident:uuid.UUID,action:str,data:s.Commit,request:Request,user=Depends(manage),db=Depends(get_db)):
    if action not in ('commit','withdraw'):c.fail(404,'migration_action','Unknown batch action.')
    return c.command(db,user,request.state.request_id,'migration.batch.'+action+'.'+str(ident),data,lambda:(v.commit_batch(db,v.own(db,m.Batch,ident,user),data,user,request.state.request_id) if action=='commit' else v.withdraw(db,v.own(db,m.Batch,ident,user),data,user)))

def project_action(ident,action,data,request,user,db):
    method={'submit':v.submit,'return':v.return_project,'abandon':v.abandon,'approve':v.cutover}.get(action)
    if not method:c.fail(404,'migration_action','Unknown project action.')
    return c.command(db,user,request.state.request_id,'migration.project.'+action+'.'+str(ident),data,lambda:method(db,v.own(db,m.Project,ident,user),data,user))

@router.post('/projects/{ident}/approve')
def cutover(ident:uuid.UUID,data:s.Decision,request:Request,user=Depends(approve),db=Depends(get_db)):return project_action(ident,'approve',data,request,user,db)

@router.post('/projects/{ident}/{action}')
def action(ident:uuid.UUID,action:str,data:s.Decision,request:Request,user=Depends(manage),db=Depends(get_db)):
    if action=='approve':c.fail(403,'migration_approval','Approval requires migration.approve.')
    return project_action(ident,action,data,request,user,db)
