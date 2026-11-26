import {randomUUID} from 'node:crypto';
import {test,expect} from '@playwright/test';
import {login,post,origin} from './procurement-fixtures';
import {chooseReference} from './reference-fixtures';

test('organisation units positions assignments and retained history keep security roles unchanged',async({page})=>{
 test.setTimeout(120000);const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));await login(page);
 const me=await(await page.request.get('/api/auth/me')).json();const stamp=Date.now();
 await page.goto('/admin/organisation');await expect(page.getByRole('heading',{name:'Organisation',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'+ Org Unit',exact:true}).click();let modal=page.getByRole('dialog');
 await modal.getByLabel('Unit name',{exact:true}).fill('Western Sales '+stamp);await modal.getByLabel('Unit type',{exact:true}).selectOption('Division');await modal.getByRole('button',{name:'Save organisation record',exact:true}).click();await expect(modal).toHaveCount(0);
 let data=await(await page.request.get('/api/admin/organisation')).json();const unit=data.units.find((r:{name:string})=>r.name==='Western Sales '+stamp);
 const root=page.locator('.organisation-unit').filter({has:page.locator('summary > .organisation-identity > strong',{hasText:'Western Sales '+stamp})});
 await root.getByRole('button',{name:'+ Sub-Unit',exact:true}).click();modal=page.getByRole('dialog');await modal.getByLabel('Unit name',{exact:true}).fill('Pune Field Sales '+stamp);await modal.getByRole('button',{name:'Save organisation record',exact:true}).click();await expect(modal).toHaveCount(0);
 data=await(await page.request.get('/api/admin/organisation')).json();const child=data.units.find((r:{name:string})=>r.name==='Pune Field Sales '+stamp);
 const unitRow=page.locator('.organisation-unit').filter({has:page.locator('summary > .organisation-identity > strong',{hasText:'Pune Field Sales '+stamp})}).last();
 await unitRow.getByRole('button',{name:'+ Position',exact:true}).click();modal=page.getByRole('dialog');await modal.getByLabel('Position title',{exact:true}).fill('Regional Sales Head '+stamp);await modal.getByLabel('Position type',{exact:true}).selectOption('Head');await modal.getByRole('button',{name:'Save organisation record',exact:true}).click();await expect(modal).toHaveCount(0);
 await unitRow.getByRole('button',{name:'+ Assign',exact:true}).click();modal=page.getByRole('dialog');await chooseReference(modal,'User','browser-owner@example.com',me.id);await modal.getByRole('button',{name:'Save organisation record',exact:true}).click();await expect(modal).toHaveCount(0);
 data=await(await page.request.get('/api/admin/organisation')).json();const position=data.positions.find((r:{name:string})=>r.name==='Regional Sales Head '+stamp);expect(position.unit_id).toBe(child.id);expect(child.parent_id).toBe(unit.id);
 const occupied=page.locator('.organisation-position').filter({hasText:'Regional Sales Head '+stamp});await expect(occupied).toContainText('Browser Owner');await occupied.locator('summary').first().click();await expect(occupied.getByRole('region',{name:'Regional Sales Head '+stamp+' assignment history'})).toContainText('Current');
 await occupied.getByRole('button',{name:'Edit assignment for Browser Owner',exact:true}).click();modal=page.getByRole('dialog');await modal.getByLabel('Cancel assignment',{exact:true}).check();await modal.getByLabel('Cancellation reason',{exact:true}).fill('UAT assignment correction; retain history');await modal.getByRole('button',{name:'Save organisation record',exact:true}).click();await expect(modal).toHaveCount(0);await expect(occupied).toContainText('Cancelled');await expect(occupied).toContainText('Vacant');
 const after=await(await page.request.get('/api/auth/me')).json();expect(after.roles).toEqual(me.roles);expect(after.permissions).toEqual(me.permissions);
 const duplicate=await page.request.post('/api/admin/organisation/positions',{headers:{Origin:origin},data:{command_id:randomUUID(),name:'Conflicting head',unit_id:child.id,position_type:'Head'}});expect(duplicate.status()).toBe(409);
 await page.screenshot({path:'artifacts/organisation-desktop.png',fullPage:true});await page.setViewportSize({width:390,height:844});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);await page.screenshot({path:'artifacts/organisation-mobile.png',fullPage:true});
 expect(errors).toEqual([]);
});
