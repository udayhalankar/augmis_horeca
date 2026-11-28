"""Independently approved repeat-purchase sources; canonical PR/PO remain demand."""
import uuid
from datetime import date
from decimal import Decimal as D
from fastapi import APIRouter,Depends,Request,Query
from pydantic import Field,model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.dependencies import require_permission
from app.db.session import get_db
from app.core.security import fail
from app.masters import models as master
from app.masters.schemas import Input
from app.sales import common as c
from app.masters.service import company_record,check_version
from . import models as m,common as p
from .schemas import Command,Version

class AgreementInput(Command):
    name:str=Field(min_length=3,max_length=200)
    supplier_id:uuid.UUID=Field(json_schema_extra={'reference':'srm-suppliers'})
    product_id:uuid.UUID=Field(json_schema_extra={'reference':'products'})
    warehouse_id:uuid.UUID=Field(json_schema_extra={'reference':'warehouses'})
    payment_term_id:uuid.UUID=Field(json_schema_extra={'reference':'payment-terms'})
    starts_on:date
    ends_on:date
    maximum_quantity:D=Field(gt=0,le=999999999,decimal_places=4,description='Maximum base UOM quantity across all non-cancelled POs.')
    unit_price:D=Field(gt=0,le=999999999,decimal_places=4,description='Price per base UOM; fixed on independent source approval.')
    tax_rate:D=Field(ge=0,le=100,decimal_places=4)
    @model_validator(mode='after')
    def dates(self):
        if self.starts_on>self.ends_on:raise ValueError('Source validity end must follow start.')
        if len(self.note.strip())<5:raise ValueError('Record the commercial agreement evidence/reason.')
        return self

class CallOff(Command):
    agreement_id:uuid.UUID
    requisition_id:uuid.UUID=Field(json_schema_extra={'reference':'srm-requisitions'})
    requisition_version:int=Field(ge=1)

def validate_live(db,row,user):
    p.supplier(db,row.supplier_id,user,new_business=True);product=p.product(db,row.product_id,user)
    warehouse=company_record(db,master.Warehouse,row.warehouse_id,user.company_id)
    if not warehouse.is_active:fail(409,'agreement_warehouse','The source warehouse is inactive.')
    p.precision(db,db.get(master.Uom,product.uom_id),D(row.config['maximum_quantity']))
    if product.item_type!='stock_goods':fail(422,'agreement_item','Approved repeat sources currently support canonical stock goods.')
    if str(product.uom_id)!=row.config['base_uom_id']:fail(409,'agreement_uom_changed','The source base UOM changed; approve a new source agreement.')
    term=company_record(db,master.PaymentTerm,uuid.UUID(row.config['payment_term_id']),user.company_id)
    if not term.is_active:fail(409,'agreement_terms','The source payment terms are inactive.')
    return product

def output(db,row):
    pos=[r for r in db.scalars(select(m.Document).where(m.Document.company_id==row.company_id,m.Document.kind=='po')) if r.data.get('approved_source_id')==str(row.id)]
    consumed=sum((line.base_quantity for po in pos if po.status not in p.VOID for line in p.rows(db,po)),D(0))
    return c.encode({'id':row.id,'name':row.name,'supplier':db.get(master.Supplier,row.supplier_id).name,'product':db.get(master.Product,row.product_id).name,'warehouse':db.get(master.Warehouse,row.warehouse_id).name,'status':row.status,'version':row.version,'config':row.config,'ordered_quantity':consumed,'remaining_quantity':max(D(0),D(row.config['maximum_quantity'])-consumed),'purchase_orders':[{'id':po.id,'reference':po.code,'status':po.status} for po in pos]})

def create(db,data,user):
    product=p.product(db,data.product_id,user);p.supplier(db,data.supplier_id,user,new_business=True)
    company_record(db,master.Warehouse,data.warehouse_id,user.company_id)
    cfg=data.model_dump(mode='json',exclude={'command_id','supplier_id','product_id','warehouse_id','name'})
    cfg['base_uom_id']=str(product.uom_id)
    row=m.SourceAgreement(company_id=user.company_id,name=data.name,supplier_id=data.supplier_id,product_id=data.product_id,warehouse_id=data.warehouse_id,created_by=user.id,config=cfg)
    validate_live(db,row,user);db.add(row);db.flush()
    from app.approvals.service import ensure
    ensure(db,'agreement',row)
    return output(db,row)

