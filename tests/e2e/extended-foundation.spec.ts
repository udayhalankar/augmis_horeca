import {test,expect} from '@playwright/test';
import {setup,post,form,save,origin} from './procurement-fixtures';
import {chooseReference} from './reference-fixtures';

test('shared business navigation and compact ad hoc service request retain budget and attachments',async({page})=>{
 test.setTimeout(120000);const data=await setup(page);
 const navigation=page.getByRole('navigation',{name:'Main navigation'});
 await expect(navigation.getByRole('region',{name:'Sales / O2C',exact:true})).toBeVisible();
 await expect(navigation.getByRole('button',{name:'Enterprise / Control Tower',exact:true})).toHaveAttribute('aria-expanded','true');   // only Control Tower is open at first
 await expect(navigation.getByRole('button',{name:'Sales / O2C',exact:true})).toHaveAttribute('aria-expanded','false');
 await navigation.getByRole('button',{name:'Supply Chain',exact:true}).click();await expect(navigation.getByRole('button',{name:'Enterprise / Control Tower',exact:true})).toHaveAttribute('aria-expanded','false');
 const supply=navigation.getByRole('region',{name:'Supply Chain',exact:true});await expect(supply.getByRole('region',{name:'SRM & Sourcing',exact:true})).toBeVisible();await expect(supply.getByRole('region',{name:'Purchasing / P2P',exact:true})).toBeVisible();
 await page.goto('/procurement/sourcing');await expect(page.getByRole('tab',{name:'RFQs',exact:true})).toHaveAttribute('aria-selected','true');await expect(page.getByRole('tab',{name:'Requisitions',exact:true})).toHaveCount(0);
 const category=await post(page,'masters/product-categories',{code:'SERVICE-'+data.stamp,name:'Facility services '+data.stamp});
 await page.goto('/procurement/purchasing');await expect(page.getByRole('tab',{name:'RFQs',exact:true})).toHaveCount(0);
 await page.getByRole('button',{name:'Manual purchase requirement',exact:true}).click();await expect(page).toHaveURL(/form=adhoc-requirements/);await expect(page.getByRole('heading',{name:'Manual purchase requirement',exact:true})).toBeVisible();await expect(page.getByLabel('Upload documents',{exact:true})).toBeAttached();
 await form(page).getByLabel('Description',{exact:true}).fill('Annual facility hygiene treatment '+data.stamp);await form(page).getByLabel('Item type',{exact:true}).selectOption('service');
 await chooseReference(form(page),'Category',category.values.code,category.id);await chooseReference(form(page),'Warehouse',data.wh.values.code,data.wh.id);await chooseReference(form(page),'Request UOM','EA',data.product.values.uom_id);
 await form(page).getByLabel('Quantity',{exact:true}).fill('1');await form(page).getByLabel('Estimated unit cost',{exact:true}).fill('1000');await form(page).getByLabel('GST %',{exact:true}).fill('18');await form(page).getByLabel('HSN / SAC',{exact:true}).fill('998531');
 await form(page).getByLabel('Purpose',{exact:true}).fill('Annual independent facility hygiene contract');await form(page).getByLabel('Department',{exact:true}).fill('Kitchen operations');await form(page).getByLabel('Budget reference',{exact:true}).fill('OPS-2026-27');await form(page).getByLabel('Service scope',{exact:true}).fill('One completed treatment and independently verified completion report');await form(page).getByLabel('Needed on',{exact:true}).fill(data.due);
 await page.setViewportSize({width:390,height:844});expect(await form(page).evaluate(e=>e.scrollWidth<=e.clientWidth+1)).toBe(true);await page.screenshot({path:'artifacts/es01-05-adhoc-mobile.png'});
 const request=await save(page,'srm/adhoc-requirements');expect(request.product_id).toBeNull();const row=page.getByRole('row').filter({hasText:request.code});await expect(row).toContainText('Non-catalogue');await row.getByRole('button',{name:'Details / attachments',exact:true}).click();await expect(page.getByRole('dialog')).toContainText('OPS-2026-27');await expect(page.getByRole('dialog').getByRole('link',{name:'Related documents',exact:true})).toHaveAttribute('href',/entity=purchase_requirement/);await page.keyboard.press('Escape');
 await row.getByRole('button',{name:'Requisition '+request.code,exact:true}).click();const pr=await save(page,'srm/requisitions');expect(Number(pr.total_amount)).toBe(1180);await expect(page.getByRole('heading',{name:'Request purpose and budget',exact:true})).toBeVisible();await expect(page.getByText('Kitchen operations · OPS-2026-27',{exact:true})).toBeVisible();
});

test('enabled site and product create one approval-pending PR with a readable coverage drill-through',async({page})=>{
 test.setTimeout(120000);const data=await setup(page);
 let response=await page.request.put('/api/masters/warehouses/'+data.wh.id,{headers:{Origin:origin},data:{...data.wh.values,replenishment_enabled:true}});expect(response.status(),await response.text()).toBe(200);
 response=await page.request.put('/api/masters/products/'+data.product.id,{headers:{Origin:origin},data:{...data.product.values,auto_replenish:true,target_stock:'12',reorder_level:'0',purchase_pack:'5',minimum_purchase:'1',buyer_id:data.users.buyer.id}});expect(response.status(),await response.text()).toBe(200);
 const results=await(await page.request.get('/api/srm/replenishment')).json();const evaluation=results.items.find((r:{product_code:string;warehouse_name:string})=>r.product_code===data.product.values.code&&r.warehouse_name===data.wh.values.name);expect(evaluation.state).toBe('submitted');const code=evaluation.evidence.requisition_code;
 let requests=await(await page.request.get('/api/srm/documents/requisitions?q='+code)).json();expect(requests.items).toHaveLength(1);expect(requests.items[0].status).toBe('pending_approval');expect(Number(requests.items[0].lines[0].base_quantity)).toBe(15);
 await page.goto('/procurement/purchasing?section=replenishment');await expect(page.getByRole('tab',{name:'Replenishment',exact:true})).toHaveAttribute('aria-selected','true');const evaluated=page.waitForResponse(r=>r.url().endsWith('/api/srm/replenishment/evaluate')&&r.request().method()==='POST');await page.getByRole('button',{name:'Evaluate replenishment',exact:true}).click();expect((await evaluated).status()).toBe(200);
 const row=page.getByRole('row').filter({hasText:data.product.values.code}).filter({hasText:data.wh.values.name});await expect(row).toContainText('covered');await row.getByRole('button',{name:'Calculation',exact:true}).click();const modal=page.getByRole('dialog');await expect(modal).toContainText('15');await modal.getByRole('link',{name:code,exact:true}).click();await expect(page.getByRole('tab',{name:'Requisitions',exact:true})).toHaveAttribute('aria-selected','true');await expect(page.getByLabel('Search procurement',{exact:true})).toHaveValue(code);
 requests=await(await page.request.get('/api/srm/documents/requisitions?q='+code)).json();expect(requests.items).toHaveLength(1);await page.screenshot({path:'artifacts/es01-05-replenishment-pr.png',fullPage:true});
});
