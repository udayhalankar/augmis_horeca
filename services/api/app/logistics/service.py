"""All writes run inside the shared company lock and idempotent command receipt."""
import hashlib
import uuid
from datetime import date, timezone
from decimal import Decimal as D
from sqlalchemy import select, or_, func
from app.core.security import fail
from app.db.models import User, utcnow
from app.masters import models as master
from app.masters.service import allocate_number, check_version, cipher, company_record
from app.crm.models import CustomerLocation
from app.crm.service import distance
from app.sales import common as c, models as sales
from app.wms import service as w, models as stock, schemas as ws
from . import models as m

ZERO = D(0)
TERMINAL = {'delivered','partial','failed','returned','partial_returned','cancelled'}

def owned(db, model, ident, user): return company_record(db, model, ident, user.company_id)
def internal(user): return c.permitted(user, 'logistics.all.view')
def manage(user): return c.permitted(user, 'logistics.manage')

def driver(db, user):
    rows = list(db.scalars(select(master.Driver).where(master.Driver.company_id == user.company_id, master.Driver.user_id == user.id, master.Driver.is_active)))
    if len(rows) != 1: fail(403, 'driver_link_required', 'Ask Logistics to link this login to exactly one active Driver Master.')
    return rows[0]

def run_query(db, user):
    stmt = select(m.Run).where(m.Run.company_id == user.company_id)
    return stmt if internal(user) else stmt.where(m.Run.driver_id == driver(db, user).id)

def run(db, ident, user):
    row = db.scalar(run_query(db,user).where(m.Run.id == ident))
    if not row: fail(404,'run_unavailable','This delivery run is unavailable.')
    return row

def delivery(db, ident, user):
    row = owned(db,m.Delivery,ident,user)
    if not internal(user):
        if not row.run_id: fail(404,'delivery_unavailable','This delivery is unavailable.')
        run(db,row.run_id,user)
    return row

def execute_access(db, row, user):
    r = owned(db,m.Run,row.run_id,user) if isinstance(row,m.Delivery) and row.run_id else row
    if not isinstance(r,m.Run) or (not manage(user) and r.driver_id != driver(db,user).id):
        fail(403,'driver_assignment','Only the assigned driver or logistics manager can execute this run.')
    if r.status != 'started': fail(409,'run_not_started','Start this delivery run first.')
    return r

def event(db,user,kind,row=None,r=None,data=None):
    ev = m.Event(company_id=user.company_id, actor_id=user.id, kind=kind,
        event_key=f'{kind}:{uuid.uuid4()}', delivery_id=row.id if row else None,
        run_id=r.id if r else row.run_id if row else None, data=c.encode(data or {}))
    db.add(ev); db.flush()
    if row and (kind=='delivery.completed' or kind=='delivery.exception' and (data or {}).get('outcome')=='partial'):
        from app.business_events.service import emit
        emit(db,user,'delivery.completed' if kind=='delivery.completed' else 'delivery.partial','delivery',row.id,
            {'reference':row.code,'pod_id':str(data['pod_id']),'order_id':str(row.order_id)},'delivery-event:'+str(ev.id))
    return ev

def stops(db,r,user):
    return list(db.scalars(select(m.Delivery).where(m.Delivery.company_id == user.company_id,m.Delivery.run_id == r.id).order_by(m.Delivery.sequence,m.Delivery.id)))

def attempts(db,row):
    return list(db.scalars(select(m.Attempt).where(m.Attempt.company_id == row.company_id,m.Attempt.delivery_id == row.id).order_by(m.Attempt.created_at,m.Attempt.id)))

def quantities(db,row):
    done = {}
    for attempt in attempts(db,row):
        for line in attempt.lines: done[line['order_line_id']] = done.get(line['order_line_id'],ZERO)+D(line['quantity'])
    returned = row.data.get('returned',{})
    return [{**line,'delivered':str(done.get(line['order_line_id'],ZERO)), 'returned':str(returned.get(line['order_line_id'],0)),
             'remaining':str(D(line['quantity'])-done.get(line['order_line_id'],ZERO)-D(returned.get(line['order_line_id'],0)))} for line in row.data['lines']]

