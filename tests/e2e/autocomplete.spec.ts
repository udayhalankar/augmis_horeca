import {test,expect} from '@playwright/test';
import {login} from './wms-fixtures';
import {chooseReference} from './reference-fixtures';

// The generic master form is exercised on Product categories; Products use the full-page catalogue editor.
test('one autocomplete input selects with keyboard and rejects edited or unknown values',async({page})=>{
 await login(page);await page.goto('/masters/product-categories');await page.getByRole('button',{name:'+ Add Product category',exact:true}).click();const dialog=page.getByRole('dialog');
 const input=dialog.getByRole('combobox',{name:'Parent category',exact:true});
 await expect(dialog.locator('select[aria-label="Parent category"]')).toHaveCount(0);await expect(dialog.getByRole('textbox',{name:'Search Parent category',exact:true})).toHaveCount(0);
 await input.fill('Cups');await expect(dialog.getByRole('option').filter({hasText:'Cups'}).first()).toBeVisible();await input.press('ArrowDown');await input.press('Enter');await expect(input).toHaveValue(/Cups/);await expect(input).toHaveAttribute('aria-expanded','false');
 await input.fill('unknown-category-that-does-not-exist');await expect(dialog.getByRole('alert')).toContainText('No existing parent category matches');expect(await input.evaluate((e:HTMLInputElement)=>e.validity.valid)).toBe(false);
 await page.screenshot({path:'artifacts/autocomplete-validation-browser.png',fullPage:true});
 await input.press('Escape');await expect(dialog).toBeVisible();await expect(input).toHaveAttribute('aria-expanded','false');
 await dialog.getByRole('button',{name:'Clear Parent category',exact:true}).click();await expect(input).toHaveValue('');
});

test('an unmatched optional reference blocks saving and multi-selection uses removable chips',async({page})=>{
 await login(page);await page.goto('/masters/product-categories');await page.getByRole('button',{name:'+ Add Product category',exact:true}).click();const dialog=page.getByRole('dialog');await dialog.getByLabel('Name',{exact:true}).fill(`Autocomplete category ${Date.now()}`);
 const category=dialog.getByRole('combobox',{name:'Parent category',exact:true});await category.fill('unmatched-category-xyz');await expect(dialog.getByRole('alert')).toContainText('No existing parent category matches');
 let writes=0;page.on('request',r=>{if(r.method()==='POST'&&r.url().endsWith('/api/masters/product-categories'))writes++;});await dialog.getByRole('button',{name:'Save record',exact:true}).click();expect(writes).toBe(0);expect(await category.evaluate((e:HTMLInputElement)=>e.validity.valid)).toBe(false);
 await dialog.getByRole('button',{name:'Clear Parent category',exact:true}).click();await expect(category).toHaveValue('');await dialog.getByRole('button',{name:'Close dialog',exact:true}).click();
 await page.goto('/admin/roles');await page.getByRole('button',{name:'+ Add role',exact:true}).click();await chooseReference(page,'Permissions','masters.view','masters.view');await chooseReference(page,'Permissions','masters.products.view','masters.products.view');
 await page.setViewportSize({width:390,height:844});
 const chips=page.locator('.ui-reference-chip');await expect(chips).toHaveCount(2);await chips.first().getByRole('button').click();await expect(chips).toHaveCount(1);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);await page.screenshot({path:'artifacts/autocomplete-chips-mobile-browser.png',fullPage:true});
});
