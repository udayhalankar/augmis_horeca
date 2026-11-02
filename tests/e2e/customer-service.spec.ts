import {randomUUID} from 'node:crypto';
import {test,expect} from '@playwright/test';
import {setup,post} from './wms-fixtures';
import {chooseReference} from './reference-fixtures';

test('complaint modal displays the selected order, captures affected items and exposes private status tracking',async({page,browser})=>{
 test.setTimeout(150000);
 const f=await setup(page);
 await page.goto('/service');await expect(page.getByRole('heading',{name:'Customer service & returns',exact:true})).toBeVisible();
 await page.getByRole('tab',{name:'Cases & returns',exact:true}).click();
 await page.getByRole('button',{name:'Register complaint',exact:true}).click();
 const dialog=page.getByRole('dialog');await chooseReference(dialog,'Order',f.order.code,f.order.id);
 await expect(dialog.getByRole('region',{name:'Selected order details'})).toContainText(f.product.values.name);
 await expect(dialog.getByRole('region',{name:'Selected order details'})).toContainText(f.customer.values.name);
 await dialog.getByLabel('Category',{exact:true}).selectOption('late_delivery');
 await dialog.getByLabel('Subject',{exact:true}).fill('Delivery missed the agreed restaurant service window');
 await dialog.getByLabel('Description',{exact:true}).fill('Our restaurant needs these supplies before lunch service. The delivery has not arrived within the agreed window.');
 await dialog.getByLabel('Complainant',{exact:true}).fill('Ananya Menon');await dialog.getByLabel('Email',{exact:true}).fill('ananya@example.com');await dialog.getByLabel('Phone',{exact:true}).fill('+919800001234');
 await dialog.getByRole('checkbox',{name:'Affected item',exact:true}).check();
 await dialog.getByLabel('Affected quantity '+f.product.values.name,{exact:true}).fill('1');
 await dialog.getByLabel('Issue '+f.product.values.name,{exact:true}).fill('Required before lunch service; delivery is late.');
 await dialog.getByRole('button',{name:'Save service record',exact:true}).click();
 await expect(dialog.getByRole('heading',{name:/CASE-/})).toBeVisible();await expect(dialog).toContainText('Delivery missed the agreed restaurant service window');
 const tracking=await dialog.getByRole('link',{name:'Private complaint tracking link',exact:true}).getAttribute('href');expect(tracking).toContain('/support/track#');
 await expect(dialog.getByRole('heading',{name:'Notification history',exact:true})).toBeVisible();
 await dialog.getByRole('button',{name:'Add message',exact:true}).click();await dialog.getByLabel('Message',{exact:true}).fill('Private dispatch team investigation note.');await dialog.getByRole('checkbox',{name:'Public',exact:true}).uncheck();await dialog.getByRole('button',{name:'Save service record',exact:true}).click();
 const privateContext=await browser.newContext({baseURL:'http://127.0.0.1:3005'});
 try{const tracker=await privateContext.newPage();const url=new URL(tracking!);await tracker.goto('/support/track'+url.hash);await expect(tracker.getByRole('heading',{name:/CASE-/})).toBeVisible();await expect(tracker.getByText('Private dispatch team investigation note.',{exact:true})).toHaveCount(0);await expect(tracker.getByText('Status: open',{exact:true})).toBeVisible();}finally{await privateContext.close();}
 await dialog.getByRole('button',{name:'Record root cause / resolution',exact:true}).click();await dialog.getByLabel('Root cause',{exact:true}).fill('Dispatch route planning missed the agreed delivery window.');await dialog.getByLabel('Reference',{exact:true}).fill('Dispatch rescheduling agreement');await dialog.getByLabel('Message',{exact:true}).fill('We have agreed the revised delivery time with the restaurant.');await dialog.getByRole('button',{name:'Save service record',exact:true}).click();
 await dialog.getByRole('button',{name:'Close resolved case',exact:true}).click();await dialog.getByLabel('Message',{exact:true}).fill('The customer has confirmed the agreed delivery plan and closure.');await dialog.getByRole('button',{name:'Save service record',exact:true}).click();await expect(dialog.getByText('The customer has confirmed the agreed delivery plan and closure.',{exact:true})).toBeVisible();
 await page.screenshot({path:'artifacts/step12-case-browser.png'});
});

test('customer portal restricts order search to its linked account and supports a narrow screen',async({page})=>{
 test.setTimeout(120000);const f=await setup(page);const stamp=randomUUID().slice(0,8);
 const roles=await(await page.request.get('/api/admin/roles')).json();const role=roles.find((r:{code:string})=>r.code==='customer');
 const user=await post(page,'admin/users',{email:`service-customer-${stamp}@example.com`,full_name:'Restaurant service contact',password:'Browser-test-only!2026',is_active:true,role_ids:[role.id]});
 await post(page,'commerce/admin/access',{command_id:randomUUID(),user_id:user.id,customer_id:f.customer.id,is_active:true});
 await page.request.post('/api/auth/logout',{headers:{Origin:'http://127.0.0.1:3005'},data:{}});await post(page,'auth/login',{email:user.email,password:'Browser-test-only!2026'});
 await page.setViewportSize({width:390,height:844});await page.goto('/support');await expect(page.getByRole('heading',{name:'My complaints & returns',exact:true})).toBeVisible();await expect(page.getByRole('tab',{name:'Dashboard',exact:true})).toHaveCount(0);
 await page.getByRole('button',{name:'Register complaint',exact:true}).click();const dialog=page.getByRole('dialog');await chooseReference(dialog,'Order',f.order.code,f.order.id);await expect(dialog.getByRole('region',{name:'Selected order details'})).toContainText(f.product.values.name);
 const response=await page.request.get('/api/service/dashboard');expect(response.status()).toBe(403);
 await page.screenshot({path:'artifacts/step12-customer-mobile-browser.png'});
});
