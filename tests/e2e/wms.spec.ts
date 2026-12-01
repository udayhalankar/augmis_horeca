import {newOperation} from './wms-fixtures';
import {randomUUID} from 'node:crypto';
import {expect,test,type Page} from '@playwright/test';
import {choose,login,origin,post,setup} from './wms-fixtures';
const form=(page:Page)=>page.locator('form.master-form');
async function run(page:Page){await form(page).getByRole('button',{name:'Record warehouse action',exact:true}).click();await expect(form(page)).toHaveCount(0);}
async function view(page:Page,name:string){await page.getByRole('navigation',{name:'Warehouse views'}).getByRole("tab",{name,exact:true}).click();}
async function receiveForm(page:Page,data:Awaited<ReturnType<typeof setup>>){
 await newOperation(page,'Receive / GRN');const f=form(page);
 await choose(f,'Supplier',data.supplier.id,data.supplier.values.code);await choose(f,'Bin',data.bins.receiving.id,data.bins.receiving.values.code);
 await f.getByLabel('Supplier po reference',{exact:true}).fill('EXTERNAL-PO-001');await f.getByLabel('Delivery reference',{exact:true}).fill(`DN-${data.stamp}`);
 await f.getByRole('button',{name:'Add line',exact:true}).click();await choose(f,'Product',data.product.id,data.product.values.code);
 await f.getByLabel('Expected quantity',{exact:true}).fill('12');await f.getByLabel('Received quantity',{exact:true}).fill('12');
}

test('receiving QC putaway reservation picking packing and dispatch share the ledger and storefront',async({page})=>{
 test.setTimeout(180000);const data=await setup(page);await page.goto('/modules/wms');await expect(page).toHaveURL(/\/wms$/);
 await receiveForm(page,data);await run(page);
 await newOperation(page,'QC / resolve hold');await choose(form(page),'Product',data.product.id,data.product.values.code);await choose(form(page),'Bin',data.bins.receiving.id,data.bins.receiving.values.code);await form(page).getByLabel('Accepted quantity',{exact:true}).fill('12');await form(page).getByLabel('Note',{exact:true}).fill('QC passed');await run(page);
 await newOperation(page,'Putaway accepted stock');await choose(form(page),'Product',data.product.id,data.product.values.code);await choose(form(page),'Source bin',data.bins.receiving.id,data.bins.receiving.values.code);await choose(form(page),'Target bin',data.bins.storage.id,data.bins.storage.values.code);await form(page).getByLabel('Quantity',{exact:true}).fill('12');await run(page);
 await view(page,'Pick & pack orders');await page.getByLabel('Search order code',{exact:true}).fill(data.order.code);await page.getByRole('button',{name:`Open ${data.order.code}`,exact:true}).click();
 await page.getByRole('button',{name:'Reserve available stock',exact:true}).click();await choose(form(page),'Warehouse',data.wh.id,data.wh.values.code);await run(page);
 await page.getByRole('button',{name:'Confirm selected picks',exact:true}).click();await choose(form(page),'Staging bin',data.bins.dispatch.id,data.bins.dispatch.values.code);await run(page);
 await page.getByRole('button',{name:'Complete packing',exact:true}).click();await form(page).getByLabel('Cartons',{exact:true}).fill('1');await form(page).getByLabel('Weight kg',{exact:true}).fill('2');await form(page).getByLabel('Packing reference',{exact:true}).fill('PACK-WMS-001');await run(page);
 await page.getByRole('button',{name:'Dispatch packed order',exact:true}).click();await form(page).getByLabel('Dispatch reference',{exact:true}).fill('DISPATCH-WMS-001');await run(page);await expect(page.getByRole('heading',{name:`${data.order.code} · Dispatched`,exact:true})).toBeVisible();
 const stock=await(await page.request.get(`/api/wms/balances?product_id=${data.product.id}`)).json();expect(Number(stock[0].on_hand)).toBe(10);expect(Number(stock[0].available)).toBe(10);expect(Number(stock[0].reserved)).toBe(0);
 const store=await(await page.request.get('/api/commerce/admin/settings')).json();const slug=`wms-shop-${data.stamp}`;expect((await page.request.put('/api/commerce/admin/settings',{headers:{Origin:origin},data:{...store,command_id:randomUUID(),slug,title:'Warehouse test shop',is_enabled:true,fulfilment:{...store.fulfilment,disclose_quantity:true}}})).status()).toBe(200);
 const catalogue=await(await page.request.get(`/api/public/stores/${slug}/products?q=${data.product.values.code}`)).json();expect(catalogue.items[0].availability.status).toBe('in_stock');expect(Number(catalogue.items[0].availability.available_quantity)).toBe(10);
 await view(page,'Inventory ledger');await choose(page,'Product',data.product.id,data.product.values.code);await expect(page.getByRole('cell',{name:data.order.code,exact:true}).first()).toBeVisible();await page.screenshot({path:'artifacts/step7-ledger.png',fullPage:true});
});

