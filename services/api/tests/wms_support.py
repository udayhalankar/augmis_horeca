import uuid
from app.masters import models as master


def setup(client,sales,db,quantity=20):
    company = sales['company']; token = uuid.uuid4().hex[:6].upper()
    wh = master.Warehouse(company_id=company,code='WH-'+token,name='Test warehouse')
    wh2 = master.Warehouse(company_id=company,code='WH2-'+token,name='Other test warehouse')
    supplier = master.Supplier(company_id=company,code='SUP-'+token,name='Test supplier',legal_name='Test supplier',status='approved')
    db.add_all([wh,wh2,supplier]); db.flush()
    locations = {}
    for key,warehouse,area in [('receiving',wh,'receiving'),('storage',wh,'storage'),('storage2',wh,'storage'),('dispatch',wh,'dispatch'),('destination',wh2,'storage')]:
        row = master.Bin(company_id=company,code=key.upper()+'-'+token,name=key.title(),warehouse_id=warehouse.id,area_type=area)
        db.add(row); db.flush(); locations[key] = str(row.id)
    db.commit()
    result = {**locations,'warehouse_id':str(wh.id),'warehouse2_id':str(wh2.id),'supplier_id':str(supplier.id),'product_id':str(sales['product'].id)}
    if quantity: stock(client,sales,result,quantity)
    return result


def post(client,sales,path,actor='owner',**values):
    result = client.post('/api/v1/wms/'+path,headers=sales[actor],json={'command_id':str(uuid.uuid4()),**values})
    assert result.status_code == 200,result.text
    return result.json()


def stock(client,sales,locations,quantity):
    post(client,sales,'receiving',supplier_id=locations['supplier_id'],supplier_po_reference='TEST-PO',delivery_reference=str(uuid.uuid4()),
        bin_id=locations['receiving'],lines=[{'product_id':locations['product_id'],'expected_quantity':quantity,'received_quantity':quantity}])
    post(client,sales,'qc',product_id=locations['product_id'],bin_id=locations['receiving'],accepted_quantity=quantity,note='Verified test QC')
    post(client,sales,'putaway',product_id=locations['product_id'],source_bin_id=locations['receiving'],target_bin_id=locations['storage'],quantity=quantity)


def fulfil(client,sales,order,locations):
    for key,values in [('reserve',{'warehouse_id':locations['warehouse_id']}),('pick',None),
        ('pack',{'cartons':1,'weight_kg':2,'packing_reference':'TEST-PACK'}),('dispatch',{'dispatch_reference':'TEST-DISPATCH'})]:
        if key == 'pick': values = {'staging_bin_id':locations['dispatch'],'reservation_ids':[r['id'] for r in order['reservations'] if r['status'] == 'reserved']}
        order = post(client,sales,'orders/'+order['id']+'/'+key,version=order['version'],**values)
    return client.get('/api/v1/sales/orders/'+order['id'],headers=sales['owner']).json()