def delivery_output(db,row,user):
    result = {key:getattr(row,key) for key in ('id','code','order_id','run_id','planned_date','promised_date','sequence','status','version','latitude','longitude','radius_m','cod_due','cod_collected','arrived_at','completed_at','created_at')}
    result.update(order_code=row.data['order_code'],customer=row.data['customer'],address=row.data['address'],
        warehouse_id=row.data['warehouse_id'],weight_kg=row.data['weight_kg'],currency=row.data['currency'],lines=quantities(db,row),
        invoice_ready=row.status=='delivered',collection_outstanding=row.cod_due-row.cod_collected,collection_review_required=row.data.get('collection_review_required',False),
        attempts=[{**{key:getattr(a,key) for key in ('id','run_id','actor_id','outcome','receiver','reason','position','lines','evidence_ids','created_at')}} for a in attempts(db,row)])
    result['evidence'] = [{'id':e.id,'filename':e.filename,'kind':e.kind,'sha256':e.sha256} for e in db.scalars(select(m.Evidence).where(m.Evidence.delivery_id==row.id,m.Evidence.company_id==user.company_id))]
    result['history'] = [{'kind':e.kind,'data':e.data,'created_at':e.created_at} for e in db.scalars(select(m.Event).where(m.Event.company_id==user.company_id,m.Event.delivery_id==row.id).order_by(m.Event.created_at,m.Event.id))]
    return c.encode(result)

def run_output(db,r,user):
    result={key:getattr(r,key) for key in ('id','code','name','run_date','warehouse_id','driver_id','vehicle_id','transporter_id','status','version','started_at','completed_at','note')}
    result.update(driver_name=owned(db,master.Driver,r.driver_id,user).name,vehicle_name=owned(db,master.Vehicle,r.vehicle_id,user).registration_number,
        transporter_name=owned(db,master.Transporter,r.transporter_id,user).name if r.transporter_id else None,
        stops=[delivery_output(db,d,user) for d in stops(db,r,user)])
    return c.encode(result)

def create_delivery(db,data,user,require_collection_review=False):
    order=owned(db,sales.SalesOrder,data.order_id,user)
    if order.status!='packed': fail(409,'packed_order_required','Create a delivery from a physically packed Sales Order.')
    existing=db.scalar(select(m.Delivery).where(m.Delivery.order_id==order.id))
    if existing: fail(409,'delivery_exists','This Sales Order already has a delivery. Open it to reschedule or review.')
    if data.planned_date<c.today(db,user): fail(422,'past_delivery_date','Plan delivery today or later.')
    if order.snapshot['delivery']['method']!='delivery': fail(422,'pickup_order','A pickup order cannot be assigned to a delivery run.')
    reservations=w.fully_picked(db,order,user)
    warehouses={w.location(db,r.staging_bin_id,user,{'dispatch'}).warehouse_id for r in reservations}
    if len(warehouses)!=1: fail(409,'single_dispatch_warehouse','Pack the order from one dispatch warehouse before planning delivery.')
    if data.cod_due>order.total_amount: fail(422,'cod_amount','COD due cannot exceed the Sales Order total.')
    lat,lon=data.latitude,data.longitude
    if data.location_id:
        from app.operations.locations import selected
        pin=selected(db,user,data.location_id,coordinates_required=True)
        lat,lon=pin.latitude,pin.longitude
    if lat is None:
        location=db.scalar(select(CustomerLocation).where(CustomerLocation.company_id==user.company_id,CustomerLocation.customer_id==order.customer_id))
        if not location or order.snapshot['delivery'].get('address_id'): fail(422,'delivery_coordinates','Provide verified coordinates for this specific delivery address.')
        lat,lon=location.latitude,location.longitude
    packing=db.scalar(select(stock.Operation).where(stock.Operation.company_id==user.company_id,stock.Operation.kind=='packing',stock.Operation.reference==order.code,stock.Operation.status=='posted').order_by(stock.Operation.created_at.desc()))
    if not packing: fail(409,'packing_required','Complete packing in Warehouse first.')
    subject=owned(db,master.Customer,order.customer_id,user)
    lines=list(db.scalars(select(sales.OrderLine).where(sales.OrderLine.order_id==order.id,sales.OrderLine.company_id==user.company_id).order_by(sales.OrderLine.line_number)))
    row=m.Delivery(company_id=user.company_id,created_by=user.id,code=allocate_number(db,user.company_id,'DELIVERY'),
        order_id=order.id,planned_date=data.planned_date,promised_date=date.fromisoformat(order.snapshot['delivery']['requested_date']) if order.snapshot['delivery'].get('requested_date') else data.planned_date,
        latitude=lat,longitude=lon,radius_m=data.radius_m,cod_due=data.cod_due,cod_collected=0,status='draft',sequence=0,version=1,
        data=c.encode({'location_id':str(data.location_id) if data.location_id else None,'collection_review_required':require_collection_review,'order_code':order.code,'address':order.snapshot['delivery']['address'],
            'customer':{'id':subject.id,'name':subject.name,'phone':next((p.phone for p in subject.contacts if p.is_active and p.phone),''),'email':next((p.email for p in subject.contacts if p.is_active and p.email),'')},
            'warehouse_id':next(iter(warehouses)),'weight_kg':packing.data['weight_kg'],'currency':order.currency,
            'lines':[{'order_line_id':l.id,'product_id':l.product_id,'product_code':l.snapshot['product_code'],'product_name':l.snapshot['product_name'],
                      'uom_code':owned(db,master.Uom,l.base_uom_id,user).code,'quantity':l.base_quantity} for l in lines]}))
    db.add(row);db.flush();event(db,user,'delivery.created',row,data={'order_id':order.id,'note':data.note})
    return delivery_output(db,row,user)

