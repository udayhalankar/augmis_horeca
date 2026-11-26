import {randomUUID} from 'node:crypto';
import {test,expect} from '@playwright/test';
import {login,post,origin} from './wms-fixtures';
import {chooseReference} from './reference-fixtures';

test('common inbox applies a two-level credit change only after both independent reviewers approve',async({page,browser})=>{
 test.setTimeout(180000);page.setDefaultTimeout(15000);await login(page);const stamp=randomUUID().slice(0,8);
 const customer=await post(page,'masters/customers',{code:'APR-C-'+stamp,name:'Approval test restaurant '+stamp,legal_name:'Approval test restaurant '+stamp,credit_limit:0});
 const roles=await(await page.request.get('/api/admin/roles')).json();const users=[];
 for(const [code,name] of [['finance','Finance reviewer'],['owner','Final reviewer']])users.push(await post(page,'admin/users',{email:`approval-${code}-${stamp}@example.com`,full_name:name+' '+stamp,password:'Browser-test-only!2026',is_active:true,role_ids:[roles.find((r:{code:string})=>r.code===code).id]}));
 await page.goto('/approvals');await expect(page.getByRole('heading',{name:'Approval centre',exact:true})).toBeVisible();
 await page.getByRole('tab',{name:'Approval matrix',exact:true}).click();await page.getByRole('button',{name:'Create approval matrix',exact:true}).click();let dialog=page.getByRole('dialog');
 await dialog.getByLabel('Matrix name',{exact:true}).fill('Credit authority '+stamp);await dialog.getByLabel('Priority',{exact:true}).fill('1');await dialog.getByLabel('Module',{exact:true}).selectOption('sales');await dialog.getByLabel('Approval type',{exact:true}).selectOption('credit_limit');
 await chooseReference(dialog.getByRole('group',{name:'Level 1',exact:true}),'Approver role (blank uses source permission)','Finance','finance');await dialog.getByRole('button',{name:'Add approval level',exact:true}).click();await chooseReference(dialog.getByRole('group',{name:'Level 2',exact:true}),'Approver role (blank uses source permission)','Owner','owner');
 const saved=page.waitForResponse(r=>r.url().endsWith('/api/approvals/matrices')&&r.request().method()==='POST');await dialog.getByRole('button',{name:'Submit',exact:true}).click();const matrix=await(await saved).json();await expect(dialog).toHaveCount(0);
 const contexts=[];
 try{
  await page.getByRole('tab',{name:'My requests',exact:true}).click();await page.getByRole('button',{name:'Request master change',exact:true}).click();dialog=page.getByRole('dialog');await dialog.getByLabel('Change type',{exact:true}).selectOption('credit_limit');await chooseReference(dialog,'Customer',customer.values.code,customer.id);await dialog.getByLabel('Proposed value',{exact:true}).fill('22000');await dialog.getByLabel('Business reason',{exact:true}).fill('Reviewed restaurant trading history supports the proposed credit limit.');
  const submitted=page.waitForResponse(r=>r.url().endsWith('/api/approvals/proposals')&&r.request().method()==='POST');await dialog.getByRole('button',{name:'Submit',exact:true}).click();const request=await(await submitted).json();await expect(dialog).toHaveCount(0);
  for(let index=0;index<users.length;index++){
   const context=await browser.newContext({baseURL:origin});contexts.push(context);const reviewer=await context.newPage();await login(reviewer,users[index].email);await reviewer.goto('/approvals');await reviewer.getByLabel('Search records',{exact:true}).fill(request.code);await reviewer.getByRole('row').filter({hasText:request.code}).getByRole('button',{name:'Review details',exact:true}).click();const detail=reviewer.getByRole('dialog');await expect(detail).toContainText('22000');await detail.getByRole('button',{name:'Approve',exact:true}).click();await detail.getByLabel('Reason / clarification',{exact:true}).fill('Independently checked trading history and supporting documents.');await detail.getByRole('button',{name:'Submit',exact:true}).click();await expect(detail.getByRole('heading',{name:request.code,exact:true})).toBeVisible();
   const master=await(await page.request.get('/api/masters/customers/'+customer.id)).json();expect(Number(master.values.credit_limit)).toBe(index===0?0:22000);
   if(index===0)await expect(detail).toContainText('level approved');else await expect(detail).toContainText('approved');
  }
  await page.getByRole('tab',{name:'History',exact:true}).click();await page.getByLabel('Search records',{exact:true}).fill(request.code);await page.getByRole('row').filter({hasText:request.code}).getByRole('button',{name:'Review details',exact:true}).click();await expect(page.getByRole('dialog')).toContainText('Approval history');await page.screenshot({path:'artifacts/step13-approval-history.png'});
 }finally{
  for(const context of contexts)await context.close();
  const matrices=await(await page.request.get('/api/approvals/matrices')).json();const existing=matrices.find((r:{id:string})=>r.id===matrix.id);if(existing){const {id,...values}=existing;await post(page,'approvals/matrices/'+id,{...values,is_active:false,command_id:randomUUID()});}
 }
});

test('delegation uses the common searchable input and rejects an unmatched staff name on a narrow screen',async({page})=>{
 page.setDefaultTimeout(15000);await login(page);await page.setViewportSize({width:390,height:844});await page.goto('/approvals');await page.getByRole('tab',{name:'Delegation',exact:true}).click();await page.getByRole('button',{name:'Delegate approvals',exact:true}).click();const dialog=page.getByRole('dialog');await dialog.getByRole('combobox',{name:'Delegate',exact:true}).fill('NoSuchApprover'+randomUUID());await expect(dialog.getByText(/No existing delegate matches/)).toBeVisible();await expect(dialog.locator('select')).toHaveCount(1);await dialog.getByRole('button',{name:'Cancel',exact:true}).click();await expect(dialog).toHaveCount(0);await page.screenshot({path:'artifacts/step13-mobile-browser.png'});
});
