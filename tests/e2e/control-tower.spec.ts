import {test,expect} from '@playwright/test';
import {randomUUID} from 'node:crypto';
import {towerValue,type TowerReport} from '@nexahoreca/api-client';
import {login,post,origin} from './wms-fixtures';
test.setTimeout(120000);

test('executive KPIs match the API, all function tabs and source dialogs work',async({page})=>{
 await login(page);await page.goto('/control-tower');
 await expect(page.getByRole('heading',{name:'Executive Control Tower',exact:true})).toBeVisible();
 await expect(page.getByRole('button',{name:/Net revenue/})).toBeVisible({timeout:45000});
 const response=await page.request.get('/api/control-tower/report');expect(response.status()).toBe(200);const report:TowerReport=await response.json();
 const revenue=report.metrics.find(m=>m.key==='revenue')!;
 await expect(page.getByRole('button',{name:/Net revenue/})).toContainText(towerValue(revenue,report.currency));
 await page.getByRole('button',{name:/Net revenue/}).click();const dialog=page.getByRole('dialog');
 await expect(dialog.getByText(revenue.basis,{exact:true})).toBeVisible();await expect(dialog.getByRole('table')).toBeVisible({timeout:45000});
 await dialog.getByRole('button',{name:'Close dialog',exact:true}).click();
 for(const label of Object.values(report.sections)){await page.getByRole('tab',{name:label,exact:true}).click();await expect(page.getByRole('tabpanel')).toBeVisible();}
 await page.getByRole('tab',{name:'Finance',exact:true}).click();await expect(page.getByRole('button',{name:/Accounts receivable/})).toBeVisible();
 await page.screenshot({path:'artifacts/step16-finance-dashboard.png',fullPage:true});
});

test('confirmed demand drills to the actual order, including on a narrow display',async({page})=>{
 await login(page);const stamp=randomUUID().slice(0,8);
 const uoms=await(await page.request.get('/api/masters/lookups/uoms?q=EA')).json();const ea=uoms.find((r:{code:string})=>r.code==='EA').id;
 const terms=await(await page.request.get('/api/masters/lookups/payment-terms?q=NET7')).json();const term=terms.find((r:{code:string})=>r.code==='NET7').id;
 const product=await post(page,'masters/products',{code:'TOWER-P-'+stamp,name:'Executive test packaging '+stamp,uom_id:ea,purchase_uom_id:ea,sales_uom_id:ea,standard_cost:'60',standard_selling_price:'100',gst_rate:'0'});
 const customer=await post(page,'masters/customers',{code:'TOWER-C-'+stamp,name:'Executive test cafe '+stamp,legal_name:'Executive Test Cafe '+stamp+' LLP',payment_term_id:term,credit_limit:'100000',billing_address:{line1:'12 MG Road',city:'Bengaluru',country:'India'}});
 const order=await post(page,'sales/orders',{command_id:randomUUID(),customer_id:customer.id,delivery_method:'pickup',lines:[{product_id:product.id,quantity:'1'}]});
 await post(page,'sales/orders/'+order.id+'/confirm',{command_id:randomUUID(),version:order.version});
 await page.setViewportSize({width:390,height:844});await page.goto('/control-tower');
 await page.getByRole('button',{name:/Confirmed orders/}).click();const dialog=page.getByRole('dialog');await expect(dialog.getByRole('table')).toBeVisible({timeout:45000});
 // Newest confirmed demand appears first without depending on a clean test database.
 const row=dialog.getByRole('row').filter({hasText:order.code});await expect(row).toBeVisible();await row.getByRole('button',{name:'View transaction',exact:true}).click();await expect(dialog.getByRole('heading',{name:'Transaction · '+order.code,exact:true})).toBeVisible();
 await page.screenshot({path:'artifacts/step16-transaction-narrow.png'});await dialog.getByRole('button',{name:'Close dialog',exact:true}).click();await expect(dialog).toHaveCount(0);
});

test('sales users cannot access executive data and control tower accepts no writes',async({page})=>{
 await login(page,'browser-sales@example.com');expect((await page.request.get('/api/control-tower/report')).status()).toBe(403);
 await page.goto('/control-tower');await expect(page.getByText('Control Tower access requires the Owner / Executive permission.',{exact:true})).toBeVisible();
 await page.context().clearCookies();await login(page);const write=await page.request.post('/api/control-tower/report',{headers:{Origin:origin},data:{}});expect(write.status()).toBe(404);
 await page.goto('/modules/owner');await expect(page).toHaveURL(/\/control-tower$/);
});