def validate_assignment(db,data,user,exclude=None):
    if data.run_date<c.today(db,user): fail(422,'past_run','Plan a run today or later.')
    wh=owned(db,master.Warehouse,data.warehouse_id,user); person=owned(db,master.Driver,data.driver_id,user); vehicle=owned(db,master.Vehicle,data.vehicle_id,user)
    if not all(x.is_active for x in (wh,person,vehicle)): fail(409,'inactive_assignment','Use active warehouse, driver and vehicle masters.')
    if not person.user_id: fail(422,'driver_login','Link the Driver Master to an active Driver-role login first.')
    account=owned(db,User,person.user_id,user)
    if not account.is_active or not c.permitted(account,'logistics.drive'): fail(422,'driver_login','The assigned login needs active driver execution permission.')
    if len(list(db.scalars(select(master.Driver.id).where(master.Driver.company_id==user.company_id,master.Driver.user_id==account.id,master.Driver.is_active))))!=1:
        fail(409,'ambiguous_driver','A driver login must be linked to exactly one active Driver Master.')
    if not person.license_number or not person.license_expiry or person.license_expiry<data.run_date: fail(422,'driver_license','Record a valid driving licence through the run date.')
    if vehicle.driver_id and vehicle.driver_id!=person.id: fail(422,'vehicle_driver','This vehicle is assigned to a different driver in Master Data.')
    if data.transporter_id:
        carrier=owned(db,master.Transporter,data.transporter_id,user)
        if not carrier.is_active: fail(422,'inactive_transporter','Choose an active transporter.')
    for linked in (person.transporter_id,vehicle.transporter_id):
        if linked and linked!=data.transporter_id: fail(422,'transporter_mismatch','Use the transporter assigned to the vehicle and driver.')
    conflict=select(m.Run).where(m.Run.company_id==user.company_id,m.Run.run_date==data.run_date,m.Run.status.in_(['planned','started']),or_(m.Run.driver_id==person.id,m.Run.vehicle_id==vehicle.id))
    if exclude: conflict=conflict.where(m.Run.id!=exclude)
    if db.scalar(conflict): fail(409,'assignment_conflict','The driver or vehicle already has an unfinished run on this date.')
    return vehicle

def assign_stops(db,r,ids,user):
    if len(set(ids))!=len(ids): fail(422,'duplicate_stop','List every delivery only once.')
    rows=[owned(db,m.Delivery,ident,user) for ident in ids]
    for row in rows:
        if row.run_id and row.run_id!=r.id: fail(409,'delivery_assigned','Reschedule or remove this delivery from its existing run first.')
        if row.data.get('collection_review_required'):fail(409,'collection_terms_required','Open this delivery and confirm its collection terms before assigning a delivery run.')
        if row.status not in ('draft','planned'): fail(409,'delivery_state','Only unstarted deliveries can be planned.')
        if row.planned_date!=r.run_date or row.data['warehouse_id']!=str(r.warehouse_id): fail(422,'run_scope','Every stop must match this run date and dispatch warehouse.')
        order=owned(db,sales.SalesOrder,row.order_id,user)
        if order.status not in ('packed','dispatched'): fail(409,'order_state','This Sales Order cannot be sent on a delivery run.')
    vehicle=owned(db,master.Vehicle,r.vehicle_id,user)
    if vehicle.capacity_kg<=0 or sum((D(row.data['weight_kg']) for row in rows),ZERO)>vehicle.capacity_kg:
        fail(422,'vehicle_capacity','Set a positive vehicle capacity sufficient for the planned packed weight.')
    for old in stops(db,r,user):
        if old.id not in ids: old.run_id=None;old.sequence=0;old.status='draft';old.version+=1
    for index,row in enumerate(rows,1): row.run_id=r.id;row.sequence=index;row.status='planned';row.version+=1
    db.flush()

