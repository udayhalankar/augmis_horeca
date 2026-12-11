import {test,expect} from '@playwright/test';
import {execFileSync} from 'node:child_process';
import path from 'node:path';
import {login} from './wms-fixtures';
const shots='artifacts/';
function seed(stamp:string){const py=path.resolve('services/api/.venv/Scripts/python.exe');return JSON.parse(execFileSync(py,[path.resolve('tests/e2e/seed-supplier-leads.py'),stamp],{env:{...process.env}}).toString().trim().split('\n').pop()!) as {lead:string;token:string};}

test('supplier finder: review evidence, approve, invite once, and the supplier can opt out',async({page,browser})=>{test.setTimeout(150000);await page.setViewportSize({width:1500,height:1000});
 const stamp=String(Date.now());const ids=seed(stamp);await login(page);
 await page.goto('/admin/agents');await page.getByRole('link',{name:'Open supplier finder'}).click();await expect(page.getByRole('heading',{name:'Supplier finder',exact:true})).toBeVisible();
 await expect(page.getByText(/Web search needs OPENAI_API_KEY or GEMINI_API_KEY/)).toBeVisible();await expect(page.getByText('Supplier self-registration is open')).toBeVisible();
 const card=page.locator('.sf-lead').filter({hasText:`ABC Packaging ${stamp}`});await expect(card.getByText('92')).toBeVisible();await expect(card.getByText('GSTIN valid')).toBeVisible();
 await card.getByRole('button',{name:'Evidence and score'}).click();await expect(card.getByText('27AAPFU0939F1ZV',{exact:true})).toBeVisible();await expect(card.getByText(/passes the official check/)).toBeVisible();
 await page.screenshot({path:shots+'sf-lead.png',fullPage:false});
 await card.getByRole('button',{name:'Approve'}).click();await expect(page.getByRole('status')).toContainText('approved');
 await page.getByRole('button',{name:/^Approved/}).click();const approved=page.locator('.sf-lead').filter({hasText:`ABC Packaging ${stamp}`});
 await approved.getByRole('button',{name:'Invite to register'}).click();await expect(approved.getByText(/Invitation to register as a supplier/)).toBeVisible();
 await expect(approved.getByRole('combobox',{name:'Send to'})).toHaveValue(`sales@abc-${stamp}.example.in`);
 await page.screenshot({path:shots+'sf-invite.png'});
 await approved.getByRole('button',{name:'Copy and mark as sent'}).click();await expect(page.getByRole('status')).toContainText('recorded and copied');
 await page.getByRole('button',{name:/^Invited/}).click();await expect(page.locator('.sf-lead').filter({hasText:`ABC Packaging ${stamp}`})).toContainText('sent by hand');
 const supplier=await browser.newPage();await supplier.goto(`/supplier-opt-out/${ids.token}`);await expect(supplier.getByText(`Invited Foods ${stamp}`)).toBeVisible();
 await supplier.getByRole('button',{name:'Do not contact us again'}).click();await expect(supplier.getByRole('status')).toContainText('will not send');await supplier.close();
 await page.getByRole('tab',{name:'Opt-outs'}).click();await expect(page.locator('tr').filter({hasText:`invited-${stamp}.example.in`}).first()).toContainText('The supplier (opt-out link)');
});
