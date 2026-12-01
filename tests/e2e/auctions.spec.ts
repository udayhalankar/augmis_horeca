import {randomUUID} from 'node:crypto';
import {test,expect} from '@playwright/test';
import {setup,account} from './procurement-fixtures';
import {post,origin,login} from './wms-fixtures';
import {chooseReference} from './reference-fixtures';

test('auction configuration uses shared modal, independent inbox approval, publication and controlled revision',async({page,browser})=>{
 test.setTimeout(180000);
 const data=await setup(page);const reviewer=await account(browser,data.users.procurement_manager.email);
 try{
  const demand=await post(page,'srm/requirements',{command_id:randomUUID(),product_id:data.product.id,warehouse_id:data.wh.id,quantity:12,needed_on:data.due});
  let pr=await post(page,'srm/requisitions',{command_id:randomUUID(),needed_on:data.due,lines:[{requirement_id:demand.id,quantity:12}]});
  pr=await post(page,`srm/documents/${pr.id}/submit`,{command_id:randomUUID(),version:pr.version});
  pr=await post(reviewer.page,`srm/documents/${pr.id}/review`,{command_id:randomUUID(),version:pr.version,decision:'approve',note:'Independent sourcing authorization'});
  let rfq=await post(page,'srm/rfqs',{command_id:randomUUID(),requisition_id:pr.id,closes_on:data.today,supplier_ids:[data.supplier.id]});
  rfq=await post(page,`srm/documents/${rfq.id}/distribute`,{command_id:randomUUID(),version:rfq.version});
  await page.goto('/auctions');await expect(page.getByRole('heading',{name:'Reverse auctions',exact:true})).toBeVisible();
  const supply=page.getByRole('region',{name:'Supply Chain',exact:true});await expect(supply.getByRole('link',{name:'Reverse auctions',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Create auction',exact:true}).click();let dialog=page.getByRole('form',{name:'Auction configuration'});
  await dialog.getByLabel('Auction title',{exact:true}).fill('Packaging reverse auction '+data.stamp);
  await chooseReference(dialog,'Approved PR / RFQ',rfq.code,rfq.id);
  await expect(dialog.getByRole('region',{name:'Auction source products',exact:true})).toContainText(data.product.values.name);
  await chooseReference(dialog,'Fixed payment terms',data.term.code,data.term.id);
  await dialog.getByLabel('Required delivery date',{exact:true}).fill(data.due);
  const future=new Date();future.setUTCDate(future.getUTCDate()+1);const opening=future.toISOString().slice(0,10)+'T10:00';const closing=future.toISOString().slice(0,10)+'T12:00';
  await dialog.getByLabel('Opening date and time',{exact:true}).fill(opening);await dialog.getByLabel('Closing date and time',{exact:true}).fill(closing);
  await dialog.getByLabel('Starting lot price (₹, excluding GST)',{exact:true}).fill('10000');
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
  await page.screenshot({path:'artifacts/step24-auction-form-narrow.png'});
  await page.setViewportSize({width:1280,height:900});
  const createResponse=page.waitForResponse(r=>r.url().endsWith('/api/auctions')&&r.request().method()==='POST');
  await dialog.getByRole('button',{name:'Save auction configuration',exact:true}).click();const created=await(await createResponse).json();expect(created.code).toMatch(/^RA/);
  dialog=page.getByRole('dialog');await expect(dialog).toContainText('Draft');
  await expect(dialog).toContainText('Asia/Kolkata');await dialog.getByRole('button',{name:'Submit for approval',exact:true}).click();
  await expect(dialog).toContainText('Pending approval');await expect(dialog.getByRole('button',{name:'Publish configuration',exact:true})).toHaveCount(0);
  await reviewer.page.goto('/approvals');await reviewer.page.getByLabel('Search records',{exact:true}).fill(created.code);
  await reviewer.page.getByRole('row').filter({hasText:created.code}).getByRole('button',{name:'Review details',exact:true}).click();const approval=reviewer.page.getByRole('dialog');
  await expect(approval).toContainText('Packaging reverse auction');await approval.getByRole('button',{name:'Approve',exact:true}).click();await approval.getByLabel('Reason / clarification',{exact:true}).fill('Independently verified specifications, commercial terms and auction rules.');
  const approvalResponse=reviewer.page.waitForResponse(r=>r.url().includes('/api/approvals/requests/')&&r.url().endsWith('/decision')&&r.request().method()==='POST');
  await approval.getByRole('button',{name:'Submit',exact:true}).click();expect((await(await approvalResponse).json()).status).toBe('approved');
  await dialog.getByRole('button',{name:'Close',exact:true}).click();await page.getByRole('button',{name:'Refresh auctions',exact:true}).click();
  await page.getByRole('row').filter({hasText:created.code}).getByRole('button',{name:'View auction',exact:true}).click();dialog=page.getByRole('dialog');
  await expect(dialog.getByRole('button',{name:'Publish configuration',exact:true})).toBeVisible();await dialog.getByRole('button',{name:'Publish configuration',exact:true}).click();await expect(dialog).toContainText('Scheduled');
  await expect(dialog.getByRole('button',{name:'Edit configuration',exact:true})).toHaveCount(0);
  await dialog.getByRole('button',{name:'Start revision',exact:true}).click();await dialog.getByLabel('Reason',{exact:true}).fill('Clarify carton strength specification');await dialog.getByRole('button',{name:'Confirm revise',exact:true}).click();
  await expect(dialog).toContainText('Revision 2');await expect(dialog).toContainText('Draft');await dialog.getByText('Frozen revision snapshots',{exact:true}).click();await expect(dialog).toContainText('Published');
  await page.setViewportSize({width:390,height:844});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
  await page.screenshot({path:'artifacts/step24-auction-revision-narrow.png'});
 }finally{await reviewer.context.close();}
});

test('field users cannot access auctions or see their navigation',async({page})=>{
 await login(page,'browser-sales@example.com');await expect(page.getByRole('link',{name:'Reverse auctions',exact:true})).toHaveCount(0);
 expect((await page.request.get('/api/auctions')).status()).toBe(403);
 expect((await page.request.post('/api/auctions',{headers:{Origin:origin},data:{}})).status()).toBe(403);
 expect((await page.request.post('/api/auctions',{headers:{Origin:'https://untrusted.example'},data:{}})).status()).toBe(403);
});