def plan_run(db,data,user,r=None):
    validate_assignment(db,data,user,r.id if r else None)
    if r:
        check_version(r,data.version)
        if r.status!='planned': fail(409,'run_locked','An active/completed run cannot be replanned.')
        r.version+=1
    else:
        r=m.Run(company_id=user.company_id,created_by=user.id,code=allocate_number(db,user.company_id,'RUN'),version=1,status='planned')
        db.add(r)
    for key in ('name','run_date','warehouse_id','driver_id','vehicle_id','transporter_id','note'):setattr(r,key,getattr(data,key))
    db.flush();assign_stops(db,r,data.delivery_ids,user);event(db,user,'run.planned',r=r,data={'delivery_ids':data.delivery_ids,'driver_id':r.driver_id,'vehicle_id':r.vehicle_id})
    return run_output(db,r,user)

def sequence(db,r,data,user):
    check_version(r,data.version)
    if r.status!='planned':fail(409,'run_locked','Sequence stops before starting the run.')
    assign_stops(db,r,data.delivery_ids,user);r.version+=1;event(db,user,'run.sequenced',r=r,data={'delivery_ids':data.delivery_ids})
    return run_output(db,r,user)

def fix(data,row=None,enforce=False):
    if data.captured_at.tzinfo is None:fail(422,'gps_timestamp','Capture a GPS fix with a timezone.')
    age=(utcnow()-data.captured_at.astimezone(timezone.utc)).total_seconds()
    if not -30<=age<=300:fail(422,'gps_stale','Capture a fresh GPS position within five minutes.')
    result=data.model_dump(mode='json');result['verified']=False
    if row:
        metres=distance(data.latitude,data.longitude,row.latitude,row.longitude)
        result.update(distance_m=round(metres,2),verified=metres<=row.radius_m)
        if enforce and metres>row.radius_m:fail(422,'outside_delivery_radius','You are outside the verified delivery location. Contact Logistics to correct the plan.')
    return result

def start_run(db,r,data,user):
    check_version(r,data.version)
    if not manage(user) and r.driver_id!=driver(db,user).id:fail(403,'driver_assignment','Only the assigned driver can start this run.')
    if r.status!='planned' or r.run_date!=c.today(db,user):fail(409,'run_start','Start a planned run on its scheduled day.')
    # Revalidate mutable masters and conflicts at physical dispatch.
    class Assignment: pass
    assignment=Assignment()
    for key in ('run_date','warehouse_id','driver_id','vehicle_id','transporter_id'):setattr(assignment,key,getattr(r,key))
    vehicle=validate_assignment(db,assignment,user,r.id)
    items=stops(db,r,user)
    if vehicle.capacity_kg<=0 or sum((D(row.data['weight_kg']) for row in items),ZERO)>vehicle.capacity_kg:fail(422,'vehicle_capacity','Vehicle capacity no longer supports this packed load.')
    if not items:fail(409,'empty_run','Assign at least one delivery before starting.')
    r.start_position=fix(data.position)
    for row in items:
        order=owned(db,sales.SalesOrder,row.order_id,user)
        if order.status=='packed': w.dispatch(db,order,ws.Dispatch(command_id=data.command_id,version=order.version,dispatch_reference=r.code),user)
        elif order.status!='dispatched' or not db.scalar(select(stock.Operation.id).where(stock.Operation.company_id==user.company_id,stock.Operation.kind=='dispatch',stock.Operation.reference==order.code)):
            fail(409,'dispatch_provenance','Every delivery needs an actual WMS-dispatched Sales Order.')
        row.status='in_transit';row.version+=1
    r.status='started';r.started_at=utcnow();r.version+=1;event(db,user,'run.started',r=r,data={'position':r.start_position})
    return run_output(db,r,user)

