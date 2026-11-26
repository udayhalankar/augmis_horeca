import {test,expect} from '@playwright/test';
import {login} from './wms-fixtures';
test('audit changes show a readable comparison with technical references separated',async({page})=>{
 await login(page);
 const before={id:'a1',company_id:'c1',kind:'low_inventory',enabled:true,version:1,last_run_at:'2026-11-23T10:00:00Z',due_hours:24};
 await page.route('**/api/admin/audit?*',route=>route.fulfill({json:{items:[{id:'audit1',action:'record.updated',entity_type:'work_rules',entity_id:'a1',actor_id:null,actor_roles:[],created_at:'2026-11-23T11:00:00Z',request_id:'database',before_data:before,after_data:{...before,last_run_at:'2026-11-23T11:00:00Z'},reference_labels:{}}],total:1,page:1,page_size:25}}));
 await page.goto('/admin/audit');await expect(page.getByText('1 field changed',{exact:true})).toBeVisible();await page.getByRole('button',{name:'View changes',exact:true}).click();
 const dialog=page.getByRole('dialog');await expect(dialog.getByRole('heading',{name:'Activity details',exact:true})).toBeVisible();await expect(dialog.getByRole('heading',{name:'Last checked',exact:true})).toBeVisible();await expect(dialog.getByText('Previous value',{exact:true})).toBeVisible();await expect(dialog.getByText('New value',{exact:true})).toBeVisible();await expect(dialog.locator('pre')).toHaveCount(0);await expect(dialog.getByText('Task due after (hours)',{exact:true})).toHaveCount(0);
 await page.screenshot({path:'artifacts/audit-readable-desktop.png'});await page.setViewportSize({width:390,height:844});await expect(dialog.getByRole('heading',{name:'Last checked',exact:true})).toBeVisible();expect(await dialog.locator('.audit-readable').evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);await page.screenshot({path:'artifacts/audit-readable-narrow.png'});
 await dialog.getByText('Technical details',{exact:true}).click();await expect(dialog.getByText('database',{exact:true})).toBeVisible();await dialog.getByRole('button',{name:'Close dialog',exact:true}).click();await expect(dialog).toHaveCount(0);
});
