import {test,expect} from '@playwright/test';
import {randomUUID} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {login,post,origin} from './wms-fixtures';
import {chooseReference} from './reference-fixtures';
test.setTimeout(120000);

test('common reporting functions show applicable filters and deferred features',async({page})=>{
 await login(page);await page.goto('/reports');await expect(page.getByRole('heading',{name:'Reports & Analytics',exact:true})).toBeVisible();await expect(page.getByRole('table',{name:undefined}).first()).toBeVisible();
 await expect(page.getByLabel('Period start',{exact:true})).toHaveValue('');
 await expect(page.getByLabel('Period end / balance as of',{exact:true})).toHaveValue('');
 const full=await(await page.request.get('/api/reports/run/sales-orders')).json();expect(full.all_history).toBe(true);expect(full.date_filters).toEqual({starts_on:null,ends_on:null});
 await expect(page.getByText(/Leave dates blank for all history/)).toBeVisible();
 await expect(page.getByText(/PDF\/print-ready output and scheduled reports are planned for later/)).toBeVisible();
 await page.getByRole('tab',{name:'Inventory',exact:true}).click();await expect(page.getByLabel('Report',{exact:true})).toHaveValue('stock-balances');await expect(page.getByRole('combobox',{name:'Product',exact:true})).toBeVisible();await expect(page.getByRole('combobox',{name:'Customer',exact:true})).toHaveCount(0);
 await page.getByLabel('Report',{exact:true}).selectOption('stock-ledger');await expect(page.getByRole('combobox',{name:'Responsible colleague role',exact:true})).toBeVisible();
 for(const name of ['CRM','Procurement','Logistics','Service']){await page.getByRole('tab',{name,exact:true}).click();await expect(page.getByLabel('Report',{exact:true})).toBeVisible();await expect(page.getByRole('button',{name:'Run report',exact:true})).toBeEnabled();}
 await page.getByRole('tab',{name:'Sales',exact:true}).click();await expect(page.getByRole('region',{name:'Report results',exact:true})).toBeVisible();await page.screenshot({path:'artifacts/step17-reporting-desktop.png',fullPage:true});
});

test('shared entity filters, server grouping and complete CSV/Excel downloads agree',async({page})=>{
 await login(page);const stamp=randomUUID().slice(0,8);
 // Reporting owns its input conditions; pricing scenarios change company policy.
 const policy=await(await page.request.get('/api/pricing/policy')).json();
 const configured=await page.request.put('/api/pricing/policy',{headers:{Origin:origin},data:{...policy,minimum_order:'0'}});
 expect(configured.status(),await configured.text()).toBe(200);
 const units=await(await page.request.get('/api/masters/lookups/uoms?q=EA')).json();const unit=units.find((u:{code:string})=>u.code==='EA').id;
 const terms=await(await page.request.get('/api/masters/lookups/payment-terms?q=NET7')).json();const term=terms.find((t:{code:string})=>t.code==='NET7').id;
 const users=await(await page.request.get('/api/admin/users?q=browser-sales%40example.com')).json();const executive=users.items.find((u:{email:string})=>u.email==='browser-sales@example.com');
 const territory=await post(page,'masters/territories',{code:'RPT-T-'+stamp,name:'Bengaluru report territory '+stamp});
 const customer=await post(page,'masters/customers',{code:'RPT-C-'+stamp,name:'Report cafe '+stamp,legal_name:'Report Cafe '+stamp+' LLP',territory_id:territory.id,sales_executive_id:executive.id,payment_term_id:term,credit_limit:'100000',billing_address:{line1:'12 MG Road',city:'Bengaluru',country:'India'}});
 const product=await post(page,'masters/products',{code:'RPT-P-'+stamp,name:'Report paper cups '+stamp,uom_id:unit,purchase_uom_id:unit,sales_uom_id:unit,standard_cost:'60',standard_selling_price:'100',gst_rate:'0'});
 for(let i=0;i<2;i++)await post(page,'sales/orders',{command_id:randomUUID(),customer_id:customer.id,delivery_method:'pickup',lines:[{product_id:product.id,quantity:'1'}]});
 await page.goto('/reports');await expect(page.getByRole('region',{name:'Report results',exact:true})).toBeVisible();
 await chooseReference(page,'Product',product.values.code,product.id);await chooseReference(page,'Territory',territory.values.code,territory.id);await chooseReference(page,'Customer',customer.values.code,customer.id);
 const roles=await(await page.request.get('/api/reports/lookups/sales-orders/role?q=Sales')).json();const role=roles.find((r:{code:string})=>r.code==='sales_executive');await chooseReference(page,'Responsible colleague role',role.name,role.id);
 await page.getByLabel('Group results by',{exact:true}).selectOption('customer');await page.getByRole('button',{name:'Run report',exact:true}).click();
 const table=page.getByRole('region',{name:'Report results',exact:true});await expect(table.getByRole('row')).toHaveCount(3);await expect(page.getByRole('region',{name:'Report groups',exact:true})).toContainText(customer.values.name);
 const csvEvent=page.waitForEvent('download');await page.getByRole('button',{name:'Export CSV',exact:true}).click();const csv=await csvEvent;expect(csv.suggestedFilename()).toMatch(/sales-orders.*\.csv$/);const text=await readFile((await csv.path())!,'utf8');expect(text.split(/\r?\n/).filter(Boolean)).toHaveLength(3);expect(text).toContain(product.values.name);
 const excelEvent=page.waitForEvent('download');await page.getByRole('button',{name:'Export Excel',exact:true}).click();const excel=await excelEvent;expect(excel.suggestedFilename()).toMatch(/\.xlsx$/);const bytes=await readFile((await excel.path())!);expect(bytes.subarray(0,2).toString()).toBe('PK');expect(bytes.includes(Buffer.from('xl/worksheets/sheet2.xml'))).toBeTruthy();
 await page.setViewportSize({width:390,height:844});await table.getByRole('button',{name:'View record',exact:true}).first().click();await expect(page.getByRole('dialog')).toContainText(product.values.name);await page.screenshot({path:'artifacts/step17-reporting-narrow.png'});await page.getByRole('button',{name:'Close dialog',exact:true}).click();
});

test('sales staff cannot run or export finance reports and reporting stays read-only',async({page})=>{
 await login(page,'browser-sales@example.com');await page.goto('/reports');await expect(page.getByRole('tab',{name:'Sales',exact:true})).toBeVisible();await expect(page.getByRole('tab',{name:'Finance',exact:true})).toHaveCount(0);
 expect((await page.request.get('/api/reports/run/finance-journal')).status()).toBe(403);expect((await page.request.get('/api/reports/export/finance-journal/xlsx')).status()).toBe(403);
 expect((await page.request.post('/api/reports/run/sales-orders',{headers:{Origin:origin},data:{}})).status()).toBe(404);
 expect((await page.request.get('/api/reports/export/sales-orders/pdf')).status()).toBe(404);
 await page.goto('/modules/reports');await expect(page).toHaveURL(/\/reports$/);
});