test('a lost GRN acknowledgement retries one command without duplicating inventory',async({page})=>{
 test.setTimeout(120000);const data=await setup(page);await page.goto('/wms');await receiveForm(page,data);let lost=true;let receipt='';
 await page.route('**/api/wms/receiving',async route=>{if(lost){lost=false;const result=await route.fetch();receipt=(await result.json()).id;await route.abort('failed');}else await route.continue();});
 await form(page).getByRole('button',{name:'Record warehouse action',exact:true}).click();await expect(page.getByRole('alert').first()).toBeVisible();await run(page);
 const operations=await(await page.request.get('/api/wms/operations?kind=receiving')).json();expect(operations.items.filter((r:{id:string})=>r.id===receipt)).toHaveLength(1);
 const stock=await(await page.request.get(`/api/wms/balances?product_id=${data.product.id}`)).json();expect(Number(stock[0].on_hand)).toBe(12);expect(Number(stock[0].available)).toBe(0);
});

test('another authorized reviewer approves opening stock and mobile viewport remains usable',async({page,browser})=>{
 test.setTimeout(120000);const data=await setup(page);await page.goto('/wms');await newOperation(page,'Request stock adjustment / opening stock');await choose(form(page),'Product',data.product.id,data.product.values.code);await choose(form(page),'Bin',data.bins.storage.id,data.bins.storage.values.code);await form(page).getByLabel('Quantity change',{exact:true}).fill('5');await form(page).getByLabel('Note',{exact:true}).fill('Signed opening stock count');const response=page.waitForResponse(r=>r.url().endsWith('/api/wms/adjustment')&&r.request().method()==='POST');await run(page);const operation=await(await response).json();await expect(page.getByText(/A different authorized person must approve or reject this stock variance/)).toBeVisible();
 const roles=await(await page.request.get('/api/admin/roles')).json();const role=roles.find((r:{code:string})=>r.code==='operations');const email=`wms-reviewer-${data.stamp}@example.com`;await post(page,'admin/users',{email,full_name:'Warehouse reviewer',password:'Browser-test-only!2026',is_active:true,role_ids:[role.id]});
 const context=await browser.newContext({baseURL:origin,viewport:{width:390,height:844}});const reviewer=await context.newPage();await login(reviewer,email);await reviewer.goto('/approvals');await reviewer.getByLabel('Search records',{exact:true}).fill(operation.code);await reviewer.getByRole('row').filter({hasText:operation.code}).getByRole('button',{name:'Review details',exact:true}).click();const detail=reviewer.getByRole('dialog');await detail.getByRole('button',{name:'Approve',exact:true}).click();await detail.getByLabel('Reason / clarification',{exact:true}).fill('Independent count agrees');await detail.getByRole('button',{name:'Submit',exact:true}).click();await expect(detail).toContainText('approved');expect(await reviewer.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);await reviewer.screenshot({path:'artifacts/step7-mobile-web-approval.png',fullPage:true});await context.close();
 const stock=await(await page.request.get(`/api/wms/balances?product_id=${data.product.id}`)).json();expect(Number(stock[0].available)).toBe(5);
});

test('field sales has no warehouse access or stock mutation permission',async({page})=>{
 await login(page,'browser-sales@example.com');await page.goto('/wms');await expect(page.getByRole('heading',{name:'Warehouse access required',exact:true})).toBeVisible();expect((await page.request.get('/api/wms/balances')).status()).toBe(403);expect((await page.request.post('/api/wms/adjustment',{headers:{Origin:origin},data:{}})).status()).toBe(403);
});
