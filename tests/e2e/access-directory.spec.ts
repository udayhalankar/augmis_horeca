import {test,expect} from '@playwright/test';
import {login} from './procurement-fixtures';

test('users and roles directory keeps search pagination modals and read-only system roles',async({page})=>{
 const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
 await login(page);await page.goto('/admin/users');
 await expect(page.getByRole('heading',{name:'Users & Roles',exact:true})).toBeVisible();
 await expect(page.getByRole('region',{name:'User directory',exact:true})).toBeVisible();
 await expect(page.getByRole('button',{name:'Directory view',exact:true})).toHaveAttribute('aria-pressed','true');
 await page.getByLabel('Search administration records').fill('browser-owner@example.com');await page.getByRole('button',{name:'Search',exact:true}).click();
 const directory=page.getByRole('region',{name:'User directory',exact:true});await expect(directory.getByRole('row')).toHaveCount(2);await expect(directory).toContainText('Browser Owner');
 await expect(page.getByRole('button',{name:'Next',exact:true})).toBeDisabled();
 await page.getByRole('button',{name:'Table view',exact:true}).click();await expect(directory).toContainText('browser-owner@example.com');
 await directory.getByRole('button',{name:'Edit',exact:true}).click();const dialog=page.getByRole('dialog');await expect(dialog.getByLabel('Full name',{exact:true})).toHaveValue('Browser Owner');await dialog.getByRole('button',{name:'Cancel',exact:true}).click();
 await page.getByRole('button',{name:'Directory view',exact:true}).click();
 await page.screenshot({path:'artifacts/users-roles-directory-desktop.png',fullPage:true});
 await page.setViewportSize({width:390,height:844});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
 await page.getByRole('button',{name:'+ Add user',exact:true}).click();await expect(page.getByRole('dialog').getByLabel('Full name',{exact:true})).toBeVisible();await page.getByRole('dialog').getByRole('button',{name:'Cancel',exact:true}).click();
 await page.screenshot({path:'artifacts/users-roles-directory-mobile.png',fullPage:true});
 await page.getByRole('navigation',{name:'Users and roles',exact:true}).getByRole('link',{name:'Roles & permissions',exact:true}).click();
 await page.getByRole('button',{name:'View',exact:true}).first().click();await expect(page.getByRole('dialog')).toContainText('This system role is read only');await expect(page.getByRole('dialog').getByRole('button',{name:'Save changes',exact:true})).toHaveCount(0);await page.getByRole('dialog').getByRole('button',{name:'Close',exact:true}).click();
 await page.setViewportSize({width:1440,height:1000});await page.screenshot({path:'artifacts/users-roles-roles-desktop.png',fullPage:true});
 await page.getByRole('button',{name:'Table view',exact:true}).click();await expect(page.getByRole('region',{name:'Roles directory',exact:true})).toBeVisible();
 await page.goto('/admin/sequences');await expect(page.getByRole('group',{name:'Directory layout'})).toHaveCount(0);await expect(page.getByRole('heading',{name:'Numbering sequences',exact:true})).toBeVisible();
 expect(errors).toEqual([]);
});
