import {chooseReference} from './reference-fixtures';
import {randomUUID} from 'node:crypto';
import {expect,type Page,type Locator,type Browser} from '@playwright/test';
import {post,origin,warehouse} from './wms-fixtures';
export {post,origin};
export const form=(page:Page)=>page.locator('form.master-form');
export const detail=(page:Page)=>page.locator('.procurement-document');
export async function login(page:Page,email='browser-owner@example.com',supplier=false){await page.goto('/login');await page.getByLabel('Work email',{exact:true}).fill(email);await page.getByLabel('Password',{exact:true}).fill('Browser-test-only!2026');await page.getByRole('button',{name:'Sign in',exact:true}).click();await expect(page).toHaveURL(supplier?/\/supplier$/:/\/dashboard$/);}
export async function choose(scope:Page|Locator,label:string,id:string,search:string){await chooseReference(scope,label,search,id);}
export async function tab(page:Page,label:string){await page.getByRole('navigation',{name:'Procurement views'}).getByRole("tab",{name:label,exact:true}).click();}
export async function save(page:Page,path?:string){const response=path?page.waitForResponse(r=>r.url().endsWith('/api/'+path)&&r.request().method()==='POST'):null;await form(page).getByRole('button',{name:'Save procurement action',exact:true}).click();await expect(form(page)).toHaveCount(0);return response?(await(await response).json()):null;}
export async function open(page:Page,kind:string,id:string,code:string){await page.goto('/procurement');const labels:Record<string,string>={requisition:'Requisitions',rfq:'RFQs',award:'Awards',po:'Purchase Orders',invoice:'Supplier invoices',payment:'Payments'};await tab(page,labels[kind]);await page.getByLabel('Search procurement',{exact:true}).fill(code);await page.getByRole('button',{name:`Open ${code}`,exact:true}).click();await expect(detail(page).getByRole('heading',{name:new RegExp(code)})).toBeVisible();}
export async function review(page:Page){await detail(page).getByRole('button',{name:'Review approval',exact:true}).click();await form(page).getByLabel('Decision',{exact:true}).selectOption('approve');await form(page).getByLabel('Note',{exact:true}).fill('Reviewed independently against source documents');await save(page);}
export async function setup(page:Page){
 await login(page);const stamp=`${Date.now()}-${Math.floor(Math.random()*10000)}`;
 const ea=(await(await page.request.get('/api/masters/lookups/uoms?q=EA')).json()).find((r:{code:string})=>r.code==='EA').id;
 const term=(await(await page.request.get('/api/masters/lookups/payment-terms?q=NET7')).json()).find((r:{code:string})=>r.code==='NET7');
 const product=await post(page,'masters/products',{code:`PROC-P-${stamp}`,name:`Procurement cups ${stamp}`,uom_id:ea,purchase_uom_id:ea,sales_uom_id:ea,standard_cost:'60',standard_selling_price:'100',gst_rate:'18'});
 const locations=await warehouse(page,product.id);const roles=await(await page.request.get('/api/admin/roles')).json();const users:Record<string,{id:string;email:string}>={};
 for(const key of ['buyer','procurement_manager','supplier','finance']){const role=roles.find((r:{code:string})=>r.code===key);const email=`proc-${key}-${stamp}@example.com`;users[key]=await post(page,'admin/users',{email,full_name:`Procurement ${key} ${stamp}`,password:'Browser-test-only!2026',is_active:true,role_ids:[role.id]});}
 await post(page,'srm/access',{command_id:randomUUID(),user_id:users.supplier.id,supplier_id:locations.supplier.id});
 const today=(await(await page.request.get('/api/sales/overview')).json()).today;
 const add=(days:number)=>{const d=new Date(today+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+days);return d.toISOString().slice(0,10);};
 return{stamp,product,term,users,today,due:add(10),delivery:add(5),valid:add(7),...locations};
}
export async function account(browser:Browser,email:string,supplier=false){const context=await browser.newContext({baseURL:origin});const page=await context.newPage();await login(page,email,supplier);return{context,page};}
export async function approvedPO(page:Page,data:Awaited<ReturnType<typeof setup>>,manager:Page,vendor:Page){
 const req=await post(page,'srm/requirements',{command_id:randomUUID(),product_id:data.product.id,warehouse_id:data.wh.id,quantity:12,needed_on:data.due});
 let pr=await post(page,'srm/requisitions',{command_id:randomUUID(),needed_on:data.due,lines:[{requirement_id:req.id,quantity:12}]});pr=await post(page,`srm/documents/${pr.id}/submit`,{command_id:randomUUID(),version:pr.version});pr=await post(manager,`srm/documents/${pr.id}/review`,{command_id:randomUUID(),version:pr.version,decision:'approve',note:'Independent requirement review'});
 let rfq=await post(page,'srm/rfqs',{command_id:randomUUID(),requisition_id:pr.id,closes_on:data.today,supplier_ids:[data.supplier.id]});rfq=await post(page,`srm/documents/${rfq.id}/distribute`,{command_id:randomUUID(),version:rfq.version});
 const quote=await post(vendor,'supplier/quotations',{command_id:randomUUID(),rfq_id:rfq.id,supplier_reference:'SUP-OFFER-'+data.stamp,valid_until:data.valid,delivery_on:data.delivery,lead_time_days:5,payment_term_id:data.term.id,freight:12,lines:[{rfq_line_id:rfq.lines[0].id,unit_price:60,tax_rate:18}]});
 let award=await post(page,'srm/awards',{command_id:randomUUID(),quotation_id:quote.id,note:'Compliant delivered offer'});award=await post(manager,`srm/documents/${award.id}/review`,{command_id:randomUUID(),version:award.version,decision:'approve',note:'Independent award review'});
 let po=await post(page,'srm/purchase-orders',{command_id:randomUUID(),award_id:award.id});po=await post(page,`srm/documents/${po.id}/submit`,{command_id:randomUUID(),version:po.version});po=await post(manager,`srm/documents/${po.id}/review`,{command_id:randomUUID(),version:po.version,decision:'approve',note:'Independent PO review'});
 po=await post(vendor,`supplier/documents/${po.id}/acknowledge`,{command_id:randomUUID(),version:po.version,decision:'accept',promised_delivery_on:data.delivery});
 const asn=await post(vendor,'supplier/asns',{command_id:randomUUID(),purchase_order_id:po.id,dispatch_on:data.today,estimated_arrival:data.delivery,carrier:'Actual freight carrier',tracking_reference:'ASN-'+data.stamp,lines:[{po_line_id:po.lines[0].id,quantity:12}]});
 return{req,pr,rfq,quote,award,po,asn};
}