def check_in(db,row,data,user):
    check_version(row,data.version);execute_access(db,row,user)
    if row.status!='in_transit':fail(409,'stop_state','Check in to an en-route delivery.')
    position=fix(data.position,row,True);row.arrived_at=utcnow();row.status='arrived';row.version+=1
    event(db,user,'delivery.checked_in',row,data=position);return delivery_output(db,row,user)

def record_pod(db,row,data,user):
    check_version(row,data.version);r=execute_access(db,row,user)
    if row.status not in (('in_transit','arrived') if data.outcome=='failed' else ('arrived',)):
        fail(409,'pod_state','Check in first, or reschedule a completed attempt before trying again.')
    pos=fix(data.position,row,data.outcome!='failed')
    lines=quantities(db,row);given={str(line.order_line_id):line.quantity for line in data.lines}
    if len(given)!=len(data.lines) or set(given)!={line['order_line_id'] for line in lines}:fail(422,'pod_lines','Record each delivery line exactly once, in base UOM.')
    total=ZERO;all_complete=True
    for line in lines:
        qty=given[line['order_line_id']];p=w.product(db,uuid.UUID(line['product_id']),user,active=False);w.precision(db,p,qty)
        if qty>D(line['remaining']):fail(422,'pod_quantity','Delivered quantity exceeds the unreturned balance on the vehicle.')
        total+=qty;all_complete=all_complete and D(line['delivered'])+qty==D(line['quantity'])
    if data.outcome=='failed' and (total or data.cod_received):fail(422,'failed_quantity','A failed attempt cannot record delivered goods or COD.')
    if data.outcome!='failed' and (total<=0 or not data.receiver):fail(422,'receiver_required','Record delivered quantities and the receiver name.')
    if data.outcome=='delivered' and not all_complete:fail(422,'incomplete_delivery','A full delivery must account for all original ordered quantities.')
    if data.outcome=='partial' and all_complete:fail(422,'full_delivery','Choose delivered when the order is fulfilled in full.')
    if data.outcome!='delivered' and not data.reason:fail(422,'delivery_reason','Record the reason for a partial or failed delivery.')
    if len(set(data.evidence_ids))!=len(data.evidence_ids):fail(422,'duplicate_evidence','Use each POD attachment once.')
    evidence=[owned(db,m.Evidence,ident,user) for ident in data.evidence_ids]
    for e in evidence:
        if e.delivery_id!=row.id or e.created_at<r.started_at or (e.actor_id!=user.id and not manage(user)):
            fail(422,'pod_evidence','Capture current evidence for this delivery and run.')
        if db.scalar(select(m.Attempt.id).where(m.Attempt.company_id==user.company_id,m.Attempt.evidence_ids.contains([str(e.id)]))):
            fail(409,'evidence_used','This attachment already belongs to a signed POD.')
    if total>0 and not evidence:fail(422,'pod_evidence_required','Capture a receiver signature or delivery photo before submitting POD.')
    if row.cod_collected+data.cod_received>row.cod_due:fail(422,'cod_excess','Collected COD exceeds the outstanding COD requirement.')
    if data.cod_received and not data.collection_reference:fail(422,'collection_reference','Record the actual cash receipt or transaction reference.')
    a=m.Attempt(company_id=user.company_id,delivery_id=row.id,run_id=r.id,actor_id=user.id,outcome=data.outcome,receiver=data.receiver,
        reason=data.reason,position=pos,lines=c.encode(data.lines),evidence_ids=[str(e.id) for e in evidence])
    db.add(a);db.flush();row.status=data.outcome;row.version+=1
    if total>0 and not any(D(line['remaining'])-given[line['order_line_id']]>0 for line in lines) and not all_complete:row.status='partial_returned'
    if all_complete:
        order=owned(db,sales.SalesOrder,row.order_id,user)
        if order.status!='dispatched':fail(409,'order_state','Only a WMS-dispatched order can be delivered.')
        from app.sales.fulfilment import advance
        row.completed_at=utcnow();advance(order,user,'delivery',row.completed_at)
        c.event(db,user,'order.delivered',order=order,reference=str(a.id),details={'delivery_id':str(row.id),'pod_id':str(a.id),'inventory_posted':True})
        event(db,user,'delivery.completed',row,data={'order_id':order.id,'pod_id':a.id,'invoice_ready':True,'collection_due':row.cod_due-row.cod_collected-data.cod_received})
    else:event(db,user,'delivery.exception',row,data={'pod_id':a.id,'outcome':data.outcome,'reason':data.reason})
    if data.cod_received:
        receipt=m.Collection(company_id=user.company_id,attempt_id=a.id,delivery_id=row.id,amount=data.cod_received,method=data.collection_method,
            reference=data.collection_reference,collected_by=user.id,status='unreconciled',version=1)
        db.add(receipt);row.cod_collected+=data.cod_received;db.flush();event(db,user,'collection.recorded',row,data={'collection_id':receipt.id,'amount':receipt.amount,'accounted':False})
    return delivery_output(db,row,user)

