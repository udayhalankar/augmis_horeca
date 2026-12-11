import {test,expect} from '@playwright/test';
import {randomUUID} from 'node:crypto';
import {login,post,origin} from './wms-fixtures';
test.setTimeout(90000);

test('security policy, device table and password modal use the shared layout',async({page})=>{
 await login(page);await page.getByRole('button',{name:/^Account menu/}).click();await page.getByRole('menuitem',{name:'Security',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Security & sessions',exact:true})).toBeVisible();
 await expect(page.getByRole('heading',{name:'Your active sessions',exact:true})).toBeVisible();
 await expect(page.getByText(/Passwords: Use at least [0-9]+ characters, with letters and numbers, at least one capital letter and one special character/)).toBeVisible();
 await expect(page.getByRole('heading',{name:'Audit, retention & backup',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Change password',exact:true}).click();
 const modal=page.getByRole('dialog');await expect(modal).toBeVisible();await expect(modal.getByLabel('Current password',{exact:true})).toHaveAttribute('type','password');const minimum=String((await(await page.request.get('/api/security/policy')).json()).password_min_length);await expect(modal.getByLabel('New passphrase',{exact:true})).toHaveAttribute('minlength',minimum);
 await page.setViewportSize({width:390,height:844});await expect(modal.getByRole('button',{name:'Change password & sign out',exact:true})).toBeVisible();await page.screenshot({path:'artifacts/step18-security-narrow.png'});await modal.getByRole('button',{name:'Cancel',exact:true}).click();await expect(modal).toHaveCount(0);
});

test('revoking a second device immediately denies that access token',async({page,request})=>{
 await login(page);const client='Security device '+randomUUID().slice(0,8);
 const response=await request.post('http://127.0.0.1:8011/api/v1/auth/login',{data:{email:'browser-owner@example.com',password:'Browser-test-only!2026',client_name:client}});expect(response.status()).toBe(200);const pair=await response.json();
 await page.goto('/admin/security');const row=page.getByRole('row').filter({hasText:client});await expect(row).toBeVisible();await row.getByRole('button',{name:'Revoke session',exact:true}).click();await expect(row).toHaveCount(0);
 expect((await request.get('http://127.0.0.1:8011/api/v1/auth/me',{headers:{Authorization:'Bearer '+pair.access_token}})).status()).toBe(401);
 expect((await page.request.get('/api/security/policy')).status()).toBe(200);
});

test('sales staff can manage their sessions but cannot read company security evidence',async({page})=>{
 await login(page,'browser-sales@example.com');await page.goto('/admin/security');await expect(page.getByRole('heading',{name:'Security & sessions',exact:true})).toBeVisible();await expect(page.getByRole('heading',{name:'Audit, retention & backup',exact:true})).toHaveCount(0);
 expect((await page.request.get('/api/security/controls')).status()).toBe(403);expect((await page.request.get('/api/admin/audit')).status()).toBe(403);
 expect((await page.request.post('/api/security/password',{headers:{Origin:'https://untrusted.example'},data:{}})).status()).toBe(403);
});

test('password change signs out a dedicated test user and accepts only the new password',async({page})=>{
 await login(page);const roles=await(await page.request.get('/api/admin/roles')).json();const role=roles.find((r:{code:string})=>r.code==='sales_executive');const email='security-'+randomUUID().slice(0,8)+'@example.com';const old='Initial isolated passphrase!2026',fresh='Changed isolated passphrase!2026';
 await post(page,'admin/users',{email,full_name:'Security acceptance user',role_ids:[role.id],password:old});
 await page.getByRole('button',{name:/^Account menu/}).click();await page.getByRole('menuitem',{name:'Sign out',exact:true}).click();await expect(page).toHaveURL(/\/login$/);await page.getByLabel('Work email').fill(email);await page.getByLabel('Password',{exact:true}).fill(old);await page.getByRole('button',{name:'Sign in',exact:true}).click();await expect(page).toHaveURL(/\/dashboard$/);
 await page.goto('/admin/security');await page.getByRole('button',{name:'Change password',exact:true}).click();const dialog=page.getByRole('dialog');await dialog.getByLabel('Current password',{exact:true}).fill(old);await dialog.getByLabel('New passphrase',{exact:true}).fill(fresh);await dialog.getByRole('button',{name:'Change password & sign out',exact:true}).click();await expect(page).toHaveURL(/\/login$/);
 await page.getByLabel('Work email').fill(email);await page.getByLabel('Password',{exact:true}).fill(fresh);await page.getByRole('button',{name:'Sign in',exact:true}).click();await expect(page).toHaveURL(/\/dashboard$/);
 const eventsResponse=await page.request.get('/api/admin/audit');expect(eventsResponse.status()).toBe(403);
});
