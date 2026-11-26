import {test,expect} from '@playwright/test';
import {randomUUID} from 'node:crypto';
import {login,setup,post,origin} from './wms-fixtures';

test.setTimeout(90000);
test('business handoff table and readable detail use shared components',async({page})=>{
 const f=await setup(page);
 await page.goto('/events');await expect(page.getByRole('heading',{name:'Business events',exact:true})).toBeVisible();
 await page.getByLabel('Business event',{exact:true}).selectOption('sales_order.confirmed');
 const row=page.getByRole('row').filter({hasText:f.order.code});await expect(row).toBeVisible();await expect(row).toContainText('Pending');
 await row.getByRole('button',{name:'View handoff',exact:true}).click();const dialog=page.getByRole('dialog');await expect(dialog).toBeVisible();await expect(dialog.getByText(f.order.code,{exact:true})).toBeVisible();await expect(dialog.locator('pre')).toHaveCount(0);await expect(dialog.getByRole('button',{name:'Retry handoff'})).toHaveCount(0);
 await dialog.getByRole('button',{name:'Close',exact:true}).click();
 await page.getByRole('button',{name:'Automation settings',exact:true}).click();const settings=page.getByRole('dialog');await expect(settings.getByRole('combobox',{name:'Warehouse',exact:true})).toHaveCount(1);await expect(settings.locator('select')).toHaveCount(0);
 await settings.getByRole('combobox',{name:'Warehouse',exact:true}).fill('Unknown warehouse '+randomUUID());await settings.getByRole('button',{name:'Save automation settings'}).click();await expect(settings).toBeVisible();await expect(settings.getByRole('alert')).toContainText('No existing warehouse matches');
 await page.setViewportSize({width:390,height:844});await expect(settings.getByRole('button',{name:'Cancel',exact:true})).toBeVisible();await page.screenshot({path:'artifacts/step19-events-narrow.png'});await settings.getByRole('button',{name:'Cancel',exact:true}).click();
 expect((await page.request.post('/api/events/publish',{headers:{Origin:origin},data:{}})).status()).toBe(404);
});

test('accepted stock event shows its outcome without JSON',async({page})=>{
 const f=await setup(page);
 await post(page,'wms/receiving',{command_id:randomUUID(),supplier_id:f.supplier.id,supplier_po_reference:'EVENT-PO',delivery_reference:randomUUID(),bin_id:f.bins.receiving.id,lines:[{product_id:f.product.id,expected_quantity:5,received_quantity:5}]});
 const qc=await post(page,'wms/qc',{command_id:randomUUID(),product_id:f.product.id,bin_id:f.bins.receiving.id,accepted_quantity:5,note:'Business-event browser QC'});
 await page.goto('/events');await page.getByLabel('Business event',{exact:true}).selectOption('grn.accepted');const row=page.getByRole('row').filter({hasText:qc.code});await expect(row).toContainText('Processed');await row.getByRole('button',{name:'View handoff'}).click();const dialog=page.getByRole('dialog');await expect(dialog.getByRole('heading',{name:'Outcome',exact:true})).toBeVisible();await expect(dialog.getByRole('region',{name:'Handoff details'}).last()).toContainText('Accepted');await expect(dialog.locator('pre')).toHaveCount(0);await dialog.getByRole('button',{name:'Close',exact:true}).click();
});

test('sales staff cannot read or retry administrative handoffs',async({page})=>{
 await login(page,'browser-sales@example.com');expect((await page.request.get('/api/events/catalog')).status()).toBe(403);expect((await page.request.get('/api/events/items')).status()).toBe(403);expect((await page.request.put('/api/events/policy',{headers:{Origin:origin},data:{version:1}})).status()).toBe(403);await expect(page.getByRole('link',{name:'Business events',exact:true})).toHaveCount(0);
});


test('Logistics can confirm draft delivery collection terms in the shared modal',async({page})=>{
 const f=await setup(page);
 await post(page,'wms/receiving',{command_id:randomUUID(),supplier_id:f.supplier.id,supplier_po_reference:'COLLECTION-PO',delivery_reference:randomUUID(),bin_id:f.bins.receiving.id,lines:[{product_id:f.product.id,expected_quantity:5,received_quantity:5}]});
 await post(page,'wms/qc',{command_id:randomUUID(),product_id:f.product.id,bin_id:f.bins.receiving.id,accepted_quantity:5,note:'Collection terms test QC'});
 await post(page,'wms/putaway',{command_id:randomUUID(),product_id:f.product.id,source_bin_id:f.bins.receiving.id,target_bin_id:f.bins.storage.id,quantity:5});
 let order=await post(page,`wms/orders/${f.order.id}/reserve`,{command_id:randomUUID(),version:f.order.version,warehouse_id:f.wh.id});
 order=await post(page,`wms/orders/${order.id}/pick`,{command_id:randomUUID(),version:order.version,staging_bin_id:f.bins.dispatch.id,reservation_ids:order.reservations.map((r:{id:string})=>r.id)});
 order=await post(page,`wms/orders/${order.id}/pack`,{command_id:randomUUID(),version:order.version,cartons:1,weight_kg:2,packing_reference:'TERMS-PACK'});
 const today=(await(await page.request.get('/api/sales/overview')).json()).today;
 const delivery=await post(page,'logistics/deliveries',{command_id:randomUUID(),order_id:order.id,planned_date:today,latitude:12.97,longitude:77.59});
 await page.goto('/logistics');await page.getByRole('tab',{name:'Deliveries',exact:true}).click();await page.getByRole('button',{name:'Open '+delivery.code,exact:true}).click();await page.getByRole('button',{name:'Confirm collection terms',exact:true}).click();
 const modal=page.getByRole('dialog');await expect(modal.getByRole('heading',{name:'Confirm collection terms',exact:true})).toBeVisible();await modal.getByLabel(/cod due/i).fill('100');await modal.getByLabel('Reference',{exact:true}).fill('Verified customer collection agreement');await modal.getByRole('button',{name:'Save record',exact:true}).click();await expect(modal).toHaveCount(0);await expect(page.getByRole('row').filter({hasText:delivery.code})).toContainText(/100(?:\.0+)? \/ 0(?:\.0+)?/);
});
