import {chooseReference} from './reference-fixtures';
import {randomUUID} from 'node:crypto';
import {expect,type Page,type Locator} from '@playwright/test';
export const origin='http://127.0.0.1:3005';
export async function login(page:Page,email='browser-owner@example.com'){await page.goto('/login');await page.getByLabel('Work email').fill(email);await page.getByLabel('Password',{exact:true}).fill('Browser-test-only!2026');await page.getByRole('button',{name:'Sign in',exact:true}).click();await expect(page).toHaveURL(/\/dashboard$/,{timeout:15000});}
export async function post(page:Page,path:string,data:unknown){const r=await page.request.post(`/api/${path}`,{headers:{Origin:origin},data:path==='srm/requirements'?{note:'Approved test project catalogue exception',purpose_reference:'Independent browser demand '+randomUUID(),...(data as object)}:data});expect(r.status(),await r.text()).toBe(200);return r.json();}
export async function choose(scope:Page|Locator,label:string,id:string,search:string){await chooseReference(scope,label,search,id);}
export async function warehouse(page:Page,productId:string,quantity=0){
 const stamp=`${Date.now()}-${Math.floor(Math.random()*10000)}`;
 const wh=await post(page,'masters/warehouses',{code:`WMS-WH-${stamp}`,name:`Warehouse ${stamp}`});
 const other=await post(page,'masters/warehouses',{code:`WMS-OTHER-${stamp}`,name:`Destination ${stamp}`});
 const supplier=await post(page,'masters/suppliers',{code:`WMS-SUP-${stamp}`,name:`Supplier ${stamp}`,legal_name:`Supplier ${stamp}`,status:'approved'});
 const bins:Record<string,{id:string;values:{code:string}}>={};
 for(const [key,warehouse_id,area_type]of[['receiving',wh.id,'receiving'],['storage',wh.id,'storage'],['dispatch',wh.id,'dispatch'],['destination',other.id,'storage']])bins[key]=await post(page,'masters/bins',{code:`WMS-${key.toUpperCase()}-${stamp}`,name:`${key} ${stamp}`,warehouse_id,area_type});
 if(quantity){await post(page,'wms/receiving',{command_id:randomUUID(),supplier_id:supplier.id,supplier_po_reference:'TEST-PO',delivery_reference:`TEST-DN-${stamp}`,bin_id:bins.receiving.id,lines:[{product_id:productId,expected_quantity:quantity,received_quantity:quantity}]});await post(page,'wms/qc',{command_id:randomUUID(),product_id:productId,bin_id:bins.receiving.id,accepted_quantity:quantity,note:'Test inspection'});await post(page,'wms/putaway',{command_id:randomUUID(),product_id:productId,source_bin_id:bins.receiving.id,target_bin_id:bins.storage.id,quantity});}
 return{wh,other,supplier,bins,stamp};
}
export async function fulfil(page:Page,order:{id:string;version:number},data:Awaited<ReturnType<typeof warehouse>>){
 let item=await post(page,`wms/orders/${order.id}/reserve`,{command_id:randomUUID(),version:order.version,warehouse_id:data.wh.id});
 item=await post(page,`wms/orders/${order.id}/pick`,{command_id:randomUUID(),version:item.version,staging_bin_id:data.bins.dispatch.id,reservation_ids:item.reservations.map((r:{id:string})=>r.id)});
 item=await post(page,`wms/orders/${order.id}/pack`,{command_id:randomUUID(),version:item.version,cartons:1,weight_kg:1,packing_reference:'TEST-PACK'});
 return post(page,`wms/orders/${order.id}/dispatch`,{command_id:randomUUID(),version:item.version,dispatch_reference:'TEST-DISPATCH'});
}
export async function setup(page:Page){
 await login(page);const stamp=`${Date.now()}-${Math.floor(Math.random()*10000)}`;
 const ea=(await(await page.request.get('/api/masters/lookups/uoms?q=EA')).json()).find((r:{code:string})=>r.code==='EA').id;
 const term=(await(await page.request.get('/api/masters/lookups/payment-terms?q=NET7')).json()).find((r:{code:string})=>r.code==='NET7').id;
 const staff=(await(await page.request.get('/api/admin/users?q=browser-sales%40example.com')).json()).items.find((r:{email:string})=>r.email==='browser-sales@example.com');
 const product=await post(page,'masters/products',{code:`WMS-P-${stamp}`,name:`Warehouse product ${stamp}`,uom_id:ea,purchase_uom_id:ea,sales_uom_id:ea,standard_cost:'60',standard_selling_price:'100',gst_rate:'18',publish_to_ecommerce:true});
 const customer=await post(page,'masters/customers',{code:`WMS-C-${stamp}`,name:`Warehouse cafe ${stamp}`,legal_name:`Warehouse cafe ${stamp}`,sales_executive_id:staff.id,payment_term_id:term,credit_limit:'10000',billing_address:{line1:'12 Market Road',country:'India'}});
 const policy=await(await page.request.get('/api/pricing/policy')).json();expect((await page.request.put('/api/pricing/policy',{headers:{Origin:origin},data:{...policy,minimum_margin:'0',maximum_salesperson_discount:'0',approval_threshold:'100',minimum_order:'0',free_delivery_threshold:null}})).status()).toBe(200);
 const today=(await(await page.request.get('/api/sales/overview')).json()).today;
 await post(page,'sales/credit-positions',{command_id:randomUUID(),customer_id:customer.id,as_of_date:today,outstanding:'0',overdue:'0',source_reference:'Verified test position'});
 let order=await post(page,'sales/orders',{command_id:randomUUID(),customer_id:customer.id,lines:[{product_id:product.id,quantity:'2'}]});
 order=await post(page,`sales/orders/${order.id}/confirm`,{command_id:randomUUID(),version:order.version});order=await post(page,`sales/orders/${order.id}/release-credit`,{command_id:randomUUID(),version:order.version});
 return{product,customer,order,...await warehouse(page,product.id)};
}

export async function newOperation(page:Page,label:string){await page.getByRole("navigation",{name:"Warehouse views"}).getByRole("tab",{name:"Operations & approvals",exact:true}).click();await page.getByRole("button",{name:"New warehouse operation",exact:true}).click();await page.getByRole("dialog").getByLabel("Operation type",{exact:true}).selectOption({label});}
