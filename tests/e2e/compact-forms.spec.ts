import {test,expect} from '@playwright/test';
import {login} from './procurement-fixtures';

test('compact shared forms keep modal controls accessible and all adopted forms inherit the same compact layout',async({page})=>{
 await login(page);await page.setViewportSize({width:1440,height:1000});
 for(const [path,button,name,field] of [['/admin/users','+ Add user','New user','Full name'],['/admin/roles','+ Add role','New role','Name'],['/admin/organisation','+ Org Unit','Add organisation unit','Unit name']]){
  await page.goto(path);await page.getByRole('button',{name:button,exact:true}).click();const dialog=page.getByRole('dialog',{name,exact:true});
  await expect(dialog).toHaveClass(/ui-form-dialog/);const box=await dialog.boundingBox();expect(box!.width).toBeLessThanOrEqual(761);
  await expect(dialog.getByLabel(field,{exact:true})).toBeVisible();await expect(dialog.getByRole('button',{name:'Cancel',exact:true})).toBeVisible();
  expect(await dialog.locator('.ui-field-label').first().evaluate(e=>getComputedStyle(e).textTransform)).toBe('none');
  await page.screenshot({path:'artifacts/compact-form-'+path.split('/').at(-1)+'.png',fullPage:true});
  await page.keyboard.press('Escape');await expect(dialog).toHaveCount(0);await expect(page.getByRole('button',{name:button,exact:true})).toBeFocused();
 }
 await page.goto('/admin/users');await page.setViewportSize({width:390,height:844});await page.getByRole('button',{name:'+ Add user',exact:true}).click();
 const mobile=page.getByRole('dialog');expect(await mobile.evaluate(e=>e.scrollWidth<=e.clientWidth+1)).toBe(true);await expect(mobile.getByRole('button',{name:'Cancel',exact:true})).toBeVisible();
 await page.screenshot({path:'artifacts/compact-form-mobile.png',fullPage:true});await mobile.getByRole('button',{name:'Cancel',exact:true}).click();
 await page.setViewportSize({width:1440,height:1000});await page.goto('/masters/product-categories');await page.getByRole('button',{name:'+ Add Product category',exact:true}).click();
 const existing=page.getByRole('dialog');await expect(existing).toHaveClass(/ui-form-dialog/);expect((await existing.boundingBox())!.width).toBeLessThanOrEqual(761);
 expect(await existing.locator('.form-grid').first().evaluate(e=>getComputedStyle(e).gridTemplateColumns.split(' ').length)).toBe(2);
 await expect(existing.locator('.ui-form-dialog-footer').getByRole('button',{name:'Save record',exact:true})).toBeVisible();
 expect(await existing.locator('.ui-field-label').first().evaluate(e=>getComputedStyle(e).textTransform)).toBe('none');
 await existing.getByRole('button',{name:'Save record',exact:true}).click();
 await expect(existing).toBeVisible();expect(await existing.locator('form').evaluate((e:HTMLFormElement)=>e.checkValidity())).toBe(false);
 await page.screenshot({path:'artifacts/shared-form-product-desktop.png',fullPage:true});
 await page.setViewportSize({width:390,height:844});expect(await existing.evaluate(e=>e.scrollWidth<=e.clientWidth+1)).toBe(true);
 await existing.locator('.ui-form-dialog-footer').getByRole('button',{name:'Close',exact:true}).click();await expect(existing).toHaveCount(0);

});