def upload(db,row,user,kind,filename,content_type,content):
    execute_access(db,row,user)
    if row.status!='arrived':fail(409,'pod_state','Check in before capturing delivery evidence.')
    if kind not in ('photo','signature') or content_type not in ('image/png','image/jpeg') or not content or len(content)>5*1024*1024:
        fail(422,'pod_file','Use a PNG/JPEG photo or signature up to 5 MB.')
    if not (content.startswith(b'\x89PNG\r\n\x1a\n') if content_type=='image/png' else content.startswith(b'\xff\xd8\xff')):
        fail(422,'pod_file_signature','The file does not match its image type.')
    sha=hashlib.sha256(content).hexdigest()
    existing=db.scalar(select(m.Evidence).where(m.Evidence.company_id==user.company_id,m.Evidence.delivery_id==row.id,m.Evidence.actor_id==user.id,m.Evidence.kind==kind,m.Evidence.sha256==sha,m.Evidence.created_at>=owned(db,m.Run,row.run_id,user).started_at))
    if existing:return {'id':str(existing.id),'filename':existing.filename,'kind':existing.kind}
    count=len(list(db.scalars(select(m.Evidence.id).where(m.Evidence.delivery_id==row.id,m.Evidence.created_at>=owned(db,m.Run,row.run_id,user).started_at))))
    if count>=10:fail(422,'pod_file_limit','At most ten evidence files can be captured for this stop attempt.')
    item=m.Evidence(company_id=user.company_id,delivery_id=row.id,actor_id=user.id,kind=kind,filename=(filename or 'pod.png').replace('\\','/').split('/')[-1][:200],
        content_type=content_type,sha256=sha,encrypted=cipher().encrypt(content))
    db.add(item);db.flush();event(db,user,'delivery.evidence_captured',row,data={'evidence_id':item.id,'kind':kind,'sha256':sha})
    return {'id':str(item.id),'filename':item.filename,'kind':kind}

def reschedule(db,row,data,user):
    check_version(row,data.version)
    if owned(db,sales.SalesOrder,row.order_id,user).status not in ('packed','dispatched'):fail(409,'order_state','Only packed or dispatched orders can be rescheduled.')
    if row.status not in ('draft','planned','partial','failed','cancelled'):fail(409,'reschedule_state','Reschedule an unstarted, partial or failed delivery.')
    if data.planned_date<c.today(db,user) or not data.note:fail(422,'reschedule_reason','Provide today/a future date and the reason for rescheduling.')
    if not any(D(l['remaining'])>0 for l in quantities(db,row)):fail(409,'nothing_to_reschedule','No goods remain on the vehicle; create replacement demand through the returns workflow.')
    previous=row.run_id
    if previous:
        r=owned(db,m.Run,previous,user);r.version+=1
    row.run_id=None;row.sequence=0;row.planned_date=data.planned_date;row.status='draft';row.arrived_at=None;row.version+=1
    event(db,user,'delivery.rescheduled',row,data={'previous_run_id':previous,'date':data.planned_date,'note':data.note})
    return delivery_output(db,row,user)