def call_off(db,data,user):
    row=company_record(db,m.SourceAgreement,data.agreement_id,user.company_id)
    if row.status!='approved' or not row.config['starts_on']<=p.day(db,user).isoformat()<=row.config['ends_on']:fail(409,'agreement_inactive','Use an independently approved source within its validity period.')
    product=validate_live(db,row,user);req=p.doc(db,data.requisition_id,user,'requisition');check_version(req,data.requisition_version)
    if req.status!='approved' or req.warehouse_id!=row.warehouse_id:fail(409,'agreement_requisition','Use an approved requisition for this source warehouse.')
    lines=p.rows(db,req)
    if len(lines)!=1 or lines[0].product_id!=row.product_id:fail(422,'agreement_coverage','This source must cover the complete single-product approved requisition.')
    if any(r.status not in p.VOID for r in p.children(db,req,'rfq')) or any(r.status not in p.VOID for r in p.children(db,req,'po')):fail(409,'requisition_claimed','This requisition already has a sourcing or purchase commitment.')
    from app.auctions.service import active_for
    if active_for(db,req.id):fail(409,'requisition_auction','Resolve the linked auction before repeat purchasing.')
    src=lines[0];remaining=D(output(db,row)['remaining_quantity'])
    if src.base_quantity>remaining:fail(409,'agreement_limit','This call-off exceeds independently authorized source quantity.')
    po=p.new(db,user,'po',data,parent=req,supplier_id=row.supplier_id,reference=row.name,external_key='source-pr:'+str(req.id))
    term=db.get(master.PaymentTerm,uuid.UUID(row.config['payment_term_id']));warehouse=db.get(master.Warehouse,row.warehouse_id);supplier=db.get(master.Supplier,row.supplier_id)
    po.due_on=req.due_on
    if not po.due_on or po.due_on.isoformat()>row.config['ends_on']:fail(409,'agreement_delivery_date','Requisition delivery must fall within source validity.')
    line=p.line(db,user,po,product,db.get(master.Uom,product.uom_id),src.base_quantity,D(1),source=src,unit_price=D(row.config['unit_price']),tax=D(row.config['tax_rate']))
    line.data={**line.data,'approved_source_pr_line_id':str(src.id)}
    po.total_amount=line.net_amount+line.tax_amount
    company=p.settings(db,user)
    po.data={'approved_source_id':str(row.id),'approved_source_version':row.version,'valid_until':row.config['ends_on'],'payment_term_id':str(term.id),'payment_term_name':term.name,'payment_term_days':term.days,'freight':'0','other_charges':'0','charges_tax_rate':'0','charges_tax':'0','net_amount':str(line.net_amount),'tax_amount':str(line.tax_amount),'landed_cost':str(po.total_amount),'supplier_snapshot':{'code':supplier.code,'name':supplier.name,'legal_name':supplier.legal_name,'gstin':supplier.gstin,'address':supplier.address},'warehouse_name':warehouse.name,'ship_to':warehouse.address,'company_snapshot':{'name':company.legal_name or user.company.name,'gstin':company.gstin,'address':company.address,'email':company.email,'phone':company.phone}}
    return p.finish(db,po,user,'po.created',data)

router=APIRouter(prefix='/api/v1/srm/agreements',tags=['Approved repeat purchase sources'],dependencies=[Depends(require_permission('srm.internal'))])
@router.get('/catalog')
def catalog(user=Depends(require_permission('srm.internal'))):
    from .routes import shape
    return {'can_manage':c.permitted(user,'srm.write'),'create_schema':shape(AgreementInput),'call_off_schema':shape(CallOff)}
@router.get('')
def listing(q:str=Query(default='',max_length=100),page:int=Query(default=1,ge=1),user=Depends(require_permission('srm.internal')),db:Session=Depends(get_db)):
    rows=list(db.scalars(select(m.SourceAgreement).where(m.SourceAgreement.company_id==user.company_id,m.SourceAgreement.name.icontains(q,autoescape=True)).order_by(m.SourceAgreement.created_at.desc(),m.SourceAgreement.id)))
    return {'items':[output(db,row) for row in rows[(page-1)*25:page*25]],'total':len(rows),'page':page,'page_size':25}
@router.post('')
def save(data:AgreementInput,request:Request,user=Depends(require_permission('srm.write')),db:Session=Depends(get_db)):
    return c.command(db,user,request.state.request_id,'srm.source.create',data,lambda:create(db,data,user))
@router.post('/call-off')
def purchase(data:CallOff,request:Request,user=Depends(require_permission('srm.write')),db:Session=Depends(get_db)):
    return c.command(db,user,request.state.request_id,'srm.source.call-off',data,lambda:call_off(db,data,user))


@router.post('/{ident}/withdraw')
def withdraw(ident:uuid.UUID,data:Version,request:Request,user=Depends(require_permission('srm.approve')),db:Session=Depends(get_db)):
    def execute():
        row=company_record(db,m.SourceAgreement,ident,user.company_id);check_version(row,data.version)
        if row.status!='approved' or len(data.note.strip())<5:fail(409,'source_withdrawal','Withdraw an approved source with a recorded reason. Existing approved POs remain separate commitments.')
        row.status='withdrawn';row.version+=1;db.flush()
        from app.masters.service import audit
        audit(db,user,request.state.request_id,'sourcing.agreement.withdrawn','procurement_source_agreements',row.id,{'status':'approved'},{'status':row.status,'reason':data.note})
        return output(db,row)
    return c.command(db,user,request.state.request_id,'srm.source.withdraw.'+str(ident),data,execute)