def return_stock(db,row,data,user):
    check_version(row,data.version)
    if row.status not in ('partial','failed'):fail(409,'return_state','Return undelivered stock from a recorded partial/failed attempt.')
    b=w.location(db,data.bin_id,user,{'returns','hold'})
    if str(b.warehouse_id)!=row.data['warehouse_id']:fail(422,'return_warehouse','Return to a returns/hold bin in the dispatch warehouse.')
    lines={l['order_line_id']:l for l in quantities(db,row)}
    if len({str(l.order_line_id) for l in data.lines})!=len(data.lines):fail(422,'duplicate_return','Use each order line once.')
    if not any(l.quantity>0 for l in data.lines):fail(422,'return_quantity','Record the actual quantity received back.')
    op=w.operation(db,user,'delivery-return',data,reference=row.code)
    returned=dict(row.data.get('returned',{}))
    for given in data.lines:
        line=lines.get(str(given.order_line_id))
        if not line or given.quantity>D(line['remaining']):fail(422,'return_quantity','Returned goods exceed this delivery’s undelivered balance.')
        p=w.product(db,uuid.UUID(line['product_id']),user,active=False);w.precision(db,p,given.quantity)
        w.post(db,user,op,p,b,'hold',given.quantity);returned[str(given.order_line_id)]=str(D(returned.get(str(given.order_line_id),0))+given.quantity)
    row.data={**row.data,'returned':returned};row.version+=1;db.flush()
    if not any(D(l['remaining'])>0 for l in quantities(db,row)):row.status='partial_returned' if any(D(l['delivered'])>0 for l in quantities(db,row)) else 'returned'
    event(db,user,'delivery.returned',row,data={'inventory_operation_id':op.id,'reference':data.reference,'lines':data.lines,'stock_bucket':'hold'})
    return delivery_output(db,row,user)

def complete_run(db,r,data,user):
    check_version(r,data.version);execute_access(db,r,user)
    if any(d.status not in TERMINAL for d in stops(db,r,user)):fail(409,'unfinished_stops','Record POD/failure or reschedule every outstanding stop before ending the run.')
    r.status='completed';r.completed_at=utcnow();r.version+=1;event(db,user,'run.completed',r=r,data={'note':data.note})
    return run_output(db,r,user)

def cancel_delivery(db,row,data,user):
    check_version(row,data.version)
    if row.status not in ('draft','planned') or owned(db,sales.SalesOrder,row.order_id,user).status!='packed':fail(409,'delivery_locked','Cancel only an unstarted delivery before warehouse dispatch.')
    if not data.note:fail(422,'cancellation_reason','Provide the reason for cancelling this delivery plan.')
    if row.run_id:owned(db,m.Run,row.run_id,user).version+=1
    row.run_id=None;row.status='cancelled';row.version+=1;event(db,user,'delivery.cancelled',row,data={'note':data.note})
    return delivery_output(db,row,user)

def freight(db,data,user):
    r=run(db,data.run_id,user)
    if r.status!='completed' or not r.transporter_id:fail(409,'freight_run','Use a completed run assigned to a transporter/3PL.')
    row=m.Freight(company_id=user.company_id,run_id=r.id,transporter_id=r.transporter_id,invoice_number=data.invoice_number,
        amount=data.amount,tax=data.tax,reference=data.reference,created_by=user.id,status='pending',version=1)
    db.add(row);db.flush();event(db,user,'freight.recorded',r=r,data={'freight_id':row.id,'amount':row.amount,'tax':row.tax})
    return finance_output(row)

def finance_output(row):
    keys=('id','run_id','transporter_id','invoice_number','amount','tax','reference','status','version','created_by','reviewed_by','created_at') if isinstance(row,m.Freight) else ('id','delivery_id','attempt_id','amount','method','reference','status','version','collected_by','reviewed_by','review_reference','created_at')
    return c.encode({key:getattr(row,key) for key in keys})

def review(db,row,data,user):
    if not db.info.get('approval_execution'):
        from app.approvals.service import bridge
        return bridge('freight' if isinstance(row,m.Freight) else 'cod')(_review)(db,row,data,user)
    return _review(db,row,data,user)

def _review(db,row,data,user):
    check_version(row,data.version)
    maker=row.created_by if isinstance(row,m.Freight) else row.collected_by
    if maker==user.id:fail(403,'independent_review','A different finance user must verify this record.')
    if row.status not in ('pending','unreconciled'):fail(409,'review_state','This record has already been reviewed.')
    row.status=('approved' if isinstance(row,m.Freight) else 'verified') if data.decision=='approve' else 'rejected'
    row.reviewed_by=user.id;row.version+=1
    if isinstance(row,m.Collection):row.review_reference=data.reference
    event(db,user,'freight.reviewed' if isinstance(row,m.Freight) else 'collection.reviewed',r=owned(db,m.Run,row.run_id,user) if isinstance(row,m.Freight) else None,
        data={'id':row.id,'decision':data.decision,'reference':data.reference,'note':data.note})
    return finance_output(row)

def kpis(db,user,start,end):
    rows=list(db.scalars(select(m.Delivery).where(m.Delivery.company_id==user.company_id,m.Delivery.promised_date>=start,m.Delivery.promised_date<=end,m.Delivery.status!='cancelled')))
    due=[r for r in rows if r.promised_date<=c.today(db,user)]
    from zoneinfo import ZoneInfo
    from app.admin.models import CompanySettings
    tz=ZoneInfo(db.get(CompanySettings,user.company_id).timezone)
    ontime=sum(1 for r in due if r.status=='delivered' and r.completed_at.astimezone(tz).date()<=r.promised_date)
    ratios=[D(l['delivered'])/D(l['quantity']) for r in rows for l in quantities(db,r)]
    freight_rows=list(db.scalars(select(m.Freight).join(m.Run,m.Run.id==m.Freight.run_id).where(m.Freight.company_id==user.company_id,m.Freight.status=='approved',m.Run.run_date>=start,m.Run.run_date<=end)))
    cost=sum((r.amount+r.tax for r in freight_rows),ZERO)
    successful=db.scalar(select(func.count(m.Attempt.id)).join(m.Run,m.Run.id==m.Attempt.run_id).where(m.Attempt.company_id==user.company_id,m.Attempt.outcome.in_(['delivered','partial']),m.Attempt.run_id.in_([r.run_id for r in freight_rows]),m.Run.run_date>=start,m.Run.run_date<=end))
    return c.encode({'deliveries':len(rows),'due_deliveries':len(due),'delivered_orders':sum(r.status=='delivered' for r in rows),
        'otif_percent':round(D(ontime)*100/len(due),2) if due else None,'fill_rate_percent':round(sum(ratios,ZERO)*100/len(ratios),2) if ratios else None,
        'approved_freight':cost,'cost_per_delivery':round(cost/successful,4) if successful and freight_rows else None,
        'uncollected_cod':sum((r.cod_due-r.cod_collected for r in rows),ZERO),
        'basis':'OTIF: fully delivered by original promised date / due planned deliveries. Fill: mean delivered fraction per order line, avoiding mixed-UOM totals. Cost: approved freight incl. tax / successful stop attempts on billed runs. Own-fleet costs await expense postings.'})


def cancel_run(db,r,data,user):
    check_version(r,data.version)
    if r.status!='planned':fail(409,'run_locked','Only an unstarted run can be cancelled.')
    if not data.note:fail(422,'cancellation_reason','Record why this run is cancelled.')
    for row in stops(db,r,user):
        row.run_id=None;row.sequence=0;row.status='draft';row.version+=1
    r.status='cancelled';r.version+=1
    event(db,user,'run.cancelled',r=r,data={'note':data.note})
    return run_output(db,r,user)


def coordinates(db,row,data,user):
    check_version(row,data.version)
    if row.status not in ('draft','planned','in_transit','partial','failed'):fail(409,'location_locked','Correct the location before check-in or after recording a delivery exception.')
    if not data.note:fail(422,'location_reason','Record how the corrected delivery address was verified.')
    previous={'latitude':row.latitude,'longitude':row.longitude,'radius_m':row.radius_m}
    lat,lon=data.latitude,data.longitude
    if data.location_id:
        from app.operations.locations import selected
        pin=selected(db,user,data.location_id,coordinates_required=True);lat,lon=pin.latitude,pin.longitude
    if lat is None or lon is None:fail(422,'location_required','Confirm a map pin for the delivery destination.')
    row.latitude=lat;row.longitude=lon;row.radius_m=data.radius_m;row.version+=1
    event(db,user,'delivery.location_corrected',row,data={'previous':previous,'current':{'latitude':row.latitude,'longitude':row.longitude,'radius_m':row.radius_m},'reason':data.note})
    return delivery_output(db,row,user)


def collection_terms(db,row,data,user):
    check_version(row,data.version)
    if row.status!='draft' or row.run_id or row.cod_collected:
        fail(409,'collection_terms_locked','Confirm collection terms on an unassigned draft delivery before planning a run.')
    order=owned(db,sales.SalesOrder,row.order_id,user)
    if data.cod_due>order.total_amount:fail(422,'cod_amount','COD due cannot exceed the Sales Order total.')
    previous=row.cod_due;row.cod_due=data.cod_due;row.version+=1
    row.data={**row.data,'collection_review_required':False,'collection_terms_reference':data.reference}
    event(db,user,'delivery.collection_terms_confirmed',row,data={'previous_cod_due':previous,'cod_due':row.cod_due,'reference':data.reference})
    return delivery_output(db,row,user)
